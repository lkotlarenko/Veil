# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Works through the list of downloads.

One task does this for the whole list. It exists only while there is something to load, so that Veil does nothing at all
the rest of the time. After a restart it goes on where it was.
"""

from __future__ import annotations

import hashlib
import logging
import os
import shutil
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from veil.addons.fetch.about import TOPIC
from veil.addons.fetch.links import CHECKSUMS
from veil.addons.fetch.loader import Download, Limiter, NotGiven
from veil.addons.fetch.services import Finder, Headers, referer
from veil.addons.fetch.store import DONE, FAILED, RIGHT, WRONG, Goal, Item, Store
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.filing import MAX_NUMBER, has_room, move_new
from veil.core.i18n import N, in_this_language, many, number_text, t
from veil.core.job import UNFINISHED, Job
from veil.core.notifications.notes import Note
from veil.core.shared import SharedFolder
from veil.core.unpacking import archive_ending, unpack
from veil.security.files import private_folder
from veil.security.paths import folder_inside

log = logging.getLogger("veil")
CHUNK = 1024 * 1024
TICK = 0.5
TELL_EVERY = 1.0
HISTORY = 90  # So many speeds are kept, one for each time.
STOP_TIMEOUT = 6.0
MAX_TOLD = 5000  # Files of one archive that other addons learn about.
_PREFIX, LOADING, UNPACKING = ".veil-fetch-", ".loading", ".unpacking"


class _Stopped(Exception):
    """Somebody paused or removed the download, or Veil ends."""


@dataclass
class Active:
    """A file that is worked on now."""

    item: Item
    limiter: Limiter
    download: Download | None = None
    stopping: threading.Event = field(default_factory=threading.Event)
    doing: str = ""  # What happens after loading: "checking" or "unpacking".
    speed: float = 0.0
    seen: int = 0
    thread: threading.Thread | None = None

    @property
    def stage(self) -> str:
        """What happens to the file now."""
        if self.doing:
            return self.doing
        if self.download is None or not (self.download.resting or self.download.state.parts):
            return "resolving"
        return "waiting" if self.download.resting else "loading"

    def stop(self) -> None:
        self.stopping.set()
        if self.download:
            self.download.stop()

    def check(self) -> None:
        if self.stopping.is_set():
            raise _Stopped


class Runner:
    def __init__(self, context: AddonContext, store: Store, files: Path, headers: Headers) -> None:
        self._context = context
        self._store = store
        self._files = files
        self._headers = headers
        self._changed = threading.Condition(threading.RLock())
        self._active: dict[int, Active] = {}
        self._job = ""
        self._told = 0.0
        self._history: deque[int] = deque(maxlen=HISTORY)
        self._peak = 0
        self.limiter = Limiter()

    # --- For the addon ---

    def wake(self) -> None:
        """Look at the list again, and start working if nobody does."""
        with self._changed:
            job = self._context.job(self._job) if self._job else None
            if job is not None and job.state in UNFINISHED:
                self._changed.notify_all()
            elif self._store.waiting():
                self._job = self._context.submit("run", {}, title="Downloading files").id

    @property
    def running(self) -> bool:
        with self._changed:
            return bool(self._active)

    def now(self) -> dict[int, dict[str, Any]]:
        """What happens at the moment, for the page."""
        with self._changed:
            return {
                item_id: {
                    "loaded": active.download.loaded if active.download else active.item.loaded,
                    "size": active.download.state.size if active.download else active.item.size,
                    "speed": round(active.speed), "doing": active.stage, "connections": pieces[0], "parts": pieces[1],
                }
                for item_id, active in self._active.items()
                if not active.stopping.is_set()
                for pieces in [active.download.pieces() if active.download else (0, [])]
            }  # fmt: skip

    def pace(self) -> dict[str, Any]:
        """How fast everything together was in the last minutes, for the drawing at the top of the page."""
        with self._changed:
            return {"history": list(self._history), "peak": self._peak}

    def stop(self, ids: set[int], wait: bool = False) -> None:
        """Interrupt these downloads. The list has to say already that they do not go on."""
        with self._changed:
            stopped = [active for item_id, active in self._active.items() if item_id in ids]
            for active in stopped:
                active.stop()
            self._changed.notify_all()
        end = time.monotonic() + STOP_TIMEOUT
        for active in stopped if wait else ():
            if active.thread:
                active.thread.join(max(0.0, end - time.monotonic()))

    def limit(self, item_id: int, speed: int) -> None:
        with self._changed:
            if active := self._active.get(item_id):
                active.limiter.rate = speed * 1000

    def limit_all(self) -> None:
        self.limiter.rate = int(self._context.settings.get("speed")) * 1000

    # --- Places ---

    def shared_folder(self, goal: Goal) -> SharedFolder:
        """The folder of the user, if it is still one of those that Veil may use."""
        for folder in self._context.shared.all():
            if str(folder.path) == goal.root:
                return folder
        raise Problem(
            "The folder for this file is not there at the moment. Connect its drive, or remove the download and choose another folder."
        )

    def target(self, goal: Goal) -> Path:
        if not goal.root:
            return self._files
        root = self.shared_folder(goal)
        try:
            found = folder_inside(root.path, goal.inside) if goal.inside else root.path.resolve(strict=True)
        except OSError:
            found = None
        if found is None:
            raise Problem(t("Veil cannot write into “{name}”. Choose another folder.", name=root.name))
        return found

    def leftovers(self, item: Item) -> None:
        """Delete what is unfinished."""
        try:
            folder = self.target(item.goal)
            (folder / f"{_PREFIX}{item.token}{LOADING}").unlink(missing_ok=True)
            shutil.rmtree(folder / f"{_PREFIX}{item.token}{UNPACKING}", ignore_errors=True)
        except (Problem, OSError):
            return

    # --- The task ---

    def run(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        self.limit_all()
        job.told = True
        with self._changed:
            self._history.clear()
            self._peak = 0
        withdraw = job.on_stop(self._poke)
        finished: list[int] = []
        try:
            while True:
                with self._changed:
                    self._job = job.id
                    for item_id in [key for key, active in self._active.items() if not _alive(active)]:
                        del self._active[item_id]
                        finished.append(item_id)
                    job.check()
                    waiting = self._start_more()
                    if not self._active:
                        self._job = ""
                        break
                    self._report(job, len(finished), waiting)
                    self._changed.wait(TICK)
        finally:
            withdraw()
            self._end()
        items = [item for item_id in finished if (item := self._store.find(item_id))]
        self._say(items)
        return {"files": len(items), "failed": sum(item.state == FAILED for item in items)}

    def _say(self, items: list[Item]) -> None:
        """One notification for all of them. The names of files stay inside of Veil."""
        done, failed = ([item.name for item in items if item.state == state] for state in (DONE, FAILED))
        if not done and not failed:
            return
        parts = [
            *([many(len(done), "{n} download finished.", "{n} downloads finished.")] if done else []),
            *([many(len(failed), "{n} download did not work.", "{n} downloads failed.")] if failed else []),
        ]
        names = failed or done
        private = (
            names[0]
            if len(names) == 1
            else t("{name} and {more} more", name=names[0], more=number_text(len(names) - 1))
        )
        title = t("Downloads finished") if not failed else t("Some downloads failed") if done else t("Downloads failed")  # fmt: skip
        self._context.notify(Note(TOPIC.id, title, " ".join(parts), private=private, key=TOPIC.id))

    def _poke(self) -> None:
        with self._changed:
            self._changed.notify_all()

    def _end(self) -> None:
        with self._changed:
            active = list(self._active.values())
            for one in active:
                one.stop()
        end = time.monotonic() + STOP_TIMEOUT
        for one in active:
            if one.thread:
                one.thread.join(max(0.0, end - time.monotonic()))
        with self._changed:
            self._active.clear()
        self._context.tell_pages()

    def _start_more(self) -> int:
        """Start as many as allowed, in the order of the list. Return how many still wait."""
        waiting = [item for item in self._store.waiting() if item.id not in self._active]
        most = int(self._context.settings.get("files_at_once"))
        while waiting and len(self._active) < most:
            item = waiting.pop(0)
            active = Active(item, Limiter(item.speed * 1000), seen=item.loaded)
            active.thread = threading.Thread(
                target=in_this_language(self._work), args=(active,), daemon=True, name="fetch-file"
            )
            self._active[item.id] = active
            active.thread.start()
        return len(waiting)

    def _report(self, job: Job, finished: int, waiting: int) -> None:
        now = time.monotonic()
        passed = now - self._told
        if passed < TELL_EVERY:
            return
        self._told = now
        parts = 0.0
        for active in self._active.values():
            loaded = active.download.loaded if active.download else active.item.loaded
            speed = max(0, loaded - active.seen) / min(passed, 10.0)
            active.speed, active.seen = (active.speed * 0.6 + speed * 0.4) if active.speed else speed, loaded
            size = active.download.state.size if active.download else active.item.size
            parts += loaded / size if size > 0 else 0.0
        self._history.append(round(sum(active.speed for active in self._active.values())))
        self._peak = max(self._peak, self._history[-1])
        count = len(self._active)
        name = next(iter(self._active.values())).item.name
        job.progress(
            finished,
            finished + count + waiting,
            name if count == 1 else many(count, "{n} file", "{n} files"),
            parts / max(1, count),
        )
        self._context.tell_pages()

    # --- One file, in a thread of its own ---

    def _work(self, active: Active) -> None:
        item = active.item
        try:
            self._load(active)
        except _Stopped:
            pass
        except Problem as exc:
            self._fail(active, str(exc), login=isinstance(exc, NotGiven) and exc.login)
        except OSError as exc:
            log.warning("A download could not be written: %s", type(exc).__name__)
            self._fail(active, N("Veil cannot write into the folder for this file. Look whether there is room and whether you may change it."))  # fmt: skip
        except Exception:
            log.exception("A download failed")
            self._fail(active, N("Something went wrong. Please try again."))
        finally:
            if self._store.find(item.id) is None:  # It was removed in the meantime.
                self.leftovers(item)
            self._poke()

    def _fail(self, active: Active, text: str, *, login: bool = False) -> None:
        if not active.stopping.is_set():
            self._store.failed(active.item.id, text, login)

    def _room(self, folder: Path, mine: Active) -> Callable[[int], bool]:
        """Keep room for everything that the others on the same disk still need."""

        def room(needed: int) -> bool:
            disk = folder.stat().st_dev
            # Without any lock: this is asked while a download holds its own, and an estimate is enough.
            for other in [one.download for one in list(self._active.values()) if one is not mine]:
                if other and other.state.size > 0 and other.folder.stat().st_dev == disk:
                    needed += max(0, other.state.size - other.state.loaded)
            return has_room(folder, needed)

        return room

    def _load(self, active: Active) -> None:
        try:
            self._load_from(active)
        except NotGiven:
            # Many sites give every visitor an address that only works for some hours. Their page knows the new one.
            if not self._found_again(active):
                raise
            self._load_from(active)

    def _found_again(self, active: Active) -> bool:
        item = active.item = self._store.get(active.item.id)
        if not item.page:
            return False
        found = [one for one in Finder(self._context.outbound, self._headers).look(item.page) if not one["page"] and not one["error"]]  # fmt: skip
        path = urlsplit(item.url).path
        fresh = next((one for one in found if urlsplit(one["url"]).path == path), found[0] if len(found) == 1 else None)  # fmt: skip
        if fresh is None or fresh["url"] == item.url:
            return False
        self._store.set(item.id, url=fresh["url"])
        active.item = self._store.get(item.id)
        return True

    def _load_from(self, active: Active) -> None:
        item = active.item
        folder = self.target(item.goal)
        path = folder / f"{_PREFIX}{item.token}{LOADING}"
        download = Download(
            self._context.outbound, path, item.loading_state(),
            connections=lambda: item.connections or int(self._context.settings.get("connections")), limits=[self.limiter, active.limiter],
            save=lambda state: self._store.progress(item.id, state), room=self._room(folder, active),
            private=not item.goal.root, headers=lambda url: {**referer(item.page, url), **self._headers(url)},
        )  # fmt: skip
        with self._changed:
            active.download = download
        active.check()
        if not download.run():
            raise _Stopped
        active.item = item = self._store.get(item.id)  # The name or the checksum may be another one now.
        if item.checksum:
            active.doing = "checking"
            if checksum(path, item.checksum, active.check) != item.checksum:
                self._store.set(item.id, checked=WRONG)
                raise Problem(
                    "The file does not match its checksum. It may be damaged, or someone changed it. Veil did not save it."
                )
            self._store.set(item.id, checked=RIGHT)
        active.check()
        self.deliver(active, path, folder)

    def deliver(self, active: Active, path: Path, folder: Path) -> None:
        """Give the finished file its name and its place. It never replaces another one."""
        item, goal = active.item, active.item.goal
        if goal.keeper:
            try:
                name = self._context.inputs.keep(goal.keeper, item.name, path)
                path.unlink()
                self._store.done(item.id, "", t("Saved as “{name}”.", name=name))
                return
            except Problem as exc:
                self._own(item, path, t("{exc} The file is here instead.", exc=exc))
                return
        if not goal.root:
            self._own(item, path, "")
            return
        name = _free_name(path, folder, item.name)
        self._store.done(item.id, name, "")
        shared = self.shared_folder(goal)
        self._context.shared.added(shared, [folder / name])
        if item.unpack and archive_ending(name):
            self._unpack(active, folder, name, shared)

    def _own(self, item: Item, path: Path, note: str) -> None:
        path.replace(private_folder(self._files) / item.token)
        self._store.done(item.id, item.token, note)

    def _unpack(self, active: Active, folder: Path, name: str, shared: SharedFolder) -> None:
        """The archive stays, whatever happens here."""
        active.doing = "unpacking"
        work = folder / f"{_PREFIX}{active.item.token}{UNPACKING}"
        shutil.rmtree(work, ignore_errors=True)
        try:
            unpack(folder / name, work, check=active.check, tell=lambda part: None)
            final = name[: -len(archive_ending(name))].strip(" .") or t("Archive")
            for number in range(1, MAX_NUMBER + 1):
                target = folder / (final if number == 1 else f"{final} ({number})")
                if not os.path.lexists(target):
                    work.rename(target)
                    break
            else:
                raise Problem("There are too many folders with this name.")
        except Problem as exc:
            shutil.rmtree(work, ignore_errors=True)
            self._store.set(active.item.id, note=str(exc))
            return
        self._store.set(active.item.id, unpacked=target.name)
        found: list[Path] = []
        for path in target.rglob("*"):
            if path.is_file() and len(found) < MAX_TOLD:
                found.append(path)
        self._context.shared.added(shared, found)


def _alive(active: Active) -> bool:
    return active.thread is not None and active.thread.is_alive()


def _free_name(path: Path, folder: Path, name: str) -> str:
    ending = archive_ending(name) or Path(name).suffix
    stem = name[: len(name) - len(ending)]
    for number in range(1, MAX_NUMBER + 1):
        candidate = name if number == 1 else f"{stem} ({number}){ending}"
        if move_new(path, folder / candidate):
            return candidate
    raise Problem("There are too many files with this name in the folder.")


def checksum(path: Path, expected: str, check: Callable[[], None], tell: Callable[[int], None] = lambda done: None) -> str:  # fmt: skip
    """The checksum of a file, of the same kind as the expected one."""
    digest = hashlib.new(CHECKSUMS[len(expected)], usedforsecurity=False)
    done = 0
    with path.open("rb") as file:
        while data := file.read(CHUNK):
            check()
            digest.update(data)
            done += len(data)
            tell(done)
    return digest.hexdigest()
