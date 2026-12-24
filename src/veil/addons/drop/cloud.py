# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Files of Drop that are kept at a service, such as a cloud or a device at home.

A file arrives on this computer first, so that it can be used at once and nothing is lost without a connection. Then
one thread sends it to the service, looks whether all of it is there, and deletes the copy here a little later. The
thread ends when there is nothing to do. The name of a file never leaves this computer.

``service`` in the table says where a file belongs, ``stored`` how far it got, and ``here`` whether a copy is on this
computer. ``until`` is the time at which that copy goes.
"""

from __future__ import annotations

import logging
import os
import re
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, BinaryIO

from veil.core.database import Database, Migration
from veil.core.errors import Problem
from veil.core.services.base import Download
from veil.core.services.folder import ScopedFolder
from veil.security.files import replace
from veil.security.paths import new_file_flags

log = logging.getLogger("veil")

MIGRATION: Migration = (
    "ALTER TABLE drop_files ADD COLUMN service TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE drop_files ADD COLUMN stored INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE drop_files ADD COLUMN here INTEGER NOT NULL DEFAULT 1",
    "ALTER TABLE drop_files ADD COLUMN until REAL",
)
NOTHING, TRYING, STORED = 0, 1, 2  # Of a file at the service.
READY, LEAVING = "ready", "leaving"
FETCHING = ".fetch"
WAITS = (60.0, 300.0, 900.0, 3600.0)  # Seconds until a service that does not answer is asked again.
KEEP_SENT = 3600.0  # The other device often wants a file right after it was sent.
KEEP_FETCHED = 86400.0
LOOK = 8 * 1024**2  # Bytes until the disk is looked at again.
TELL = 1.0  # Seconds between two messages about the progress.
_ID = re.compile(r"[0-9a-f]{32}")
_WORK = f"service != '' AND ((state = '{LEAVING}' AND stored > 0) OR (state = '{READY}' AND stored < {STORED} AND here = 1))"  # fmt: skip


class _Stop(Exception):
    """The file is not wanted any more, or Veil ends."""


@dataclass
class Trouble:
    text: str
    tries: int
    until: float


class Cloud:
    """Works for ``DropStore`` and shares its lock. All methods may be called by any thread."""

    def __init__(self, database: Database, folder: Path, lock: threading.RLock, *, open_folder: Callable[[str], ScopedFolder],
                 changed: Callable[[], None], schedule: Callable[[], None], free: Callable[[], int]) -> None:  # fmt: skip
        self._database = database
        self._folder = folder
        self._lock = lock
        self._open = open_folder
        self._changed = changed
        self._schedule = schedule
        self._free = free  # How much may be written, besides the reserve and what is promised to uploads.
        self._trouble: dict[str, Trouble] = {}
        self._looked: set[str] = set()  # Services whose folder was compared with the table.
        self._running = False
        self._closed = False
        self._stopped = False
        self._told = 0.0
        self._fetching = threading.Lock()  # One file at a time comes back.
        self.current = ""
        self.sent = 0

    def close(self) -> None:
        self._closed = True

    # --- What to do next ---

    def _next(self) -> Any:
        rows = self._database.read(f"SELECT * FROM drop_files WHERE {_WORK} ORDER BY state = '{LEAVING}' DESC, created")  # noqa: S608 - fixed texts  # fmt: skip
        now = time.monotonic()
        return next((row for row in rows if (trouble := self._trouble.get(row["service"])) is None or trouble.until <= now), None)  # fmt: skip

    def wait(self) -> float | None:
        """Seconds until a service should be asked again, if something still waits for one."""
        waiting = {row["service"] for row in self._database.read(f"SELECT DISTINCT service FROM drop_files WHERE {_WORK}")}  # noqa: S608 - fixed texts  # fmt: skip
        times = [trouble.until - time.monotonic() for service, trouble in self._trouble.items() if service in waiting]  # fmt: skip
        return max(0.0, min(times)) if times else None

    def wake(self) -> None:
        with self._lock:
            if self._closed or self._running or self._next() is None:
                return
            self._running = True
        threading.Thread(target=self._run, name="drop-cloud", daemon=True).start()

    def again(self) -> None:
        """Try at once, because a person asked for it."""
        with self._lock:
            for trouble in self._trouble.values():
                trouble.until = 0.0
        self.wake()

    def problem(self, service: str) -> str:
        trouble = self._trouble.get(service)
        return trouble.text if trouble else ""

    def stop(self, file_id: str) -> None:
        if self.current == file_id:
            self._stopped = True

    def _run(self) -> None:
        while True:
            with self._lock:
                row = None if self._closed else self._next()
                if row is None:
                    self._running = False
                    if not self._closed:
                        self._schedule()
                    return
                self.current, self.sent, self._stopped = row["id"], 0, False
            service = row["service"]
            try:
                self._look_around(service)
                if row["state"] == LEAVING:
                    self._delete(row)
                else:
                    self._send(row)
                self._trouble.pop(service, None)
            except _Stop:
                pass
            except Problem as exc:
                self._failed(service, str(exc), gone=exc.code == "no_service")
            except Exception:
                log.exception("Drop could not work with a service")
                self._failed(service, "Something unexpected happened at the service.")
            finally:
                self.current = ""
            self._changed()

    def _failed(self, service: str, text: str, *, gone: bool = False) -> None:
        with self._lock:
            if gone:  # The service was removed. What only waited for it stays here.
                self._left(
                    self._database.read(
                        "SELECT id FROM drop_files WHERE service = ? AND state = ?", service, LEAVING
                    )
                )
                self._database.write(
                    "UPDATE drop_files SET service = '', stored = 0 WHERE service = ? AND stored < ?", service, STORED
                )  # fmt: skip
                return
            before = self._trouble.get(service)
            tries = before.tries + 1 if before else 0
            wait = WAITS[min(tries, len(WAITS) - 1)]
            self._trouble[service] = Trouble(text, tries, time.monotonic() + wait)

    # --- Sending and deleting ---

    def _look_around(self, service: str) -> None:
        """Once after each start: delete unfinished uploads, and take back files that the table does not know."""
        if service in self._looked:
            return
        found = list(self._open(service).list())
        with self._lock:
            known = {row["id"] for row in self._database.read("SELECT id FROM drop_files")}
            for entry in found:
                if _ID.fullmatch(entry.name) and entry.name not in known:
                    # This happens if somebody brings back an older copy of the database. Lose nothing.
                    self._database.write(
                        "INSERT INTO drop_files (id, name, size, state, created, service, stored, here) VALUES (?, ?, ?, ?, ?, ?, ?, 0)",
                        entry.name, "Recovered file", max(0, entry.size), READY, time.time(), service, STORED,
                    )  # fmt: skip
        for entry in found:
            if _ID.fullmatch(entry.name.removesuffix(".part")) and entry.name.endswith(".part"):
                self._open(service).delete(entry.name)
        self._looked.add(service)

    def _tell(self, count: int) -> None:
        if self._closed or self._stopped:
            raise _Stop
        self.sent += count
        if time.monotonic() - self._told >= TELL:
            self._told = time.monotonic()
            self._changed()

    def _send(self, row: Any) -> None:
        file_id = row["id"]
        with self._lock:
            if self._stopped:
                raise _Stop
            self._database.write("UPDATE drop_files SET stored = ? WHERE id = ?", TRYING, file_id)
            try:
                source = (self._folder / file_id).open("rb")
            except FileNotFoundError:
                self._database.write("DELETE FROM drop_files WHERE id = ?", file_id)
                return
        with source:
            self._open(row["service"]).upload(file_id, source, row["size"], self._tell)
        with self._lock:
            self._database.write(
                "UPDATE drop_files SET stored = ?, until = ? WHERE id = ? AND state = ?",
                STORED, time.time() + KEEP_SENT, file_id, READY,
            )  # fmt: skip

    def _delete(self, row: Any) -> None:
        self._open(row["service"]).delete(row["id"])
        with self._lock:
            self._left([row])

    def _left(self, rows: Iterable[Any]) -> None:
        """The service has nothing of these files any more. Delete what is still on this computer."""
        for row in rows:
            try:
                (self._folder / row["id"]).unlink(missing_ok=True)
            except OSError:  # Windows cannot delete a file that something reads. Drop tries it again.
                self._database.write("UPDATE drop_files SET service = '', stored = 0 WHERE id = ?", row["id"])
            else:
                self._database.write("DELETE FROM drop_files WHERE id = ?", row["id"])

    # --- Copies on this computer ---

    def drop_copies(self, everything: bool = False) -> None:
        """Delete copies whose time is over, or all of them to make room."""
        rows = self._database.read(
            "SELECT id FROM drop_files WHERE state = ? AND stored = ? AND here = 1 AND (until <= ? OR ?)",
            READY, STORED, time.time(), everything,
        )  # fmt: skip
        for row in rows:
            try:
                (self._folder / row["id"]).unlink(missing_ok=True)
            except OSError:  # Windows cannot delete a file that somebody downloads right now.
                self._database.write("UPDATE drop_files SET until = ? WHERE id = ?", time.time() + 60, row["id"])  # fmt: skip
                continue
            self._database.write("UPDATE drop_files SET here = 0, until = NULL WHERE id = ?", row["id"])

    def used(self, row: Any) -> None:
        """A copy that is in use stays a little longer."""
        if row["until"] is not None and row["until"] - time.time() < KEEP_SENT / 2:
            with self._lock:
                self._database.write(
                    "UPDATE drop_files SET until = ? WHERE id = ?", time.time() + KEEP_SENT, row["id"]
                )
                self._schedule()

    def read(self, row: Any, start: int, end: int) -> Download:
        """Open a file at its service, from one byte up to another."""
        whole = start == 0 and end == row["size"]
        source: Download = self._open(row["service"]).download(row["id"], start, None if whole else end)
        if source.size != end - start:
            source.close()
            raise Problem("The file at the service is damaged.", status=502)
        return source

    def _need(self, size: int) -> None:
        if size > self._free():
            raise Problem("The computer with Veil does not have enough free disk space.", status=507)

    @staticmethod
    def _new(path: Path) -> BinaryIO:
        return os.fdopen(os.open(path, new_file_flags(), 0o600), "wb")

    def fetch(self, row: Any, tell: Callable[[int], None]) -> None:
        """Bring a file back to this computer. ``tell`` learns about every piece and may raise to stop."""
        goal, waiting = self._folder / row["id"], self._folder / f"{row['id']}{FETCHING}"
        with self._fetching:
            if goal.is_file():
                return
            self._need(row["size"])
            waiting.unlink(missing_ok=True)
            try:
                written = 0
                with self.read(row, 0, row["size"]) as source, self._new(waiting) as file:
                    while data := source.read(64 * 1024):
                        if written % LOOK < len(data):
                            self._need(row["size"] - written)
                        written += len(data)
                        file.write(data)
                        tell(len(data))
                if written != row["size"]:
                    raise Problem("The connection to the service was lost. Try again.", status=502)
                with self._lock:
                    rows = self._database.read("SELECT state FROM drop_files WHERE id = ?", row["id"])
                    if not rows or rows[0]["state"] != READY:
                        raise Problem("The file no longer exists.", status=404)
                    replace(waiting, goal)
                    self._database.write(
                        "UPDATE drop_files SET here = 1, until = ? WHERE id = ?", time.time() + KEEP_FETCHED, row["id"]
                    )  # fmt: skip
                    self._schedule()
            finally:
                waiting.unlink(missing_ok=True)
        self._changed()
