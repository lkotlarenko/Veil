# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Gets pages and covers out of files. Every file is opened in a separate process, see book_worker.py."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any

from veil.addons.folio.chapters import hash_of
from veil.addons.folio.folders import FolderScan
from veil.addons.folio.library import Library
from veil.addons.folio.online import Online
from veil.addons.folio.schema import LOCAL, MAX_PAGES
from veil.addons.folio.store import BookStore
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.i18n import N
from veil.core.jobs import Job
from veil.core.media.cache import PictureCache
from veil.core.media.pictures import ask_for_picture
from veil.core.media_types import picture_type
from veil.core.workers import WorkerPool

log = logging.getLogger("veil")
SCRIPT = Path(__file__).resolve().with_name("book_worker.py")
MEMORY = 1536 * 1024**2
TIMEOUT = 60.0
MAX_CACHE = 512 * 1024**2
THUMB = 320
# The longer sides that a page may have. 0 is the picture as it is.
EDGES = (0, THUMB, 1200, 1800, 2200, 3200, 4400)
PROBLEMS = {
    b"": N("This file could not be opened. It may be damaged."),
    b"?broken": N("This file is damaged or not a comic."),
    b"?locked": N("This file is protected with a password. Veil cannot open it."),
    b"?packed": N("This file is packed in a way that Veil does not know."),
    b"?crowded": N("This file has too many pages."),
    b"?empty": N("There are no pages in this file."),
    b"?large": N("This page is too large."),
    b"?missing": N("This page does not exist."),
}


class Books:
    def __init__(
        self, context: AddonContext, library: Library, folders: FolderScan, store: BookStore, online: Online
    ) -> None:
        self._library = library
        self._folders = folders
        self._store = store
        self._online = online
        self._cache = PictureCache(context.cache / "covers", MAX_CACHE)
        self._pool = WorkerPool(SCRIPT, parallel=max(1, min(4, (os.cpu_count() or 2) - 1)), memory=MEMORY)

    def close(self) -> None:
        self._pool.close()

    def ask(self, task: dict[str, Any], job: Job | None = None) -> bytes:
        return ask_for_picture(self._pool, task, job, TIMEOUT, PROBLEMS)

    def locate(self, row: Any) -> tuple[Path, str]:
        """Return the checked path of a chapter and how to open it."""
        path = None
        if row["file"]:
            path = self._store.path(row["file"])
        elif row["kind"] == "online":
            raise Problem("Download this chapter first.")
        elif row["origin"] == "folder":
            path = self._folders.locate(row["work_key"], row["key"], row["kind"])
        if path is None:
            raise Problem("This file is no longer there. Maybe its folder is not connected.", status=404)
        return path, row["file_kind"] or row["kind"]

    def look(self, path: Path, kind: str, *, sizes: bool = False, job: Job | None = None) -> dict[str, Any]:
        """Return the number of pages and either what a file says about itself or how large its pages are."""
        answer = json.loads(self.ask({"do": "look", "path": str(path), "kind": kind, "sizes": sizes}, job))
        if not 0 < int(answer["pages"]) <= MAX_PAGES:
            raise Problem(PROBLEMS[b"?crowded"])
        return dict(answer)

    @staticmethod
    def is_remote(row: Any) -> bool:
        """Tell whether the pages of a chapter only lie on the internet."""
        return row["kind"] == "online" and not row["file"]

    def version(self, row: Any) -> str:
        """Return a text that changes when the pages change, so that a browser can keep them."""
        if self.is_remote(row):
            return f"w{hash_of(' '.join(page.url or str(page.data) for page in self._online.pages(row)))}"
        return f"{int(row['modified'])}-{row['size']}"

    def sizes(self, row: Any) -> list[list[int]]:
        """Return the width and height of all pages. Zeros mean that nobody knows them."""
        if self.is_remote(row):
            return [[0, 0]] * len(self._online.pages(row))
        path, kind = self.locate(row)
        return [[int(width), int(height)] for width, height in self.look(path, kind, sizes=True)["sizes"]]

    def texts(self, row: Any) -> dict[int, str]:
        """Return the pages that are a text and no picture."""
        if not self.is_remote(row):
            return {}
        pages = self._online.pages(row)
        return {at: str(page.data["text"]) for at, page in enumerate(pages) if "text" in page.data}

    def page(self, row: Any, at: int, edge: int, job: Job | None = None) -> tuple[bytes, str]:
        """Return one page and its type, which its first bytes decide."""
        edge = min(EDGES, key=lambda known: abs(known - edge)) if edge else 0
        if self.is_remote(row):
            path, kind, at = self._online.picture(row, at), "picture", 0
        else:
            path, kind = self.locate(row)
        task = {"do": "page", "path": str(path), "kind": kind, "at": at, "edge": edge}
        if edge == THUMB:
            target = self._cache.place(f"{path}\0{row['size']}\0{row['modified']}\0{at}")
            if not target.is_file():
                self._save(target, self.ask(task, job))
            data = target.read_bytes()
        else:
            data = self.ask(task, job)
        media_type = picture_type(data[:16])
        if not media_type:
            raise Problem("This page cannot be shown.")
        return data, media_type

    def _save(self, target: Path, data: bytes) -> None:
        if not picture_type(data[:16]):
            raise Problem("This page cannot be shown.")
        self._cache.write(target, data)

    def cover(self, work: int) -> Path | None:
        """Return the small cover of a work: its own, or a page of its first chapter."""
        row = self._library.row(work)
        if row["cover"] and row["origin"] not in LOCAL:
            target = self._cache.place(f"online\0{row['origin']}\0{row['key']}\0{row['cover']}")
            if target.is_file():
                return target
            try:
                self._save(target, self.ask({"do": "shrink", "path": str(self._online.cover(row))}))
                return target
            except Problem as exc:
                log.debug("A cover could not be loaded: %s", exc)
        rows = self._library.first_chapter(work)
        if rows is None or rows["problem"]:
            return None
        target = self._cache.place(f"cover\0{rows['id']}\0{rows['size']}\0{rows['modified']}\0{rows['file']}")
        if not target.is_file():
            path, kind = self.locate(rows)
            data = self.ask({"do": "cover", "path": str(path), "kind": kind, "at": rows["front"]})
            if picture_type(data[:16]) != "image/webp":
                return None
            self._cache.write(target, data)
        return target
