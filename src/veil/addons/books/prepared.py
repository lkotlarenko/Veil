# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Asks the book reader about files, and keeps what it makes: covers, and books that are ready to be shown.

A prepared book is one file: its parts and pictures one after the other, then a list of them, and at last how
long the list is. So a page only ever reads the part that it needs. It can be made again at any time.
"""

from __future__ import annotations

import json
import os
import struct
import threading
from collections import OrderedDict
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from veil.addons.books.kinds import TEXT_KINDS
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.filing import has_room
from veil.core.i18n import N
from veil.core.jobs import Job
from veil.core.media.cache import PictureCache
from veil.core.media.pictures import ask_for_picture
from veil.core.workers import WorkerPool

SCRIPT = Path(__file__).resolve().with_name("book_worker.py")
MEMORY = 1536 * 1024**2
TIMEOUT = 60.0
LONG = 900.0  # A very large PDF or comic.
MAX_COVERS = 256 * 1024**2
MAX_READY = 1024**3
MAX_LIST = 32 * 1024**2
KEEP_LISTS = 4  # In memory. People read one book, and look something up in another.
SMALL, LARGE = 320, 900
VERSION = 1  # Of the format. With another number, books are prepared again.
PICTURES = {
    "jpg": "image/jpeg",
    "png": "image/png",
    "gif": "image/gif",
    "webp": "image/webp",
    "avif": "image/avif",
}
PROBLEMS = {
    b"": N("This book could not be opened. It may be damaged."), b"?broken": N("This book is damaged, or its ending does not fit to what is in it."),
    b"?locked": N("This book is protected with a password. Veil cannot open it."),
    b"?protected": N("A shop has locked this book, so that only its own programs open it. Veil does not get around that."),
    b"?packed": N("This book is packed in a way that Veil does not know."), b"?format": N("Veil does not know this kind of book. It reads MOBI, AZW and AZW3 without a lock."),
    b"?crowded": N("This book has too many pages."), b"?empty": N("There is nothing to read in this book."),
    b"?large": N("This book is too large."), b"?missing": N("This book has no cover."),
}  # fmt: skip


@dataclass(frozen=True)
class Ready:
    """A prepared book. ``listing`` says where everything is in ``file``."""

    file: Path
    listing: Mapping[str, Any]

    def letters(self) -> list[int]:
        return [int(section[2]) for section in self.listing["sections"]]

    def section(self, at: int) -> bytes:
        """One part as JSON, exactly as the worker wrote it."""
        sections = self.listing["sections"]
        if not 0 <= at < len(sections):
            raise Problem("This part of the book does not exist.", status=404)
        return self._read(*sections[at][:2])

    def picture(self, key: str) -> tuple[bytes, str]:
        found = self.listing["pictures"].get(key)
        if found is None:
            raise Problem("This picture does not exist.", status=404)
        return self._read(found[0], found[1]), PICTURES[found[2]]

    def _read(self, at: int, size: int) -> bytes:
        with self.file.open("rb") as file:
            file.seek(at)
            return file.read(size)


def _listing(file: Path) -> dict[str, Any]:
    """Read the list at the end. Raises OSError or ValueError if the file is not whole."""
    with file.open("rb") as whole:
        end = whole.seek(0, os.SEEK_END)
        if end < 8:
            raise ValueError("short")
        whole.seek(end - 8)
        (size,) = struct.unpack(">Q", whole.read(8))
        if not 0 < size <= min(MAX_LIST, end - 8):
            raise ValueError("damaged")
        whole.seek(end - 8 - size)
        listing = json.loads(whole.read(size))
    room = end - 8 - size
    if any(at < 0 or long < 0 or at + long > room for at, long, *_ in [*listing["sections"], *listing["pictures"].values()]):  # fmt: skip
        raise ValueError("damaged")
    return dict(listing)


class Reader:
    def __init__(self, context: AddonContext) -> None:
        self._covers = PictureCache(context.cache / "covers", MAX_COVERS)
        self._ready = PictureCache(context.cache / "ready", MAX_READY)
        self._pool = WorkerPool(SCRIPT, parallel=max(1, min(3, (os.cpu_count() or 2) - 1)), memory=MEMORY)
        self._lock = threading.Lock()
        self._lists: OrderedDict[Path, Ready] = OrderedDict()

    def close(self) -> None:
        self._pool.close()

    def ask(self, task: dict[str, Any], job: Job | None = None, timeout: float = TIMEOUT) -> bytes:
        return ask_for_picture(self._pool, task, job, timeout, PROBLEMS)

    def about(self, path: Path, kind: str, job: Job | None = None) -> dict[str, Any]:
        """What a book says about itself."""
        return dict(json.loads(self.ask({"do": "about", "path": str(path), "kind": kind, "name": path.name}, job)))  # fmt: skip

    def cover(self, path: Path, kind: str, key: str, *, large: bool) -> Path:
        edge = LARGE if large else SMALL
        target = self._covers.place(f"{key}\0{edge}")
        if not target.is_file():
            task = {"do": "cover", "path": str(path), "kind": kind, "name": path.name, "edge": edge}
            self._covers.write(target, self.ask(task))
        return target

    def page(self, path: Path, kind: str, at: int, edge: int) -> bytes:
        return self.ask({"do": "page", "path": str(path), "kind": kind, "at": at, "edge": edge})

    # --- Whole books ---

    def _place(self, key: str) -> Path:
        return self._ready.place(f"{VERSION}\0{key}").with_suffix(".book")

    def ready(self, key: str) -> Ready | None:
        """The prepared book, if there is one."""
        file = self._place(key)
        with self._lock:
            known = self._lists.get(file)
            if known is not None and file.is_file():
                self._lists.move_to_end(file)
                return known
        try:
            found = Ready(file, _listing(file))
            os.utime(file)  # The oldest ones go first when there is no more room.
        except (OSError, ValueError, KeyError, TypeError):
            return None
        with self._lock:
            self._lists[file] = found
            while len(self._lists) > KEEP_LISTS:
                self._lists.popitem(last=False)
        return found

    def prepare(self, job: Job, path: Path, kind: str, key: str) -> Ready:
        """Read the whole book once. ``key`` changes with the file."""
        if found := self.ready(key):
            return found
        made = job.folder / "ready.book"
        if not has_room(job.folder, min(path.stat().st_size * 2, 256 * 1024**2)):
            raise Problem("The computer with Veil does not have enough free disk space.", status=507)
        task = {"do": "prepare", "path": str(path), "kind": kind, "name": path.name, "into": str(made)}
        self.ask(task, job, LONG)
        try:
            _listing(made)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise Problem(PROBLEMS[b""]) from exc
        self._ready.take(self._place(key), made)
        found = self.ready(key)
        if found is None:
            raise Problem(PROBLEMS[b""])
        return found


def is_text(kind: str) -> bool:
    return kind in TEXT_KINDS
