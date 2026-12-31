# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""All parts of Folio, put together. Only loaded when somebody opens Folio, so Veil starts faster."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Sequence
from typing import Any

from veil.addons.folio.backup import Backup
from veil.addons.folio.books import Books
from veil.addons.folio.checks import Checks
from veil.addons.folio.downloads import Downloader
from veil.addons.folio.everywhere import Everywhere
from veil.addons.folio.extensions import Extensions
from veil.addons.folio.feeds import Feeds
from veil.addons.folio.folders import FolderScan
from veil.addons.folio.library import MAX_WORDS, Library
from veil.addons.folio.online import Online, Source
from veil.addons.folio.repositories import Repositories
from veil.addons.folio.sites import Sites
from veil.addons.folio.store import BookStore
from veil.addons.folio.taking import Taker
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.inputs import FilePage, OfferedFile
from veil.core.job import UNFINISHED, Job

GIGABYTE = 1000**3
RESCAN_AFTER = 60.0


class Desk:
    def __init__(self, context: AddonContext, clock: Callable[[], float]) -> None:
        self._context = context
        self.library = Library(context.database, clock)
        self.folders = FolderScan(context.database, self.library, lambda: context.folders("folders"))
        self.store = BookStore(
            context.database, context.storage, lambda: int(context.settings.get("capacity")) * GIGABYTE, clock
        )
        self.feeds = Feeds(context, self.library, clock)
        self.online = Online(context, self.library, self._source)
        self.repositories = Repositories(context, clock)
        self.books = Books(context, self.library, self.folders, self.store, self.online)
        self.extensions = Extensions(context, self.books.ask, self.repositories, clock)
        self.checks = Checks(context, self.extensions)
        self.sites = Sites(context, self.library, self.extensions)
        self.everywhere = Everywhere(context, self.sites)
        self.taker = Taker(context, self.library, self.books, self.store)
        self.downloader = Downloader(context, self.library, self.books, self.store, self.online)
        self.backup = Backup(context, self.library, self.folders.folders, self.repositories)
        self._lock = threading.Lock()
        self._scan = ""  # The id of the last search for files.
        self.scanned = -RESCAN_AFTER
        self._awaited = False  # Somebody has just chosen folders, and wants to see what is in them.
        self.store.tidy()
        self.extensions.tidy()

    def close(self) -> None:
        self.books.close()

    def _source(self, origin: str) -> Source | None:
        kind, _, name = origin.partition(":")
        if kind == "ext":
            return self.sites.source(name)
        return self.feeds.source(name) if kind == "feed" else None

    def delete(self, chapters: Sequence[int]) -> int:
        """Delete the files that Folio itself keeps for these chapters. Return how many there were."""
        files = []
        database = self._context.database
        with database.transaction():
            for chapter in chapters:
                for row in database.read(
                    "SELECT file, kind FROM folio_chapters WHERE id = ? AND file <> ''", chapter
                ):
                    files.append(row["file"])
                    if row["kind"] == "online":  # It can be read from the internet again.
                        database.write("UPDATE folio_chapters SET file = '' WHERE id = ?", chapter)
                    else:
                        self.library.leave(chapter)
        self.store.remove(files)
        self.library.tidy()
        return len(files)

    # --- Looking for files ---

    def folders_changed(self) -> None:
        self.scanned = -RESCAN_AFTER
        self._awaited = True
        self.folders.forget_except(self._context.settings.get("folders"))
        self._context.tell_pages()

    def start_scan(self, *, background: bool = False) -> dict[str, Any]:
        """Look for new files. There is only one search at a time."""
        with self._lock:
            running = self._context.job(self._scan)
            if running is not None and running.state in UNFINISHED:
                return running.snapshot() if background else self._context.hurry(running).snapshot()
            if not self.folders.folders():
                raise Problem("Choose the folders with your comics and books first.")
            job = self._context.submit(
                "scan", {}, title="Looking for comics and books", background=background
            )
            self._scan = job.id
            return job.snapshot()

    def scan_if_old(self) -> dict[str, Any] | None:
        """Look for new files if the last search was a while ago. Nothing ever does this by itself."""
        if not self._context.settings.get("folders") or time.monotonic() - self.scanned <= RESCAN_AFTER:
            return None
        try:
            return self.start_scan(background=not self._awaited)
        except Problem:
            return None  # What is already known can still be shown.

    def run_scan(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        before = self._context.settings.get("folders")
        result = self.folders.scan(
            job.check, lambda seen: job.progress(done=seen, current=f"{seen:,} chapters")
        )
        if self._context.settings.get("folders") == before:
            self.scanned = time.monotonic()
            self._awaited = False
        else:  # The user chose other folders in the meantime.
            self.folders.forget_except(self._context.settings.get("folders"))
        if result["changed"]:
            self._context.tell_pages()
        if self.taker.unknown():
            self.taker.learn(job, params)
        return result

    # --- Files for other addons ---

    def find_files(self, search: str, start: int, limit: int) -> FilePage:
        """Return the chapters that are files. Folders with pictures are none."""
        where, values = (
            ["c.gone = 0", "c.problem = ''", "(c.file <> '' OR c.kind IN ('zip', 'pdf'))"],
            list[Any](),
        )
        for word in search.casefold().split()[:MAX_WORDS]:
            where.append("instr(w.search || char(10) || lower(c.title), ?) > 0")
            values.append(word)
        tables = f"folio_chapters c JOIN folio_works w ON w.id = c.work WHERE {' AND '.join(where)}"
        read = self._context.database.read
        rows = read(
            f"SELECT c.id, c.size FROM {tables} ORDER BY w.sort, w.id, c.place LIMIT ? OFFSET ?",  # noqa: S608
            *values, limit, start,
        )  # fmt: skip
        items = []
        for found in rows:
            row = self.library.chapter(found["id"])
            items.append({
                "id": str(row["id"]), "name": self.downloader.file_name(row, row["file_kind"] or row["kind"]), "kind": "book",
                "size": row["size"], "thumb": f"/api/addons/folio/cover/{row['work']}",
            })  # fmt: skip
        return FilePage(items, read(f"SELECT COUNT(*) AS n FROM {tables}", *values)[0]["n"])  # noqa: S608

    def locate_file(self, chapter: int) -> OfferedFile | None:
        try:
            row = self.library.chapter(chapter)
            path, kind = self.books.locate(row)
        except Problem:
            return None
        return OfferedFile(path, self.downloader.file_name(row, kind)) if kind != "images" else None
