# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The files that Folio keeps itself: comics that were handed to it, and downloaded chapters.

On the disk, a file only has a random id. The database knows it before it exists and until it is
gone, so nothing is left behind if Veil or the computer stops in between.
"""

from __future__ import annotations

import errno
import logging
import os
import re
import shutil
import threading
import time
import uuid
from collections.abc import Callable
from pathlib import Path

from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.i18n import N
from veil.core.jobs import DISK_RESERVE
from veil.security.files import replace
from veil.security.paths import new_file_flags, resolve_inside

log = logging.getLogger("veil")
READY, ARRIVING, LEAVING = "ready", "arriving", "leaving"
CHUNK = 1024 * 1024
MAX_FILES = 100_000
OLD = 24 * 3600.0
ENDING = ".part"
_ID = re.compile(r"[0-9a-f]{32}")
NO_SPACE = N("The computer with Veil does not have enough free disk space.")


class BookStore:
    """All methods may be called by any thread."""

    def __init__(self, database: Database, folder: Path, capacity: Callable[[], int],
                 clock: Callable[[], float] = time.time) -> None:  # fmt: skip
        self._database = database
        self._folder = folder
        self._capacity = capacity
        self._clock = clock
        self._lock = threading.RLock()

    def now(self) -> float:
        return self._clock()

    def path(self, file: str) -> Path | None:
        return resolve_inside(self._folder, file) if _ID.fullmatch(file) else None

    def used(self) -> int:
        return int(self._database.read("SELECT COALESCE(SUM(size), 0) AS n FROM folio_files")[0]["n"])

    def room(self) -> int:
        """Return how much may still be added. The reserve of the disk is never touched."""
        free = shutil.disk_usage(self._folder).free - DISK_RESERVE
        return max(0, min(self._capacity() - self.used(), free))

    def largest_capacity(self) -> int:
        return max(0, self.used() + shutil.disk_usage(self._folder).free - DISK_RESERVE)

    def check_room(self, size: int) -> None:
        if size > self._capacity() - self.used():
            raise Problem(
                "There is not enough room left in Folio. Delete some downloads, or allow more in its settings.",
                status=507,
            )
        if size > self.room():
            raise Problem(NO_SPACE, status=507)

    def add(self, path: Path, kind: str, check: Callable[[int], None] = lambda count: None) -> str:
        """Take a copy of a finished and checked file. Return its id."""
        size = path.stat().st_size
        file = uuid.uuid4().hex
        with self._lock:
            self.check_room(size)
            if self._database.read("SELECT COUNT(*) AS n FROM folio_files")[0]["n"] >= MAX_FILES:
                raise Problem("Folio cannot keep more files. Delete some downloads first.", status=507)
            self._database.write(
                "INSERT INTO folio_files VALUES (?, ?, ?, ?, ?)", file, kind, size, ARRIVING, self._clock()
            )
        temporary = self._folder / f"{file}{ENDING}"
        try:
            with (
                path.open("rb") as source,
                os.fdopen(os.open(temporary, new_file_flags(), 0o600), "wb") as target,
            ):
                left = size
                while left > 0 and (chunk := source.read(min(CHUNK, left))):
                    check(len(chunk))
                    target.write(chunk)
                    left -= len(chunk)
                target.flush()
                os.fsync(target.fileno())
            if left or temporary.stat().st_size != size:
                raise Problem("The file could not be written completely.")
            replace(temporary, self._folder / file)
            self._database.write("UPDATE folio_files SET state = ? WHERE id = ?", READY, file)
        except BaseException as exc:
            self.remove([file])
            if isinstance(exc, OSError) and exc.errno in {errno.ENOSPC, errno.EDQUOT}:
                raise Problem(NO_SPACE, status=507) from None
            raise
        return file

    def remove(self, files: list[str]) -> None:
        """Delete files. If that fails now, for example because somebody reads one, it is tried again later."""
        with self._database.transaction():
            for file in files:
                self._database.write("UPDATE folio_files SET state = ? WHERE id = ?", LEAVING, file)
        self.tidy()

    def tidy(self) -> None:
        """Finish what was not finished, and delete files that no chapter uses."""
        with self._lock:
            old = self._clock() - OLD
            unused = "id NOT IN (SELECT file FROM folio_chapters WHERE file <> '')"
            rows = self._database.read(
                f"SELECT id FROM folio_files WHERE state = ? OR (created < ? AND (state = ? OR {unused}))",  # noqa: S608
                LEAVING, old, ARRIVING,
            )  # fmt: skip
            for row in rows:
                try:
                    for name in (row["id"], f"{row['id']}{ENDING}"):
                        (self._folder / name).unlink(missing_ok=True)
                except OSError as exc:
                    log.debug("A file of Folio could not be deleted yet: %s", type(exc).__name__)
                    continue
                self._database.write("DELETE FROM folio_files WHERE id = ?", row["id"])
            self._remove_unknown(old)

    def _remove_unknown(self, old: float) -> None:
        """Delete files without a row, which only happens after a backup from another time was restored."""
        known = {row["id"] for row in self._database.read("SELECT id FROM folio_files")}
        for entry in self._folder.iterdir():
            name = entry.name.removesuffix(ENDING)
            if _ID.fullmatch(name) and name not in known and entry.is_file() and entry.stat().st_mtime < old:
                try:
                    entry.unlink()
                except OSError as exc:
                    log.debug("A file of Folio could not be deleted yet: %s", type(exc).__name__)
