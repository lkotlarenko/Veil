# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Finds out which pictures move, and makes small moving previews of them.

A file is opened once, and only when somebody sees it or asks for all moving pictures. The answer stays in the index.
"""

from __future__ import annotations

import tempfile
import threading
import time
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
from typing import Any

from veil.addons.gallery.index import MAY_MOVE, MediaIndex
from veil.addons.gallery.previews import Previews
from veil.addons.gallery.tables import WEB
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.i18n import N, t
from veil.core.job import Job
from veil.core.media.animated import AnimatedPictures, Moving, Options
from veil.core.media.ffmpeg import FFmpeg
from veil.core.media.frame_plan import FramePlan, Shape, Step, limit_rate
from veil.core.routes import Call, FileReply, Reply, Route

MOST_AT_ONCE = 50  # Files that one request looks at.
STORED_AT_ONCE = 50
EDGE = 480
SHORTEST = 66  # Milliseconds of a frame in a preview.
MOST_LENGTH = 6000  # Milliseconds, so there are up to 90 frames.
QUALITY = 60
TIMEOUT = 30.0
PATIENCE = 1.5  # Seconds that one request may take to look at videos.
_CAN = ", ".join(f"'{mime}'" for mime in MAY_MOVE)
_UNKNOWN = f"moving = 0 AND folder <> {WEB} AND mime IN ({_CAN})"
# ruff: noqa: S608 - only fixed names and question marks are put together here.
_NONE = N("There is no moving preview of this file.")


def excerpt(plan: FramePlan) -> FramePlan:
    """Return the first seconds of a picture, for ever and with few frames, so that a preview is quick and small."""
    plan = limit_rate(plan, SHORTEST)
    steps: list[Step] = []
    length = 0
    for step in plan.steps:
        if steps and length + step.delay > MOST_LENGTH:
            break
        steps.append(step)
        length += step.delay
    return FramePlan(tuple(steps), 0, Shape(edge=EDGE))


class Motion:
    def __init__(self, context: AddonContext, index: MediaIndex, previews: Previews, films: FFmpeg, changed: Callable[[], None]) -> None:  # fmt: skip
        self._context = context
        self._index = index
        self._previews = previews
        self._films = films
        self._changed = changed
        self._looking = AnimatedPictures()
        self._making = AnimatedPictures()  # Somebody who waits for a preview does not hold up the signs.
        self._turn = threading.BoundedSemaphore(1)

    @property
    def routes(self) -> tuple[Route, ...]:
        return (
            Route("POST", "motion", self.look),
            Route("POST", "motion/all", self.look_at_all),
            Route("GET", "moving/{id}", self.preview),
        )

    def close(self) -> None:
        self._looking.close()
        self._making.close()

    def of(self, media_id: int) -> Moving | None:
        """Return the facts about a moving picture, and None for everything else."""
        found = self._index.locate(media_id)
        return self._looking.moves(found[0], found[0].name) if found is not None else None

    # --- Which ones move ---

    def look(self, call: Call) -> Reply:
        """Tell which of these files move, and how long videos are. The page asks for what it shows, after it was shown."""
        ids = call.data.get("ids")
        if not isinstance(ids, list) or not 1 <= len(ids) <= MOST_AT_ONCE or not all(type(one) is int for one in ids):  # fmt: skip
            raise Problem(t("Choose between 1 and {most_at_once} files.", most_at_once=MOST_AT_ONCE))
        unknown = [media_id for media_id in ids if self._may_move(media_id)]
        self._remember([(media_id, self.of(media_id) is not None) for media_id in unknown])
        self._measure_films(ids)
        items = {number: item for number, item in zip(ids, self._index.describe(ids), strict=True) if item}
        return {
            "motion": {str(number): item["motion"] for number, item in items.items()},
            "seconds": {str(number): item["seconds"] for number, item in items.items()},
        }

    def _measure_films(self, ids: Sequence[int]) -> None:
        """Read how long these videos are, as far as that is quick. The page asks again for the rest."""
        ends = time.monotonic() + PATIENCE
        for number, item in zip(ids, self._index.describe(ids), strict=True):
            if item is None or item["seconds"] is not None or time.monotonic() > ends:
                continue
            if (found := self._index.locate(number)) is not None:
                try:
                    self._index.lasts(number, self._films.look_at(found[0]).duration)
                except Problem:
                    self._index.lasts(number, 0)

    def _may_move(self, media_id: int) -> bool:
        """Whether nobody looked yet if this file moves, although it could."""
        return bool(
            self._context.database.read(f"SELECT 1 FROM gallery_media WHERE id = ? AND {_UNKNOWN}", media_id)
        )

    def unknown(self) -> list[int]:
        """Return all files of which nobody knows whether they move. Those that rarely do come last."""
        folders = list(self._index.folders())
        rows = self._context.database.read(
            f"SELECT id FROM gallery_media WHERE {_UNKNOWN} AND folder IN ({','.join('?' * len(folders))})"
            " ORDER BY mime = 'image/png', modified DESC",
            *folders,
        )
        return [row["id"] for row in rows]

    def _remember(self, found: Iterable[tuple[int, bool]]) -> None:
        database = self._context.database
        with database.transaction():
            for media_id, moves in found:
                database.write(
                    "UPDATE gallery_media SET moving = ? WHERE id = ?", 1 if moves else 2, media_id
                )

    def look_at_all(self, call: Call) -> Reply:
        total = len(self.unknown())
        job = self._context.submit("motion", {}, title="Looking for moving pictures", total=total)
        return {"job": job.snapshot()}

    def run(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        found: list[tuple[int, bool]] = []
        for number, media_id in enumerate(self.unknown(), start=1):
            job.check()
            found.append((media_id, self.of(media_id) is not None))
            if len(found) >= STORED_AT_ONCE:
                self._remember(found)
                found.clear()
                job.progress(done=number)
        self._remember(found)
        self._changed()
        return {}

    # --- Small previews that move ---

    def preview(self, call: Call) -> Reply:
        found = self._index.locate(call.params["id"])
        if found is None:
            raise Problem("The file no longer exists.", status=404)
        path, key, _mime = found
        target = self._previews.cache.place(f"{key}\0moving")
        if not target.is_file():
            moving = self._looking.moves(path, path.name)
            if moving is None:
                raise Problem(_NONE, status=404)
            with self._turn:
                if not target.is_file():
                    self._previews.cache.write(target, self._make(path, moving))
        return FileReply(target, "image/webp", immutable=True)

    def _make(self, path: Path, moving: Moving) -> bytes:
        self._context.cache.mkdir(parents=True, exist_ok=True)  # The user can delete the cache at any time.
        with tempfile.TemporaryDirectory(prefix="new-", dir=self._context.cache) as folder:
            options = Options("webp", quality=QUALITY, lossless=False)
            made = self._making.write(
                None, [path], excerpt(moving.plan()), options, Path(folder), timeout=TIMEOUT
            )
            return made.read_bytes()
