# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The SQLite database: numbered migrations, backups and short transactions."""

from __future__ import annotations

import os
import shutil
import sqlite3
import threading
import time
from collections.abc import Iterator, Mapping, Sequence
from contextlib import AbstractContextManager, closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from veil.core.errors import Problem
from veil.core.i18n import N
from veil.security.files import make_private, private_folder, replace

MAX_BACKUPS = 5
BUSY_TIMEOUT = 5.0
# One migration is a list of SQL statements. Released migrations never change.
Migration = tuple[str, ...]


NEWER = N("Your data was saved by a newer version of Veil. Install the newest version again.")


class DatabaseError(RuntimeError):
    """A problem that keeps Veil from starting. The message is for the user."""


def fit(path: Path, components: Mapping[str, Sequence[Migration]]) -> bool:
    """Go back to the newest copy that this version of Veil can read, if a newer version changed this database.

    After an update that did not work, the launcher brings back only the database of the owner. All others find their own
    way back here, before they are opened. Return whether that was necessary.
    """
    if not path.is_file() or _fits(path, components):
        return False
    for copy in sorted((path.parent / "backups").glob("veil-*.db"), reverse=True):
        if not _fits(copy, components):
            continue
        new = path.with_name(f"{path.name}.new")
        new.unlink(missing_ok=True)
        os.close(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
        with new.open("wb") as target, copy.open("rb") as source:
            shutil.copyfileobj(source, target)
            target.flush()
            os.fsync(target.fileno())
        # The log first: applied to another database, it would destroy it.
        for name in (f"{path.name}-wal", f"{path.name}-shm"):
            path.with_name(name).unlink(missing_ok=True)
        replace(new, path)
        return True
    raise DatabaseError(NEWER)


def _fits(path: Path, components: Mapping[str, Sequence[Migration]]) -> bool:
    try:
        with closing(sqlite3.connect(path)) as database:
            rows = database.execute("SELECT component, MAX(number) FROM migrations GROUP BY component")
            return all(name not in components or number <= len(components[name]) for name, number in rows)
    except sqlite3.DatabaseError:
        return True  # Opening it says what is wrong.


SAFETY = "NORMAL"  # A loss of power may cost the last changes, but never damages the file. Tests that lose no power use OFF.


class Database:
    """One connection, shared by all threads and guarded by a lock."""

    def __init__(self, path: Path) -> None:
        self.path = path
        private_folder(path.parent)
        # Create the file ourselves, so that it is private from the first moment.
        os.close(os.open(path, os.O_RDWR | os.O_CREAT, 0o600))
        make_private(path)
        self._lock = threading.RLock()
        self._connection = sqlite3.connect(
            path, timeout=BUSY_TIMEOUT, isolation_level=None, check_same_thread=False
        )
        self._connection.row_factory = sqlite3.Row
        try:
            for pragma in ("journal_mode = WAL", f"synchronous = {SAFETY}", "foreign_keys = ON",
                           "cache_size = -1024", "secure_delete = ON", "trusted_schema = OFF"):  # fmt: skip
                self._connection.execute(f"PRAGMA {pragma}")
            self._connection.execute(
                "CREATE TABLE IF NOT EXISTS migrations (component TEXT, number INTEGER, applied_at REAL,"
                " PRIMARY KEY (component, number))"
            )
        except sqlite3.DatabaseError as exc:
            self._connection.close()
            raise DatabaseError(
                N("Veil's database is damaged. Restore a copy from {folder}.", folder=self._backup_folder)
            ) from exc

    @property
    def lock(self) -> AbstractContextManager[Any]:
        """For parts that are also called inside of a transaction. A second lock of their own could wait for this one forever."""
        return self._lock

    @property
    def _backup_folder(self) -> Path:
        return self.path.parent / "backups"

    def read(self, sql: str, *values: Any) -> list[sqlite3.Row]:
        with self._lock:
            return self._run(sql, values).fetchall()

    def write(self, sql: str, *values: Any) -> int:
        """Run one statement and return the number of changed rows."""
        with self._lock:
            return self._run(sql, values).rowcount

    def _run(self, sql: str, values: tuple[Any, ...]) -> sqlite3.Cursor:
        try:
            return self._connection.execute(sql, values)
        except OverflowError:
            # A page can send any number, but nothing has a number that is this large.
            raise Problem("This does not exist.", status=404) from None

    @contextmanager
    def transaction(self) -> Iterator[None]:
        """Run several statements completely or not at all. May be nested."""
        with self._lock:
            if self._connection.in_transaction:
                yield
                return
            self._connection.execute("BEGIN IMMEDIATE")
            try:
                yield
            except BaseException:
                self._connection.execute("ROLLBACK")
                raise
            self._connection.execute("COMMIT")

    def next_times(self, table: str, count: int = 1) -> list[float]:
        """Return times for new rows, newest first. They always come after all rows of ``table``.

        The clock alone gives no order: on Windows it often stands still for 16 ms.
        """
        newest = self.read(f"SELECT MAX(created) AS newest FROM {table}")[0]["newest"]  # noqa: S608 - fixed names
        start = max(time.time(), newest or 0.0)
        return [start + (count - number) / 1000 for number in range(count)]

    def migrate(self, components: Mapping[str, Sequence[Migration]]) -> None:
        """Bring all tables up to date. An existing database is backed up first."""
        applied: dict[str, int] = {
            row["component"]: row["newest"]
            for row in self.read("SELECT component, MAX(number) AS newest FROM migrations GROUP BY component")
        }
        for component, migrations in components.items():
            if applied.get(component, 0) > len(migrations):
                raise DatabaseError(NEWER)
        if not any(len(steps) > applied.get(name, 0) for name, steps in components.items()):
            return
        if applied:
            self.backup("before-update")
        with self.transaction():
            for component, migrations in components.items():
                for number, statements in enumerate(migrations, start=1):
                    if number <= applied.get(component, 0):
                        continue
                    for statement in statements:
                        self._connection.execute(statement)
                    self.write("INSERT INTO migrations VALUES (?, ?, ?)", component, number, time.time())

    def backup(self, reason: str) -> Path:
        """Copy the database while it is in use. Only the newest copies are kept."""
        folder = private_folder(self._backup_folder)
        path = folder / f"veil-{datetime.now(UTC):%Y%m%d-%H%M%S-%f}-{reason}.db"
        os.close(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
        self.copy_to(path)
        for old in sorted(folder.glob("veil-*.db"))[:-MAX_BACKUPS]:
            old.unlink(missing_ok=True)
        return path

    def copy_to(self, path: Path) -> None:
        """Copy everything as it is at this moment into the empty file ``path``."""
        with self._lock:
            target = sqlite3.connect(path)
            try:
                self._connection.backup(target)
            finally:
                target.close()

    def relax(self) -> None:
        """Give back the memory that only makes the next questions quicker, and tidy up what was written."""
        with self._lock:
            if self._connection.in_transaction:
                return
            for pragma in ("optimize", "wal_checkpoint(TRUNCATE)", "shrink_memory"):
                self._connection.execute(f"PRAGMA {pragma}").fetchall()

    def scrub(self) -> None:
        """Leave nothing in the file of what was deleted. Usually, SQLite only marks such places as free."""
        with self._lock:
            self._connection.execute("VACUUM")
            self._connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")

    def close(self) -> None:
        with self._lock:
            self._connection.close()
