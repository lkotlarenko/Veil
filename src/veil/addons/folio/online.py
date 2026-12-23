# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Works from the internet. Catalogs and extensions are sources, and everything else treats them alike."""

from __future__ import annotations

import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from veil.addons.folio.fetching import MAX_PICTURE, NO_SPACE
from veil.addons.folio.library import Chapter, Library, hash_of
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.filing import has_room
from veil.core.jobs import Job
from veil.core.media.cache import PictureCache
from veil.core.media_types import picture_type
from veil.security.files import private_folder

MAX_PAGE_LISTS = 24
KEEP_PAGE_LIST = 20 * 60.0  # Many addresses of pictures only work for a while.
MAX_PICTURES = 1024**3
PARALLEL = 6
LOCKS = 32
Stop = Job | None


@dataclass(frozen=True)
class Page:
    """One page of a chapter. ``data`` belongs to the source."""

    url: str
    data: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Update:
    """What a source knows about a work now. ``ordered`` chapters are in the order for reading."""

    details: Mapping[str, Any]
    chapters: Sequence[Chapter]
    ordered: bool = False


class Source(Protocol):
    """Where works come from. All methods may take a while, and raise a Problem for people."""

    @property
    def name(self) -> str: ...

    def update(self, work: Any, job: Stop) -> Update | None:
        """Ask for details and chapters. None means that there is nothing to ask for."""

    def pages(self, chapter: Any, job: Stop) -> list[Page]: ...

    def picture(self, chapter: Any, page: Page, path: Path, job: Stop) -> None:
        """Save the picture of a page."""

    def cover(self, work: Any, path: Path) -> None: ...

    def file(self, chapter: Any) -> str:
        """Return "zip" or "pdf" if the whole chapter is one file, or nothing."""

    def save(self, chapter: Any, path: Path, job: Job) -> None:
        """Save that file."""


class Online:
    def __init__(self, context: AddonContext, library: Library, find: Callable[[str], Source | None]) -> None:
        self._context = context
        self._library = library
        self._find = find
        self._cache = PictureCache(context.cache / "pages", MAX_PICTURES)
        self._lists: OrderedDict[int, tuple[float, list[Page]]] = OrderedDict()
        self._lock = threading.Lock()
        self._busy = [threading.Lock() for _ in range(LOCKS)]
        self._slots = threading.BoundedSemaphore(PARALLEL)

    def source(self, origin: str) -> Source:
        source = self._find(origin)
        if source is None:
            raise Problem(
                "The catalog or extension of this work is not there any more. Add it again to go on.",
                status=404,
            )
        return source

    def name(self, origin: str) -> str:
        source = self._find(origin)
        return source.name if source else ""

    # --- Works ---

    def update(self, work: int, job: Stop = None) -> int:
        """Ask the source of a work for news. Return the number of new chapters."""
        row = self._library.row(work)
        found = self.source(row["origin"]).update(row, job)
        if found is None:
            return 0
        self._library.describe(work, found.details)
        return self._library.update_chapters(work, found.chapters, ordered=found.ordered)

    # --- Pages ---

    def pages(self, row: Any, job: Stop = None) -> list[Page]:
        with self._lock:
            known = self._lists.get(row["id"])
            if known and time.monotonic() - known[0] < KEEP_PAGE_LIST:
                self._lists.move_to_end(row["id"])
                return known[1]
        if row["locked"]:
            raise Problem("This chapter is locked by its site. It may need an account there.")
        found = self.source(row["origin"]).pages(row, job)
        if not found:
            raise Problem("The site sent no pages for this chapter.", status=502)
        with self._lock:
            self._lists[row["id"]] = time.monotonic(), found
            while len(self._lists) > MAX_PAGE_LISTS:
                self._lists.popitem(last=False)
        return found

    def forget_pages(self, chapter: int) -> None:
        with self._lock:
            self._lists.pop(chapter, None)

    def picture(self, row: Any, at: int) -> Path:
        """Return the picture of a page, from the cache or from the internet."""
        pages = self.pages(row)
        if not 0 <= at < len(pages):
            raise Problem("This page does not exist.")
        page = pages[at]
        key = f"{row['origin']}\0{row['work_key']}\0{row['key']}\0{at}\0{page.url}"
        return self._get(key, lambda path: self.source(row["origin"]).picture(row, page, path, None))

    def cover(self, work: Any) -> Path:
        source = self.source(work["origin"])
        return self._get(
            f"{work['origin']}\0{work['key']}\0{work['cover']}", lambda path: source.cover(work, path)
        )

    def _get(self, key: str, fetch: Callable[[Path], None]) -> Path:
        target = self._cache.place(key)
        if target.is_file():
            return target
        # The same picture is only asked for once, and a site never gets many questions at the same time.
        with self._busy[hash_of(key) % LOCKS], self._slots:
            if target.is_file():
                return target
            folder = private_folder(self._context.cache / "arriving")
            if not has_room(folder):
                raise Problem(NO_SPACE, status=507)
            path = folder / f"{target.stem}.part"
            try:
                fetch(path)
                data = path.read_bytes() if path.stat().st_size <= MAX_PICTURE else b""
            finally:
                path.unlink(missing_ok=True)
            if not picture_type(data[:16]):
                raise Problem("The site did not send a picture.", status=502)
            self._cache.write(target, data)
            return target
