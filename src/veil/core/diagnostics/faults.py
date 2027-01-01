# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What went wrong in the last months, for the owner: crashes, helpers that ended, work that took too long, updates that failed.

Nothing looks for faults. Whoever notices one writes it into the log of Veil, and ``Listener`` keeps it. Like the trail, a fault
only says where in the public code it happened. It never contains the text of an error, a name, an address or a path.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from collections import deque
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from veil.core.database import Database, Migration
from veil.core.diagnostics.crash import KILLED, POWER, UNKNOWN, Crash
from veil.core.diagnostics.frames import addon_in, of_error
from veil.core.errors import Problem

MIGRATIONS: tuple[Migration, ...] = (
    ("CREATE TABLE faults (id INTEGER PRIMARY KEY, mark TEXT UNIQUE, code TEXT NOT NULL, about TEXT NOT NULL, detail TEXT NOT NULL,"
     " version TEXT NOT NULL, trace TEXT NOT NULL, first REAL NOT NULL, last REAL NOT NULL, times INTEGER NOT NULL)",
     "CREATE INDEX faults_by_time ON faults (last)"),
)  # fmt: skip
CRITICAL, WARNING, INFO = "critical", "warning", "info"
# What can happen, and how bad that is.
CODES = {
    "stopped": CRITICAL,  # Veil ended by itself.
    "killed": CRITICAL,  # The system ended it, mostly because of the memory.
    "undone": CRITICAL,  # A new version did not start, so the one before came back.
    "ended": WARNING,  # Something outside ended Veil.
    "error": WARNING,  # Something unexpected in the code. Veil went on.
    "timeout": WARNING,  # A task was stopped, because it took far too long.
    "helper": WARNING,  # A helper process broke. The next work gets a new one.
    "update": WARNING,  # A new version could not be installed.
    "power": INFO,  # The computer was switched off.
    "waiting": INFO,  # Background work had to wait for other programs.
}
MOST = 200
KEPT = 180 * 24 * 3600.0
TOGETHER = 3600.0  # The same fault again within this time is the same line.
MOST_WAITING = 100
MOST_TRACE = 12
_CRASHES = {POWER: "power", KILLED: "killed", UNKNOWN: "ended"}


@dataclass(frozen=True)
class Fault:
    code: str
    at: float
    about: str = ""  # The id of an addon.
    detail: str = ""  # A word that the page knows, such as why work had to wait.
    trace: Sequence[str] = ()
    mark: str = ""  # Something with a mark is only kept once.
    version: str = ""


class FaultBook:
    """All methods may be called by any thread."""

    def __init__(self, database: Database, version: str, clock: Callable[[], float] = time.time) -> None:
        self._database = database
        self._version = version
        self._clock = clock
        self._waiting: deque[Fault] = deque(maxlen=MOST_WAITING)
        self._lock = threading.Lock()
        self._writer: threading.Thread | None = None

    def soon(
        self, code: str, *, about: str = "", detail: str = "", trace: Sequence[str] = (), mark: str = ""
    ) -> None:
        """Keep a fault, but not in this thread: whoever reports one may hold any lock."""
        with self._lock:
            self._waiting.append(Fault(code, self._clock(), about[:40], detail[:40], trace, mark))
            if self._writer is None:
                self._writer = threading.Thread(target=self._write_all, daemon=True, name="faults")
                self._writer.start()

    def _write_all(self) -> None:
        while True:
            with self._lock:
                if not self._waiting:
                    self._writer = None
                    return
                fault = self._waiting.popleft()
            try:
                self.keep(fault)
            except Exception:  # noqa: S110 - a full disk. Saying so here would only lead to the next fault.
                pass

    def settle(self) -> None:
        """Wait until everything is written that was reported until now."""
        with self._lock:  # Whoever makes a writer holds it until the writer runs.
            writer = self._writer
        if writer is not None and writer is not threading.current_thread():
            writer.join(5.0)

    def keep(self, fault: Fault) -> None:
        if fault.code not in CODES:
            raise ValueError(fault.code)
        version = fault.version or self._version
        with self._database.transaction():
            if fault.mark:
                if self._database.read("SELECT 1 FROM faults WHERE mark = ?", fault.mark):
                    return
            elif known := self._database.read(
                "SELECT id FROM faults WHERE mark IS NULL AND code = ? AND about = ? AND detail = ? AND version = ? AND last > ? ORDER BY last DESC LIMIT 1",
                fault.code, fault.about, fault.detail, version, fault.at - TOGETHER,
            ):  # fmt: skip
                self._database.write(
                    "UPDATE faults SET last = ?, times = times + 1 WHERE id = ?", fault.at, known[0]["id"]
                )
                return
            self._database.write(
                "INSERT INTO faults (mark, code, about, detail, version, trace, first, last, times) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1)",
                fault.mark or None, fault.code, fault.about, fault.detail, version, json.dumps(list(fault.trace)[-MOST_TRACE:]), fault.at, fault.at,
            )  # fmt: skip
            # News that are no problem must not push out a crash.
            for group, most in (("code NOT IN ('power', 'waiting')", MOST), ("code IN ('power', 'waiting')", MOST // 4)):  # fmt: skip
                self._database.write(
                    f"DELETE FROM faults WHERE {group} AND (last < ? OR id NOT IN"  # noqa: S608 - fixed texts
                    f" (SELECT id FROM faults WHERE {group} ORDER BY last DESC, id DESC LIMIT ?))",
                    self._clock() - KEPT, most,
                )  # fmt: skip

    def take_crashes(self, crashes: Iterable[Crash]) -> None:
        """Crashes are written down by a part that needs no database. At the next start they come here."""
        for crash in crashes:
            self.keep(
                Fault(
                    _CRASHES.get(crash.kind, "stopped"), crash.at, crash.addon, "safe" if crash.safe else "",
                    crash.trace, f"crash/{crash.id}", crash.version,
                )
            )  # fmt: skip

    def all(self) -> list[dict[str, Any]]:
        """The newest first."""
        self.settle()
        rows = self._database.read(
            "SELECT id, code, about, detail, version, first, last, times FROM faults ORDER BY last DESC, id DESC"
        )
        return [{**dict(row), "severity": CODES.get(row["code"], WARNING)} for row in rows]

    def lines(self, number: int) -> list[str]:
        """One fault as a part of a report."""
        rows = self._database.read("SELECT * FROM faults WHERE id = ?", number)
        if not rows:
            raise Problem("This does not exist.", status=404)
        row = rows[0]
        when = [time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(row[name])) for name in ("first", "last")]
        where = f", in {row['about']}" if row["about"] else ""
        detail = f" ({row['detail']})" if row["detail"] else ""
        return [
            f"- {row['code']}{detail}{where}, {row['times']} times, {when[0]} to {when[1]}, Veil {row['version']}",
            "", "```", *(json.loads(row["trace"]) or ["(no trace)"]), "```",
        ]  # fmt: skip

    def clear(self) -> None:
        self.settle()
        self._database.write("DELETE FROM faults")


class Listener(logging.Handler):
    """Hears what the log of Veil says. An error is always a fault, and anything else if it says so with ``extra``."""

    def __init__(self, book: FaultBook) -> None:
        super().__init__(logging.INFO)
        self._book = book

    def emit(self, record: logging.LogRecord) -> None:
        code = getattr(record, "fault", "")
        if not code and record.levelno < logging.ERROR:
            return
        error = record.exc_info[1] if record.exc_info else None
        trace = of_error(error) if error else []
        self._book.soon(code or "error", about=getattr(record, "about", "") or addon_in(trace), detail=getattr(record, "detail", ""), trace=trace)  # fmt: skip
