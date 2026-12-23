# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""All parts of Folio, put together. Only loaded when somebody opens Folio, so Veil starts faster."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Sequence
from typing import Any

from veil.addons.folio.books import Books
from veil.addons.folio.folders import FolderScan
from veil.addons.folio.library import Library
from veil.addons.folio.store import BookStore
from veil.addons.folio.taking import Taker
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.jobs import UNFINISHED, Job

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
        self.books = Books(context, self.library, self.folders, self.store)
        self.taker = Taker(context, self.library, self.books, self.store)
        self._lock = threading.Lock()
        self._scan = ""  # The id of the last search for files.
        self._scanned = -RESCAN_AFTER
        self.store.tidy()

    def close(self) -> None:
        self.books.close()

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
        self._scanned = -RESCAN_AFTER
        self.folders.forget_except(self._context.settings.get("folders"))
        self._context.tell_pages()

    def start_scan(self) -> dict[str, Any]:
        """Look for new files. There is only one search at a time."""
        with self._lock:
            running = self._context.job(self._scan)
            if running is not None and running.state in UNFINISHED:
                return running.snapshot()
            if not self.folders.folders():
                raise Problem("Choose the folders with your comics and books first.")
            job = self._context.submit("scan", {}, title="Looking for comics and books")
            self._scan = job.id
            return job.snapshot()

    def scan_if_old(self) -> dict[str, Any] | None:
        """Look for new files if the last search was a while ago. Nothing ever does this by itself."""
        if not self._context.settings.get("folders") or time.monotonic() - self._scanned <= RESCAN_AFTER:
            return None
        try:
            return self.start_scan()
        except Problem:
            return None  # What is already known can still be shown.

    def run_scan(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        before = self._context.settings.get("folders")
        result = self.folders.scan(
            job.check, lambda seen: job.progress(done=seen, current=f"{seen:,} chapters")
        )
        if self._context.settings.get("folders") == before:
            self._scanned = time.monotonic()
        else:  # The user chose other folders in the meantime.
            self.folders.forget_except(self._context.settings.get("folders"))
        if result["changed"]:
            self._context.tell_pages()
        if self.taker.unknown():
            self.taker.learn(job, params)
        return result
