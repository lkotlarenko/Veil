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
    # When each character comes back. What somebody knew before gets a place that fits. Days before this have no count of right answers.
    (
        "CREATE TABLE kana_reviews (id TEXT PRIMARY KEY, step INTEGER NOT NULL, due REAL NOT NULL) WITHOUT ROWID",
        "INSERT INTO kana_reviews SELECT id, CASE WHEN AVG(score) >= 0.8 THEN 3 WHEN AVG(score) >= 0.5 THEN 2 ELSE 0 END,"
        " MAX(last) + CASE WHEN AVG(score) >= 0.8 THEN 604800 WHEN AVG(score) >= 0.5 THEN 259200 ELSE 0 END FROM kana_progress GROUP BY id",
        "ALTER TABLE kana_days ADD COLUMN correct INTEGER",
        "CREATE TABLE kana_speed (day INTEGER PRIMARY KEY, best REAL NOT NULL)",
    ),
    # The learning path. A lesson that somebody skipped was done zero times. ``kana_things`` are words, kanji and sentences.
    (
        "CREATE TABLE kana_lessons (id TEXT PRIMARY KEY, times INTEGER NOT NULL, good INTEGER NOT NULL, last REAL NOT NULL) WITHOUT ROWID",
        "CREATE TABLE kana_things (id TEXT PRIMARY KEY, step INTEGER NOT NULL, due REAL NOT NULL) WITHOUT ROWID",
        "CREATE INDEX kana_things_due ON kana_things (due)",
        "CREATE TABLE kana_points (day INTEGER PRIMARY KEY, points INTEGER NOT NULL)",
    ),
)
SKILLS = ("read", "recall", "draw", "listen", "match")
MAX_ANSWERS = 50  # In one request.
WEIGHT = 0.35  # How much the newest answer counts.
KNOWN = 0.5  # From here on, somebody can read it. The page has the same number.
STRONG = 0.8  # From here on, a character is not weak any more.
MAX_WEAKEST = 20
MAX_STREAK = 10_000
MAX_SPEED = 2000  # Characters in a minute. Nobody types faster.
HOUR = 3600.0
# How long a character stays away after each right answer in a row. The first is for a wrong one. Those that count in days come
# back a little early, so that somebody who practises at the same time each day finds them.
WAITS = (600.0, *(days * 24 * HOUR - 6 * HOUR for days in (1, 3, 7, 16, 35, 90)))
ROWS = frozenset(f"{kana.script}-{kana.row}" for kana in KANA.values())
# "latin" and "meaning" belong to the sentences, and "keep" gives what is weak to an addon with cards after each round.
# "goal" is how many points somebody wants to reach each day.
# "outline" shows the character while somebody draws it, and "typing" asks for letters instead of a choice.
PREFS: dict[str, Any] = {
    "path": "guided", "script": "h", "rows": ["h-a"], "length": 20, "outline": True, "typing": False,
    "latin": True, "meaning": True, "keep": False, "goal": 30, "furigana": True,
}  # fmt: skip
CHOICES: dict[str, tuple[object, ...]] = {
    "path": ("guided", "free"), "script": ("h", "k", "hk"), "length": (10, 20, 40), "outline": (True, False),
    "typing": (True, False), "latin": (True, False), "meaning": (True, False), "keep": (True, False),
    "goal": (15, 30, 60), "furigana": (True, False),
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
        self.database = database
        self.now = clock

    def answer(self, values: object) -> None:
        """Remember answers in their order."""
        if not isinstance(values, list) or not 1 <= len(values) <= MAX_ANSWERS:
            raise Problem("Veil could not read this answer.")
        answers = [_read_answer(value) for value in values]
        with self.database.transaction():
            self.count(len(answers), sum(right for _kana, _skill, right, _other in answers))
            for kana, skill, right, other in answers:
                self.database.write(
                    "INSERT INTO kana_progress VALUES (?, ?, 1, ?, ?, ?) ON CONFLICT (id, skill) DO UPDATE SET"
                    " seen = seen + 1, correct = correct + excluded.correct,"
                    " score = score + (excluded.correct - score) * ?, last = excluded.last",
                    kana, skill, int(right), WEIGHT * right, self.now(), WEIGHT,
                )  # fmt: skip
                self._plan(kana, right)
                if other:
                    self.database.write(
                        "INSERT INTO kana_mixups VALUES (?, ?, 1) ON CONFLICT (id, other) DO UPDATE SET times = times + 1",
                        kana, other,
                    )  # fmt: skip
                elif right:  # What is known now is not confusing for ever.
                    self.database.write("UPDATE kana_mixups SET times = times - 1 WHERE id = ?", kana)
                    self.database.write("DELETE FROM kana_mixups WHERE id = ? AND times < 1", kana)

    def count(self, answers: int, right: int) -> None:
        self.database.write(
            "INSERT INTO kana_days (day, answers, correct) VALUES (?, ?, ?) ON CONFLICT (day) DO UPDATE SET"
            " answers = answers + excluded.answers, correct = COALESCE(correct, 0) + excluded.correct",
            self.today(), answers, right,
        )  # fmt: skip

    def daily(self, measure: str, first: date, last: date) -> dict[date, float]:
        """Days from before Veil counted right answers have no share of them."""
        source = {
            "answers": "SELECT day, answers AS n FROM kana_days", "speed": "SELECT day, best AS n FROM kana_speed",
            "right": "SELECT day, 100.0 * correct / answers AS n FROM kana_days",
        }[measure]  # fmt: skip
        rows = self.database.read(f"{source} WHERE day BETWEEN ? AND ?", first.toordinal(), last.toordinal())
        return {date.fromordinal(row["day"]): row["n"] for row in rows if row["n"] is not None}

    def right(self, first: date, last: date) -> float | None:
        """Right answers of all these days together, in percent."""
        row = self.database.read("SELECT SUM(correct) AS n, SUM(answers) AS all_ FROM kana_days WHERE correct IS NOT NULL AND day BETWEEN ? AND ?", first.toordinal(), last.toordinal())[0]  # fmt: skip
        return 100 * row["n"] / row["all_"] if row["all_"] else None

    def _plan(self, kana: str, right: bool) -> None:
        """Choose when a character comes back. Being right again before that proves nothing, and being wrong always counts."""
        now = self.now()
        row = next(iter(self.database.read("SELECT step, due FROM kana_reviews WHERE id = ?", kana)), None)
        if right and row and row["due"] > now:
            return
        step = min((row["step"] if row else 0) + 1, len(WAITS) - 1) if right else 0
        self.database.write(
            "INSERT OR REPLACE INTO kana_reviews VALUES (?, ?, ?)", kana, step, now + WAITS[step]
        )

    def due(self) -> list[str]:
        """The characters that should come back now. Those that wait longest come first."""
        rows = self.database.read("SELECT id FROM kana_reviews WHERE due <= ? ORDER BY due, id", self.now())
        return [row["id"] for row in rows if row["id"] in KANA]

    def reviews(self) -> dict[str, Any]:
        """What waits now, and when the next one comes if nothing does."""
        due = self.due()
        later = self.database.read("SELECT MIN(due) AS due FROM kana_reviews WHERE due > ?", self.now())
        return {"due": due, "next": None if due or not later else later[0]["due"]}

    def practised(self, answers: object, right: object, speed: object) -> None:
        """Count questions that are not about single characters. ``speed`` is how many somebody typed in a minute."""
        if (
            not isinstance(answers, int) or not isinstance(right, int) or not 0 <= right <= answers <= MAX_ANSWERS or not answers
            or not isinstance(speed, int | float) or not 0 <= speed <= MAX_SPEED
        ):  # fmt: skip
            raise Problem("Veil could not read this answer.")
        with self.database.transaction():
            self.count(answers, right)
            if speed:
                self.database.write(
                    "INSERT INTO kana_speed VALUES (?, ?) ON CONFLICT (day) DO UPDATE SET best = MAX(best, excluded.best)",
                    self.today(), float(speed),
                )  # fmt: skip

    def speed(self) -> dict[str, float]:
        """The fastest of all days, and the fastest of today."""
        found = self.database.read("SELECT MAX(best) AS best, MAX(CASE WHEN day = ? THEN best END) AS today FROM kana_speed", self.today())  # fmt: skip
        return {"best": round(found[0]["best"] or 0, 1), "today": round(found[0]["today"] or 0, 1)}

    def today(self) -> int:
        return date.fromtimestamp(self.now()).toordinal()

    def streak(self) -> tuple[int, bool]:
        """On how many days in a row somebody practised, and whether today is one of them. Today is not over yet, so it breaks nothing."""
        today, days = self.today(), 0
        done = bool(self.database.read("SELECT 1 FROM kana_days WHERE day = ?", today))
        expected = today if done else today - 1
        for row in self.database.read("SELECT day FROM kana_days WHERE day <= ? ORDER BY day DESC LIMIT ?", expected, MAX_STREAK):  # fmt: skip
            if row["day"] != expected:
                break
            days, expected = days + 1, expected - 1
        return days, done

    def reset(self) -> None:
        with self.database.transaction():
            self.database.write("DELETE FROM kana_progress")
            self.database.write("DELETE FROM kana_mixups")
            self.database.write("DELETE FROM kana_days")
            self.database.write("DELETE FROM kana_reviews")
            self.database.write("DELETE FROM kana_speed")
            self.database.write("DELETE FROM kana_lessons")
            self.database.write("DELETE FROM kana_things")
            self.database.write("DELETE FROM kana_points")

    def all(self) -> dict[str, dict[str, Any]]:
        """Return what is known about each character that somebody has practised."""
        found: dict[str, dict[str, Any]] = {}
        for row in self.database.read("SELECT * FROM kana_progress ORDER BY id, skill"):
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

    def readable(self) -> set[str]:
        """The characters that somebody can read."""
        return {kana for kana, entry in self.all().items() if entry["skills"].get("read", 0) >= KNOWN}

    def weakest(self) -> list[str]:
        """Return the characters that need practice most. Those that were never practised are not weak yet."""
        known = self.all()
        weak = [kana for kana, entry in known.items() if entry["score"] < STRONG]
        return sorted(weak, key=lambda kana: (known[kana]["score"], -known[kana]["seen"], kana))[:MAX_WEAKEST]

    def mixups(self) -> list[dict[str, Any]]:
        rows = self.database.read("SELECT * FROM kana_mixups ORDER BY times DESC, id, other LIMIT 30")
        return [dict(row) for row in rows if row["id"] in KANA and row["other"] in KANA]

    # --- How somebody learns ---

    def prefs(self) -> dict[str, Any]:
        rows = self.database.read("SELECT name, value FROM kana_prefs")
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
        with self.database.transaction():
            for name, value in values.items():
                kept = sorted(set(value)) if name == "rows" else value
                self.database.write("INSERT OR REPLACE INTO kana_prefs VALUES (?, ?)", name, json.dumps(kept))
