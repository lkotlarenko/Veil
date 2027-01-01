# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Short moving previews of videos, for when somebody points at one.

They are made one by one: first the one that somebody points at, then those on the screen. Only who wants that lets Veil make all of
them in advance, while the computer has nothing else to do. They lie in the cache, with a limit that the person chooses.
"""

from __future__ import annotations

import os
import secrets
import shutil
import threading
import time
from collections import Counter
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from veil.addons.gallery.index import MediaIndex
from veil.addons.gallery.tables import WEB
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.filing import has_room
from veil.core.i18n import N
from veil.core.job import UNFINISHED, Job, JobHandler
from veil.core.media.cache import PictureCache
from veil.core.media.ffmpeg import FFmpeg
from veil.core.media.overview import Overviews as Maker
from veil.core.routes import Call, FileReply, Reply, Route
from veil.security.files import private_folder

MB = 1000**2
# What people can choose, and how many bytes it means. 0 is no limit.
LIMITS = {"500 MB": 500 * MB, "1 GB": 1000 * MB, "2 GB": 2000 * MB, "5 GB": 5000 * MB, "10 GB": 10_000 * MB, "No limit": 0}  # fmt: skip
USUAL = {
    False: 200_000,
    True: 235_000,
}  # Bytes of one preview, without and with sound, until there are enough to measure.
ENOUGH = 15  # Previews. From then on, their real size counts.
ROOM = 8 * MB
AT_ONCE = 2
TURN = 3600.0  # Seconds until other work gets a turn.
MOST_FAILURES = 5
SILENT, LOUD = ".mp4", "-s.mp4"
_NONE = N("There is no moving preview of this file.")


class Overviews:
    def __init__(self, context: AddonContext, index: MediaIndex, films: FFmpeg) -> None:
        self._context = context
        self._index = index
        self._films = films
        self._maker = Maker(context, films)
        self._folder = context.cache / "overviews"
        self._lock = threading.Lock()
        self._making: dict[str, threading.Event] = {}
        self._turns = threading.BoundedSemaphore(AT_ONCE)
        self._job = ""
        self._size = -1  # Bytes of all previews. Negative as long as nobody counted.
        context.settings.on_change.append(self._changed)

    @property
    def routes(self) -> tuple[Route, ...]:
        return (
            Route("GET", "overviews", lambda call: self.state()),
            Route("GET", "overview/{id}", self.show),
            Route("POST", "overviews/make", self.prepare),
            Route("POST", "overviews/clear", self.clear),
        )

    @property
    def handlers(self) -> Mapping[str, JobHandler]:
        return {"overviews": JobHandler(run=self.run, timeout=2 * TURN, keep=1.0, resume=True)}

    # --- What there is ---

    def _sound(self) -> bool:
        return bool(self._context.settings.get("overview_sound"))

    def _limit(self) -> int:
        return LIMITS.get(str(self._context.settings.get("overview_space")), LIMITS["2 GB"])

    def _place(self, key: str, sound: bool) -> Path:
        return PictureCache(self._folder, ending=LOUD if sound else SILENT).place(key)

    def _files(self) -> Iterator[tuple[str, os.stat_result]]:
        for folder in self._folder.glob("??"):
            try:
                entries = [(entry.name, entry.stat()) for entry in os.scandir(folder)]
            except OSError:
                continue  # Somebody empties the cache at this moment.
            yield from ((name, info) for name, info in entries if name.endswith(SILENT))

    def _videos(self) -> list[Any]:
        """All videos of which there can be a preview, newest first."""
        folders = list(self._index.folders())
        marks = ",".join("?" * len(folders))
        return list(self._context.database.read(
            f"SELECT m.id, f.path, m.relative, m.size, m.modified FROM gallery_media m JOIN gallery_folders f ON f.id = m.folder"  # noqa: S608
            f" WHERE m.folder IN ({marks}) AND m.folder <> {WEB} AND m.mime LIKE 'video/%' AND m.broken = 0 AND m.overview = 0 ORDER BY m.modified DESC",
            *folders,
        ))  # fmt: skip

    @staticmethod
    def _key(row: Any) -> str:
        return f"{row['path']}\0{row['relative']}\0{row['size']}\0{row['modified']!r}"

    def _missing(self) -> tuple[list[Any], int]:
        """The videos without a preview, and how many there are in all."""
        known, sound = {name for name, _ in self._files()}, self._sound()
        videos = self._videos()
        return [row for row in videos if self._place(self._key(row), sound).name not in known], len(videos)

    def state(self) -> dict[str, Any]:
        sizes: dict[bool, Counter[str]] = {False: Counter(), True: Counter()}
        for name, info in self._files():
            sizes[name.endswith(LOUD)].update(files=1, bytes=info.st_size)
        each = dict(USUAL)
        measured = {loud: found["bytes"] // found["files"] for loud, found in sizes.items() if found["files"] >= ENOUGH}  # fmt: skip
        for loud in (False, True):
            if loud in measured:
                each[loud] = measured[loud]
            elif (not loud) in measured:  # The pictures need the same space. Only the sound comes on top.
                extra = USUAL[True] - USUAL[False]
                each[loud] = max(1, measured[not loud] + (extra if loud else -extra))
        missing, videos = self._missing()
        job = self._context.job(self._job)
        running = job is not None and job.state in UNFINISHED
        return {
            "ready": self._films.ready, "videos": videos, "made": videos - len(missing), "each": {"silent": each[False], "sound": each[True]},
            "measured": bool(measured), "used": sum(found["bytes"] for found in sizes.values()), "limits": LIMITS,
            "free": self._free(), "job": job.snapshot() if running and job else None, "full": self._is_full(),
        }  # fmt: skip

    def _free(self) -> int:
        folder = self._context.cache
        folder.mkdir(parents=True, exist_ok=True)
        return shutil.disk_usage(folder).free

    def _measure(self) -> int:
        if self._size < 0:
            self._size = sum(info.st_size for _, info in self._files())
        return self._size

    def _is_full(self) -> bool:
        """Whether another preview would push out an older one."""
        with self._lock:
            return bool(self._limit()) and self._measure() > self._limit() * 0.95

    # --- Making one ---

    @contextmanager
    def _alone(self, name: str) -> Iterator[bool]:
        """Who wants a preview that is just being made waits for it. Say whether it was somebody else's."""
        with self._lock:
            other = self._making.get(name)
            if other is None:
                mine = self._making[name] = threading.Event()
        if other is not None:
            other.wait(120)
            yield False
            return
        try:
            yield True
        finally:
            with self._lock:
                del self._making[name]
            mine.set()

    def _get(self, media_id: int, *, make: bool = True, job: Job | None = None) -> Path | None:
        """Return the preview of a video, or None if there is none yet and ``make`` is off. Raise a Problem if there cannot be one."""
        rows = self._context.database.read(
            "SELECT m.id, f.path, m.relative, m.size, m.modified, m.overview, m.mime FROM gallery_media m"
            " JOIN gallery_folders f ON f.id = m.folder WHERE m.id = ?", media_id,
        )  # fmt: skip
        found = self._index.locate(media_id) if rows else None
        if found is None:
            raise Problem("The file no longer exists.", status=404)
        if rows[0]["overview"] or not rows[0]["mime"].startswith("video/") or not self._films.ready:
            raise Problem(_NONE, status=404)
        sound = self._sound()
        target = self._place(self._key(rows[0]), sound)
        if not target.is_file() and make:
            with self._alone(target.name) as mine:
                if mine and not target.is_file():
                    self._make(media_id, found[0], target, sound, job)
        if not target.is_file():
            if make:
                raise Problem(_NONE, status=404)
            return None
        try:
            os.utime(target)  # What nobody looked at for the longest time goes first.
        except OSError:
            pass
        return target

    def _make(self, media_id: int, path: Path, target: Path, sound: bool, job: Job | None) -> None:
        private_folder(self._folder)
        private_folder(target.parent)
        if not has_room(self._folder, ROOM):
            raise Problem("There is not enough free disk space.", status=507)
        new = target.with_name(f"{secrets.token_hex(8)}.tmp")
        try:
            with self._turns:
                self._maker.make(path, new, sound=sound, job=job)
            size = new.stat().st_size
            new.replace(target)
        except Problem as problem:
            if problem.status != 507 and problem.code != "no_encoder" and path.is_file():
                self._context.database.write("UPDATE gallery_media SET overview = 1 WHERE id = ?", media_id)
            raise
        finally:
            new.unlink(missing_ok=True)
        with self._lock:
            self._size = self._measure() + size
            self._tidy()

    def _tidy(self) -> None:
        limit = self._limit()
        if limit and self._size > limit:
            PictureCache(self._folder).clean(limit)
            self._size = -1

    # --- What pages ask for ---

    def _check(self) -> None:
        if not self._context.settings.get("overviews"):
            raise Problem(_NONE, status=404)

    def show(self, call: Call) -> Reply:
        self._check()
        number = call.params["id"]
        path = self._get(int(number[:15]) if number.isascii() and number.isdigit() else 0)
        if path is None:
            raise Problem(_NONE, status=404)
        return FileReply(path, "video/mp4", immutable=True)

    def prepare(self, call: Call) -> Reply:
        """Make the preview of a video that is on the screen. The page asks for one after the other, and says nothing about those that left."""
        self._check()
        if self._context.is_busy() or self._is_full():
            return {"later": True}
        try:
            self._get(call.number("id", 0))
        except Problem as problem:
            if problem.status == 507:
                return {"later": True}
            return {"made": False}
        return {"made": True}

    def clear(self, call: Call) -> Reply:
        """Throw all previews away. Those that did not work before get another chance."""
        for folder in self._folder.glob("??"):
            for file in folder.glob(f"*{SILENT}"):
                file.unlink(missing_ok=True)
        self._context.database.write("UPDATE gallery_media SET overview = 0")
        with self._lock:
            self._size = -1
        self.go_on()
        return self.state()

    # --- All of them, in the background ---

    def _wanted(self) -> bool:
        settings = self._context.settings
        return bool(settings.get("overviews") and settings.get("overviews_ahead")) and self._films.ready

    def _changed(self, name: str) -> None:
        if name == "overview_space":
            with self._lock:
                self._measure()
                self._tidy()
        if name in {"overviews", "overviews_ahead", "overview_sound", "overview_space"}:
            self.go_on()

    def go_on(self) -> None:
        """Begin or continue, if somebody wants that and something is missing. What is there already stays."""
        job = self._context.job(self._job)
        if not self._wanted() or (job is not None and job.state in UNFINISHED) or self._is_full():
            return
        missing, videos = self._missing()
        if missing:
            self._job = self._context.submit("overviews", {}, title="Making moving previews", total=videos, background=True).id  # fmt: skip

    def run(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        job.told = True  # Nobody waits for it.
        self._job = job.id
        missing, videos = self._missing()
        ends, failed, done = time.monotonic() + TURN, 0, videos - len(missing)
        again = False
        for row in missing:
            job.check()
            if not self._wanted() or self._is_full():
                return {}
            if job.has_to_step_back() or time.monotonic() > ends:
                again = True
                break
            job.progress(done=done)
            try:
                self._get(row["id"], job=job)
                failed = 0
            except Problem as problem:
                failed += problem.status != 404
                if problem.status == 507 or failed >= MOST_FAILURES:
                    return {}
            done += 1
            job.progress(done=done)
        if again:
            self._job = ""
            self.go_on()
        return {}
