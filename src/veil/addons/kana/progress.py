# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""How well each character is known, which ones are mixed up, and how somebody wants to learn."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from datetime import date
from typing import Any

from veil.addons.kana.content import KANA
from veil.core.database import Database, Migration
from veil.core.errors import Problem

MIGRATIONS: tuple[Migration, ...] = (
    (
        "CREATE TABLE kana_progress (id TEXT NOT NULL, skill TEXT NOT NULL, seen INTEGER NOT NULL,"
        " correct INTEGER NOT NULL, score REAL NOT NULL, last REAL NOT NULL, PRIMARY KEY (id, skill)) WITHOUT ROWID",
        "CREATE TABLE kana_mixups (id TEXT NOT NULL, other TEXT NOT NULL, times INTEGER NOT NULL,"
        " PRIMARY KEY (id, other)) WITHOUT ROWID",
        "CREATE TABLE kana_prefs (name TEXT PRIMARY KEY, value TEXT NOT NULL) WITHOUT ROWID",
    ),
    # On which days somebody practised, and how much. ``day`` counts days, so two that follow each other differ by one.
    ("CREATE TABLE kana_days (day INTEGER PRIMARY KEY, answers INTEGER NOT NULL)",),
)
SKILLS = ("read", "recall", "draw", "listen", "match")
MAX_ANSWERS = 50  # In one request.
WEIGHT = 0.35  # How much the newest answer counts.
KNOWN = 0.5  # Two right answers in a row.
STRONG = 0.8  # From here on, a character is not weak any more.
MAX_WEAKEST = 20
MAX_STREAK = 10_000
ROWS = frozenset(f"{kana.script}-{kana.row}" for kana in KANA.values())
# "outline" shows the character while somebody draws it, and "typing" asks for letters instead of a choice.
PREFS: dict[str, Any] = {
    "path": "guided", "script": "h", "rows": ["h-a"], "length": 20, "outline": True, "typing": False,
}  # fmt: skip
CHOICES: dict[str, tuple[object, ...]] = {
    "path": ("guided", "free"), "script": ("h", "k", "hk"), "length": (10, 20, 40), "outline": (True, False),
    "typing": (True, False),
}  # fmt: skip


def _read_answer(value: object) -> tuple[str, str, bool, str]:
    if isinstance(value, dict):
        kana, skill, right, other = (value.get(name) for name in ("id", "skill", "right", "other"))
        if (
            isinstance(kana, str) and kana in KANA and skill in SKILLS and isinstance(right, bool)
            and (other is None or (isinstance(other, str) and other in KANA))
        ):  # fmt: skip
            return kana, str(skill), right, "" if right or other in {None, kana} else str(other)
    raise Problem("Veil could not read this answer.")


class Progress:
    def __init__(self, database: Database, clock: Callable[[], float] = time.time) -> None:
        self._database = database
        self._clock = clock

    def answer(self, values: object) -> None:
        """Remember answers in their order."""
        if not isinstance(values, list) or not 1 <= len(values) <= MAX_ANSWERS:
            raise Problem("Veil could not read this answer.")
        answers = [_read_answer(value) for value in values]
        with self._database.transaction():
            self._database.write(
                "INSERT INTO kana_days VALUES (?, ?) ON CONFLICT (day) DO UPDATE SET answers = answers + excluded.answers",
                self._today(), len(answers),
            )  # fmt: skip
            for kana, skill, right, other in answers:
                self._database.write(
                    "INSERT INTO kana_progress VALUES (?, ?, 1, ?, ?, ?) ON CONFLICT (id, skill) DO UPDATE SET"
                    " seen = seen + 1, correct = correct + excluded.correct,"
                    " score = score + (excluded.correct - score) * ?, last = excluded.last",
                    kana, skill, int(right), WEIGHT * right, self._clock(), WEIGHT,
                )  # fmt: skip
                if other:
                    self._database.write(
                        "INSERT INTO kana_mixups VALUES (?, ?, 1) ON CONFLICT (id, other) DO UPDATE SET times = times + 1",
                        kana, other,
                    )  # fmt: skip
                elif right:  # What is known now is not confusing for ever.
                    self._database.write("UPDATE kana_mixups SET times = times - 1 WHERE id = ?", kana)
                    self._database.write("DELETE FROM kana_mixups WHERE id = ? AND times < 1", kana)

    def _today(self) -> int:
        return date.fromtimestamp(self._clock()).toordinal()

    def streak(self) -> tuple[int, bool]:
        """On how many days in a row somebody practised, and whether today is one of them. Today is not over yet, so it breaks nothing."""
        today, days = self._today(), 0
        done = bool(self._database.read("SELECT 1 FROM kana_days WHERE day = ?", today))
        expected = today if done else today - 1
        for row in self._database.read("SELECT day FROM kana_days WHERE day <= ? ORDER BY day DESC LIMIT ?", expected, MAX_STREAK):  # fmt: skip
            if row["day"] != expected:
                break
            days, expected = days + 1, expected - 1
        return days, done

    def reset(self) -> None:
        with self._database.transaction():
            self._database.write("DELETE FROM kana_progress")
            self._database.write("DELETE FROM kana_mixups")
            self._database.write("DELETE FROM kana_days")

    def all(self) -> dict[str, dict[str, Any]]:
        """Return what is known about each character that somebody has practised."""
        found: dict[str, dict[str, Any]] = {}
        for row in self._database.read("SELECT * FROM kana_progress ORDER BY id, skill"):
            if row["id"] not in KANA:
                continue
            entry = found.setdefault(row["id"], {"seen": 0, "correct": 0, "last": 0.0, "skills": {}})
            entry["seen"] += row["seen"]
            entry["correct"] += row["correct"]
            entry["last"] = max(entry["last"], row["last"])
            entry["skills"][row["skill"]] = round(row["score"], 4)
        for entry in found.values():
            entry["score"] = round(sum(entry["skills"].values()) / len(entry["skills"]), 4)
        return found

    def weakest(self) -> list[str]:
        """Return the characters that need practice most. Those that were never practised are not weak yet."""
        known = self.all()
        weak = [kana for kana, entry in known.items() if entry["score"] < STRONG]
        return sorted(weak, key=lambda kana: (known[kana]["score"], -known[kana]["seen"], kana))[:MAX_WEAKEST]

    def mixups(self) -> list[dict[str, Any]]:
        rows = self._database.read("SELECT * FROM kana_mixups ORDER BY times DESC, id, other LIMIT 30")
        return [dict(row) for row in rows if row["id"] in KANA and row["other"] in KANA]

    # --- How somebody learns ---

    def prefs(self) -> dict[str, Any]:
        rows = self._database.read("SELECT name, value FROM kana_prefs")
        return PREFS | {row["name"]: json.loads(row["value"]) for row in rows if row["name"] in PREFS}

    def set_prefs(self, values: object) -> None:
        if not isinstance(values, dict) or not values or set(values) - set(PREFS):
            raise Problem("Veil could not read this choice.")
        rows = values.get("rows", [])
        if (
            any(
                (type(values[name]), values[name]) not in [(type(choice), choice) for choice in choices]
                for name, choices in CHOICES.items()
                if name in values
            )
            or not isinstance(rows, list)
            or not all(isinstance(row, str) and row in ROWS for row in rows)
        ):
            raise Problem("Veil could not read this choice.")
        with self._database.transaction():
            for name, value in values.items():
                kept = sorted(set(value)) if name == "rows" else value
                self._database.write(
                    "INSERT OR REPLACE INTO kana_prefs VALUES (?, ?)", name, json.dumps(kept)
                )
