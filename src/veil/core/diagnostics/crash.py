# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Notices that Veil ended without wanting to, writes down where, and decides on a careful start.

A small file exists while Veil runs. If it is still there at the next start, or when the tray program sees Veil end,
something went wrong. After a few times in a row Veil starts carefully, see ``safe``. No clock and no second program is
needed for that, so it also works where the system itself starts Veil again.
"""

from __future__ import annotations

import faulthandler
import json
import os
import secrets
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import IO, Any

from veil import __version__
from veil.core.diagnostics.frames import addon_in, of_error, of_fault
from veil.security.files import private_folder, write_private

LOOP = 600.0  # Crashes in this time belong together.
SAFE_AFTER = 3  # So many crashes in a row lead to a careful start.
GIVE_UP_AFTER = 6  # So many mean that starting again does not help.
KEPT = 10
LARGEST = 256 * 1024
# How a run can end: an error in the code, a broken part of the program, by the system, or the computer went off.
ERROR, FAULT, KILLED, UNKNOWN, POWER = "error", "fault", "killed", "unknown", "power"
CLOCKS_DIFFER = 120.0


@dataclass(frozen=True)
class Crash:
    id: str
    at: float
    kind: str
    version: str
    lasted: float = 0.0  # Seconds that Veil ran.
    code: int | None = None
    safe: bool = False
    addon: str = ""
    trace: list[str] = field(default_factory=list)
    seen: bool = False


def _boot() -> str:
    """A name of the time since the computer was switched on, where the system has one."""
    try:
        return Path("/proc/sys/kernel/random/boot_id").read_text("ascii").strip()
    except (OSError, ValueError):
        return ""


class CrashBook:
    """The reports in one folder. The tray program and Veil itself use it one after the other."""

    def __init__(
        self, logs: Path, clock: Callable[[], float] = time.time, ticks: Callable[[], float] = time.monotonic
    ) -> None:
        self._folder = private_folder(logs) / "crashes"
        self._running = logs / "running.json"
        self._fault = logs / "fault.txt"
        self._careful = logs / "start-safe"
        self._clock = clock
        self._ticks = ticks
        self._lock = threading.RLock()

    # --- Reports ---

    def all(self) -> list[Crash]:
        """The newest first."""
        found = []
        for file in self._folder.glob("*.json") if self._folder.is_dir() else ():
            try:
                found.append(Crash(**json.loads(file.read_bytes()[:LARGEST])))
            except (OSError, ValueError, TypeError):
                continue
        return sorted(found, key=lambda crash: crash.at, reverse=True)

    def _write(self, crash: Crash) -> None:
        write_private(private_folder(self._folder) / f"{crash.id}.json", json.dumps(asdict(crash)).encode())

    def _add(self, crash: Crash) -> Crash:
        try:
            self._write(crash)
            for old in self.all()[KEPT:]:
                (self._folder / f"{old.id}.json").unlink(missing_ok=True)
        except OSError:
            pass  # A full disk. Starting again matters more than the report.
        return crash

    def mark_seen(self) -> None:
        with self._lock:
            for crash in self.all():
                if not crash.seen:
                    self._write(Crash(**{**asdict(crash), "seen": True}))

    def clear(self) -> None:
        with self._lock:
            for crash in self.all():
                (self._folder / f"{crash.id}.json").unlink(missing_ok=True)

    def in_a_row(self) -> int:
        """How many crashes there were shortly before now. Whoever starts Veil normally by hand begins again."""
        now = self._clock()
        return sum(
            crash.kind != POWER and not crash.seen and 0 <= now - crash.at < LOOP for crash in self.all()
        )

    def next_start(self, *, safe: bool) -> None:
        """What the owner chose for the next start."""
        with self._lock:
            self.mark_seen()  # Counting begins again.
            if safe:
                write_private(self._careful, b"")
            else:
                self._careful.unlink(missing_ok=True)

    def takes_care(self) -> bool:
        """Whether this start should be a careful one. The wish of the owner counts once."""
        with self._lock:
            wished = self._careful.exists()
            self._careful.unlink(missing_ok=True)
            return wished or self.in_a_row() >= SAFE_AFTER

    # --- A run of Veil ---

    def begin(self, *, safe: bool = False) -> None:
        with self._lock:
            self._fault.unlink(missing_ok=True)
            note = {"at": self._clock(), "ticks": self._ticks(), "boot": _boot(), "version": __version__, "safe": safe, "pid": os.getpid()}  # fmt: skip
            write_private(self._running, json.dumps(note).encode())

    def end(self) -> None:
        """Veil ended as it should."""
        with self._lock:
            self._running.unlink(missing_ok=True)
            self._fault.unlink(missing_ok=True)

    def fail(self, error: BaseException) -> Crash | None:
        """An error that nobody expected ends Veil."""
        return self._conclude(ERROR, of_error(error), 1)

    def conclude(self, code: int | None = None) -> Crash | None:
        """Look whether the last run ended by itself, and write a report if not. ``code`` is what the system said about its end."""
        try:
            with self._fault.open("r", encoding="utf-8", errors="replace") as file:
                trace = of_fault(file.read(LARGEST))
        except OSError:
            trace = []
        if trace:
            return self._conclude(FAULT, trace, code)
        killed = code is not None and code in {-9, 137}
        return self._conclude(KILLED if killed else UNKNOWN, [], code)

    def _conclude(self, kind: str, trace: list[str], code: int | None) -> Crash | None:
        with self._lock:
            try:
                note = json.loads(self._running.read_bytes())
                began, ticks = float(note["at"]), float(note["ticks"])
                version, safe, boot = str(note["version"])[:40], note["safe"] is True, str(note["boot"])
            except FileNotFoundError:
                return None
            except (OSError, ValueError, KeyError, TypeError):
                began, ticks, version, safe, boot = self._clock(), self._ticks(), __version__, False, _boot()
            now = self._clock()
            if kind == UNKNOWN and code is None and self._was_off(boot, now - began, self._ticks() - ticks):
                kind = POWER
            lasted = 0.0 if kind == POWER else max(0.0, now - began)
            crash = self._add(Crash(secrets.token_hex(8), now, kind, version, lasted, code, safe, addon_in(trace), trace))  # fmt: skip
            self.end()
            return crash

    @staticmethod
    def _was_off(boot: str, passed: float, ticked: float) -> bool:
        """Whether the computer was started again in between. Then nothing is wrong with Veil."""
        if boot and (now := _boot()):
            return boot != now
        return ticked < 0 or passed - ticked > CLOCKS_DIFFER


class Watch:
    """Follows this process from its start to its end. Only the program itself uses it, never a test of a part."""

    def __init__(self, book: CrashBook, tell: Callable[[str, str, list[str]], None]) -> None:
        self.book = book
        self._tell = tell
        self._file: IO[str] | None = None

    def begin(self) -> bool:
        """Return whether Veil should start carefully."""
        self.book.conclude()
        careful = self.book.takes_care()
        self.book.begin(safe=careful)
        try:
            self._file = self.book._fault.open("w", encoding="utf-8")
            faulthandler.enable(self._file)
        except OSError:
            self._file = None
        threading.excepthook = self._in_thread
        return careful

    def _in_thread(self, what: Any) -> None:
        """An error in a thread does not end Veil, but it should not disappear either."""
        if what.exc_value is not None and what.exc_type is not SystemExit:
            self._tell("error", "An error ended a thread", of_error(what.exc_value))
            sys.__excepthook__(what.exc_type, what.exc_value, what.exc_traceback)

    def _let_go(self) -> None:
        threading.excepthook = threading.__excepthook__
        if self._file is not None:
            faulthandler.disable()
            self._file.close()
            self._file = None

    def end(self) -> None:
        self._let_go()
        self.book.end()

    def fail(self, error: BaseException) -> None:
        self._let_go()
        self.book.fail(error)
