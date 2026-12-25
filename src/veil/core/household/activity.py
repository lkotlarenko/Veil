# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What happened at the door: who logged in, from where, and who tried and failed.

It never keeps what somebody typed. Repeated failures become one line with a number, so guessing cannot fill the disk.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from veil.core.database import Database, Migration

MIGRATIONS: tuple[Migration, ...] = (
    ("CREATE TABLE activity (id INTEGER PRIMARY KEY, profile TEXT NOT NULL REFERENCES profiles (id) ON DELETE CASCADE,"
     " what TEXT NOT NULL, address TEXT NOT NULL, device TEXT NOT NULL, first REAL NOT NULL, last REAL NOT NULL, times INTEGER NOT NULL)",
     "CREATE INDEX activity_of ON activity (profile, last)"),
)  # fmt: skip
FAILURES = frozenset({"wrong_password", "wrong_code"})
KINDS = FAILURES | {"login", "code", "setup", "password", "reset", "joined", "logout_all"}
MOST = 200  # Lines for each person.
KEPT = 90 * 24 * 3600.0
TOGETHER = 3600.0  # Failures from one address in this time are one line.


class Activity:
    """All methods may be called by any thread."""

    def __init__(self, database: Database, clock: Callable[[], float] = time.time) -> None:
        self._database = database
        self._clock = clock

    def note(self, profile: str, what: str, address: str, device: str = "") -> None:
        if what not in KINDS:
            raise ValueError(what)
        now, address, device = self._clock(), address[:64], device[:200]
        with self._database.transaction():
            if what in FAILURES:
                known = self._database.read(
                    "SELECT id FROM activity WHERE profile = ? AND what = ? AND address = ? AND last > ? ORDER BY last DESC LIMIT 1",
                    profile, what, address, now - TOGETHER,
                )  # fmt: skip
                if known:
                    self._database.write("UPDATE activity SET last = ?, times = times + 1, device = ? WHERE id = ?", now, device, known[0]["id"])  # fmt: skip
                    return
            self._database.write(
                "INSERT INTO activity (profile, what, address, device, first, last, times) VALUES (?, ?, ?, ?, ?, ?, 1)",
                profile, what, address, device, now, now,
            )  # fmt: skip
            # The successes of a person must not disappear because somebody else guesses from many addresses.
            for group in ("what IN ('wrong_password', 'wrong_code')", "what NOT IN ('wrong_password', 'wrong_code')"):  # fmt: skip
                self._database.write(
                    f"DELETE FROM activity WHERE profile = ? AND {group} AND (last < ? OR id NOT IN"  # noqa: S608 - fixed texts
                    f" (SELECT id FROM activity WHERE profile = ? AND {group} ORDER BY last DESC, id DESC LIMIT ?))",
                    profile, now - KEPT, profile, MOST // 2,
                )  # fmt: skip

    def of(self, profile: str) -> list[dict[str, Any]]:
        """The newest first."""
        rows = self._database.read(
            "SELECT what, address, device, first, last, times FROM activity WHERE profile = ? AND last > ? ORDER BY last DESC, id DESC",
            profile, self._clock() - KEPT,
        )  # fmt: skip
        return [{**dict(row), "failed": row["what"] in FAILURES} for row in rows]

    def failures(self) -> list[dict[str, Any]]:
        """All wrong attempts, for whoever looks after this Veil."""
        rows = self._database.read(
            "SELECT profile, what, address, device, first, last, times FROM activity"
            " WHERE what IN ('wrong_password', 'wrong_code') AND last > ? ORDER BY last DESC, id DESC LIMIT ?",
            self._clock() - KEPT, MOST,
        )  # fmt: skip
        return [{**dict(row), "failed": True} for row in rows]

    def failures_before(self, profile: str) -> int:
        """How often somebody typed something wrong since the last time that it was right."""
        rows = self._database.read("SELECT MAX(last) AS at FROM activity WHERE profile = ? AND what NOT IN ('wrong_password', 'wrong_code')", profile)  # fmt: skip
        return self.failures_since(profile, rows[0]["at"] or 0.0)

    def failures_since(self, profile: str, moment: float) -> int:
        """How often somebody typed something wrong after this moment."""
        rows = self._database.read(
            "SELECT COALESCE(SUM(times), 0) AS n FROM activity WHERE profile = ? AND last > ? AND what IN ('wrong_password', 'wrong_code')",
            profile, moment,
        )  # fmt: skip
        return int(rows[0]["n"])

    def forget(self, profile: str) -> None:
        self._database.write("DELETE FROM activity WHERE profile = ?", profile)
