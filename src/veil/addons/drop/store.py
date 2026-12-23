# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The files of Drop: how much may be there, how they arrive and when they go.

A file is stored under a random id without its name. While it arrives, it ends in ``.part``,
and its whole size is already counted, so that several devices together cannot send too much.
The database always knows a file before it exists and until it is gone.
"""

from __future__ import annotations

import errno
import hashlib
import logging
import os
import re
import shutil
import threading
import time
import uuid
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from io import FileIO
from pathlib import Path
from typing import Any

from veil.addons.drop.names import clean_name
from veil.core.database import Database, Migration
from veil.core.errors import Problem
from veil.core.inputs import OfferedFile
from veil.core.jobs import DISK_RESERVE
from veil.core.media_types import kind_of
from veil.core.zipping import unique
from veil.security.files import replace
from veil.security.paths import new_file_flags, open_for_changes, resolve_inside

log = logging.getLogger("veil")

MIGRATION: Migration = (
    "CREATE TABLE drop_files (id TEXT PRIMARY KEY, name TEXT NOT NULL, size INTEGER NOT NULL,"
    " state TEXT NOT NULL, created REAL NOT NULL, expires REAL) WITHOUT ROWID",
)
ARRIVING, READY, LEAVING = "arriving", "ready", "leaving"
MAX_FILES = 500
PART = 8 * 1000**2  # Each part is checked and written to the disk before the next one.
SILENCE = 300.0  # Seconds until an upload without news is given up.
TRY_AGAIN = 60.0  # Windows cannot delete a file while somebody downloads it.
LONGEST_WAIT = 86400.0  # A computer may sleep in between.
ENDING = ".part"
_ID = re.compile(r"[0-9a-f]{32}")


@dataclass
class Arrival:
    """An upload that is not complete."""

    id: str
    size: int
    seen: float
    received: int = 0
    turn: int = 0  # Only the newest request may write. An older one may still hang in a dead connection.


class DropStore:
    """All methods may be called by any thread."""

    def __init__(
        self,
        database: Database,
        folder: Path,
        *,
        capacity: Callable[[], int],
        keep: Callable[[], float | None],
        changed: Callable[[], None],
    ) -> None:
        self._database = database
        self._folder = folder
        self._capacity = capacity
        self._keep = keep
        self._changed = changed
        self._lock = threading.RLock()
        self._arrivals: dict[str, Arrival] = {}
        self._timer: threading.Timer | None = None
        self._closed = False
        self._recover()

    def close(self) -> None:
        with self._lock:
            self._closed = True
            if self._timer is not None:
                self._timer.cancel()

    # --- What is there ---

    def public(self) -> dict[str, Any]:
        with self._lock:
            self.tidy()
            rows = self._database.read(
                "SELECT id, name, size, created, expires FROM drop_files WHERE state = ? ORDER BY created DESC",
                READY,
            )
            arriving = sum(arrival.size for arrival in self._arrivals.values())
            return {
                "files": [
                    {
                        "id": row["id"], "name": row["name"], "kind": kind_of(row["name"]) or "",
                        "size": row["size"], "created": row["created"], "expires": row["expires"],
                    }
                    for row in rows
                ],
                "used": sum(row["size"] for row in rows), "arriving": arriving, "capacity": self._capacity(),
                "room": self._room(), "most": MAX_FILES,
            }  # fmt: skip

    def find(self, file_id: str) -> OfferedFile | None:
        """Return a complete file with the name for people."""
        rows = self._rows("id = ? AND state = ?", file_id, READY)
        path = resolve_inside(self._folder, file_id) if rows and _ID.fullmatch(file_id) else None
        return OfferedFile(path, rows[0]["name"]) if path else None

    def largest_capacity(self) -> int:
        """How much Drop could hold now without filling the disk."""
        with self._lock:
            return max(0, self._stored() + self._free())

    def _rows(self, where: str = "1", *values: Any) -> list[Any]:
        return self._database.read(f"SELECT * FROM drop_files WHERE {where}", *values)  # noqa: S608 - fixed texts

    def _stored(self) -> int:
        """Count everything, also files that have not arrived completely or cannot be deleted yet."""
        return int(self._database.read("SELECT COALESCE(SUM(size), 0) AS n FROM drop_files")[0]["n"])

    def _free(self) -> int:
        """Return what other files may use: not the reserve, nor what is promised to uploads."""
        promised = sum(arrival.size - arrival.received for arrival in self._arrivals.values())
        return shutil.disk_usage(self._folder).free - DISK_RESERVE - promised

    def _room(self) -> int:
        return max(0, min(self._capacity() - self._stored(), self._free()))

    # --- Uploads ---

    def start(self, name: str, size: object) -> dict[str, Any]:
        """Reserve the space for a file before any of it arrives."""
        if not isinstance(size, int) or isinstance(size, bool) or size < 0:
            raise Problem("Veil could not read this request.")
        with self._lock:
            if self._closed:
                raise Problem("Veil is closing.", status=503)
            self.tidy()
            with self._database.transaction():
                rows = self._rows()
                if len(rows) >= MAX_FILES:
                    raise Problem(
                        f"Drop holds up to {MAX_FILES} files. Delete some of them first.", status=507
                    )
                if self._stored() + size > self._capacity():
                    raise Problem(
                        "There is not enough room left in Drop. Delete some files first.", status=507
                    )
                if size > self._free():
                    raise Problem("The computer with Veil does not have enough free disk space.", status=507)
                arrival = Arrival(uuid.uuid4().hex, size, time.monotonic())
                name = unique("", clean_name(name), {row["name"].casefold() for row in rows})
                self._database.write(
                    "INSERT INTO drop_files VALUES (?, ?, ?, ?, ?, NULL)",
                    arrival.id, name, size, ARRIVING, time.time(),
                )  # fmt: skip
                os.close(os.open(self._folder / f"{arrival.id}{ENDING}", new_file_flags(), 0o600))
            self._arrivals[arrival.id] = arrival
            self._schedule()
        self._changed()
        return {"id": arrival.id, "sent": 0, "part": PART}

    def _arrival(self, file_id: str) -> Arrival:
        arrival = self._arrivals.get(file_id)
        if arrival is None:
            raise Problem("This upload has ended. Please send the file again.", status=404, code="gone")
        return arrival

    def progress(self, file_id: str) -> int:
        """Tell a device that lost the connection how much has arrived safely."""
        with self._lock:
            if rows := self._rows("id = ? AND state = ?", file_id, READY):
                return int(rows[0]["size"])
            return self._arrival(file_id).received

    def receive(self, file_id: str, start: int, length: int, checksum: str) -> Part:
        """Take the next part of a file. A newer request replaces one that hangs."""
        with self._lock:
            arrival = self._arrival(file_id)
            if start != arrival.received:
                raise _wrong_place()
            if start + length > arrival.size:
                self._give_up(arrival)
                raise _too_long()
            if not 0 < length <= PART:
                raise Problem("Veil could not read this request.", status=413)
            arrival.turn += 1
            arrival.seen = time.monotonic()
            return Part(self, arrival, length, checksum, self._open(arrival))

    def _open(self, arrival: Arrival) -> FileIO:
        """Open the unfinished file behind the last safe byte."""
        path = resolve_inside(self._folder, f"{arrival.id}{ENDING}")
        if path is None:
            self._give_up(arrival)
            raise Problem("This upload has ended. Please send the file again.", status=404, code="gone")
        file = open_for_changes(path)
        file.seek(arrival.received)
        file.truncate()
        return file

    def write(self, part: Part, data: bytes) -> None:
        """Write what has arrived. Trust no announced length: count, and look at the disk each time."""
        with self._lock:
            arrival = part.arrival
            if self._arrivals.get(arrival.id) is not arrival:
                raise Problem("This upload has ended. Please send the file again.", status=404, code="gone")
            if part.turn != arrival.turn:
                raise _wrong_place()
            if (
                part.written + len(data) > part.length
                or arrival.received + part.written + len(data) > arrival.size
            ):
                self._give_up(arrival)
                raise _too_long()
            if shutil.disk_usage(self._folder).free - len(data) < DISK_RESERVE:
                self._give_up(arrival)
                raise Problem("The computer with Veil does not have enough free disk space.", status=507)
            try:
                rest = memoryview(data)
                while rest:
                    rest = rest[part.file.write(rest) :]
            except OSError as exc:
                self._give_up(arrival)
                if exc.errno in {errno.ENOSPC, errno.EDQUOT}:
                    raise Problem(
                        "The computer with Veil does not have enough free disk space.", status=507
                    ) from None
                raise
            part.written += len(data)
            arrival.seen = time.monotonic()

    def accept(self, part: Part) -> int:
        """Count a part that arrived completely and undamaged. Return how much is there now."""
        with self._lock:
            arrival = self._arrival(part.arrival.id)
            if part.turn != arrival.turn or part.written != part.length:
                raise _wrong_place()
            arrival.received += part.written
            arrival.seen = time.monotonic()
            return arrival.received

    def finish(self, file_id: str) -> dict[str, Any]:
        """Give a complete file its place. May be called again if the answer got lost."""
        with self._lock:
            rows = self._rows("id = ?", file_id)
            if rows and rows[0]["state"] == READY:
                return {"id": file_id, "name": rows[0]["name"], "size": rows[0]["size"]}
            arrival = self._arrival(file_id)
            path = resolve_inside(self._folder, f"{file_id}{ENDING}")
            if arrival.received != arrival.size or path is None or path.stat().st_size != arrival.size:
                raise _wrong_place()
            replace(path, self._folder / file_id)
            (created,) = self._database.next_times("drop_files")
            self._database.write(
                "UPDATE drop_files SET state = ?, created = ?, expires = ? WHERE id = ?",
                READY, created, self._expiry(), file_id,
            )  # fmt: skip
            del self._arrivals[file_id]
            self._schedule()
        self._changed()
        return {"id": file_id, "name": rows[0]["name"], "size": arrival.size}

    def add(self, name: str, path: Path) -> str:
        """Take a copy of a file of this computer, under the same rules as an upload."""
        size = path.stat().st_size
        file_id = str(self.start(name, size)["id"])
        try:
            with path.open("rb") as source:
                for start in range(0, size, PART):
                    data = source.read(PART)
                    part = self.receive(file_id, start, len(data), hashlib.sha256(data).hexdigest())
                    try:
                        part.write(data)
                        part.finish()
                    finally:
                        part.close()
            return str(self.finish(file_id)["name"])
        except BaseException:
            self.cancel(file_id)
            raise

    def cancel(self, file_id: str) -> None:
        with self._lock:
            if arrival := self._arrivals.get(file_id):
                self._give_up(arrival)

    def _give_up(self, arrival: Arrival) -> None:
        self._arrivals.pop(arrival.id, None)
        self._leave([arrival.id])

    # --- Deleting ---

    def remove(self, ids: Iterable[str]) -> None:
        """Delete complete files. Unknown ids are gone already."""
        wanted = set(ids)
        with self._lock:
            self._leave([row["id"] for row in self._rows("state = ?", READY) if row["id"] in wanted])

    def _leave(self, ids: Iterable[str]) -> None:
        """Hide files at once and delete them. If that fails now, the database remembers it."""
        with self._database.transaction():
            for file_id in ids:
                self._database.write("UPDATE drop_files SET state = ? WHERE id = ?", LEAVING, file_id)
        self._sweep()
        self._schedule()
        self._changed()

    def _sweep(self) -> None:
        for row in self._rows("state = ?", LEAVING):
            try:
                for name in (row["id"], f"{row['id']}{ENDING}"):
                    (self._folder / name).unlink(missing_ok=True)
            except OSError as exc:
                log.debug("A file of Drop could not be deleted yet: %s", type(exc).__name__)
                continue
            self._database.write("DELETE FROM drop_files WHERE id = ?", row["id"])

    def tidy(self) -> None:
        """Delete what is too old, and uploads that were interrupted for too long."""
        with self._lock:
            silent = [
                arrival.id
                for arrival in self._arrivals.values()
                if time.monotonic() - arrival.seen >= SILENCE
            ]
            for file_id in silent:
                del self._arrivals[file_id]
            old = [row["id"] for row in self._rows("state = ? AND expires <= ?", READY, time.time())]
            if silent or old:
                self._leave(silent + old)
            elif self._rows("state = ? LIMIT 1", LEAVING):
                self._sweep()
                self._schedule()

    def _recover(self) -> None:
        """Bring files and database together after an end at any moment."""
        with self._lock:
            # Uploads do not survive a restart. The devices send these files again.
            self._database.write("UPDATE drop_files SET state = ? WHERE state = ?", LEAVING, ARRIVING)
            self._sweep()
            known = {row["id"] for row in self._rows()}
            found = {
                entry.name: entry
                for entry in os.scandir(self._folder)
                if entry.is_file(follow_symlinks=False)
            }
            for name, entry in found.items():
                if name.endswith(ENDING) and name.removesuffix(ENDING) not in known:
                    Path(entry.path).unlink(missing_ok=True)
                elif _ID.fullmatch(name) and name not in known:
                    # This happens if somebody brings back an older copy of the database. Lose nothing.
                    self._database.write(
                        "INSERT INTO drop_files VALUES (?, ?, ?, ?, ?, ?)",
                        name, "Recovered file", entry.stat().st_size, READY, time.time(), self._expiry(),
                    )  # fmt: skip
            for file_id in known - set(found):
                self._database.write("DELETE FROM drop_files WHERE id = ? AND state = ?", file_id, READY)
            self.tidy()
            self._schedule()

    # --- Time ---

    def _expiry(self) -> float | None:
        keep = self._keep()
        return None if keep is None else time.time() + keep

    def keep_changed(self) -> None:
        """Files that are there already get the whole new time, so that none disappears at once."""
        with self._lock:
            self._database.write("UPDATE drop_files SET expires = ? WHERE state = ?", self._expiry(), READY)
            self._schedule()
        self._changed()

    def _schedule(self) -> None:
        """Set one timer for whatever comes next. Without a reason, nothing runs."""
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None
        waits = [SILENCE - (time.monotonic() - arrival.seen) for arrival in self._arrivals.values()]
        first = self._database.read("SELECT MIN(expires) AS first FROM drop_files WHERE state = ?", READY)[0][
            "first"
        ]
        if first is not None:
            waits.append(first - time.time())
        if self._rows("state = ? LIMIT 1", LEAVING):
            waits.append(TRY_AGAIN)
        if waits and not self._closed:
            self._timer = threading.Timer(min(LONGEST_WAIT, max(1.0, min(waits))), self._wake)
            self._timer.daemon = True
            self._timer.start()

    def _wake(self) -> None:
        with self._lock:
            if not self._closed:
                self.tidy()
                self._schedule()


class Part:
    """A part of a file while it arrives. It only counts once it is complete and undamaged."""

    def __init__(self, store: DropStore, arrival: Arrival, length: int, checksum: str, file: FileIO) -> None:
        self._store = store
        self._checksum = checksum
        self._hash = hashlib.sha256()
        self.arrival = arrival
        self.turn = arrival.turn
        self.length = length
        self.file = file
        self.written = 0

    def write(self, data: bytes) -> None:
        self._store.write(self, data)
        self._hash.update(data)

    def finish(self) -> dict[str, Any]:
        if self._hash.hexdigest() != self._checksum:
            raise Problem("A part of the file was damaged on its way.", status=422, code="damaged")
        os.fsync(self.file.fileno())
        return {"sent": self._store.accept(self)}

    def close(self) -> None:
        self.file.close()
        self._store.tidy()  # Windows can only delete a file of a failed upload now.


def _wrong_place() -> Problem:
    return Problem("The upload continues at another place.", status=409, code="offset")


def _too_long() -> Problem:
    return Problem("The file is larger than announced.", status=413)
