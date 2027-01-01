# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""How far somebody came on the learning path, what comes back for a review, and the points of each day."""

from __future__ import annotations

from datetime import date
from typing import Any

from veil.addons.kana.path import CHECK, lessons, things, units
from veil.addons.kana.progress import MAX_ANSWERS, WAITS, Progress
from veil.core.errors import Problem

REVIEW = "review"
PASS = 0.8  # So much of a checkpoint has to be right.
GOOD = 0.9  # A lesson that went so well twice is mastered.
MASTERED = 2
LEAST = 10  # A checkpoint with fewer questions says nothing.
DONE_POINTS, CLEAN_POINTS = 5, 5
MAX_DUE = 500


class Walk:
    def __init__(self, progress: Progress) -> None:
        self._progress = progress
        self._database = progress.database

    # --- What somebody did ---

    def finish(self, lesson_id: object, answers: object, kana: object) -> dict[str, Any]:
        """Count a lesson, a checkpoint or a review. Each answer is the first one to its question."""
        known = lessons().get(lesson_id) if isinstance(lesson_id, str) else None
        if (
            (known is None and lesson_id != REVIEW)
            or not isinstance(answers, list)
            or not isinstance(kana, list)
        ):
            raise Problem("Veil could not read this answer.")
        if not 1 <= len(answers) + len(kana) <= MAX_ANSWERS * 2 or max(len(answers), len(kana)) > MAX_ANSWERS:
            raise Problem("Veil could not read this answer.")
        read = [_read(answer) for answer in answers]
        with self._database.transaction():
            if kana:
                self._progress.answer(kana)
            right = sum(good for _thing, good in read) + sum(answer["right"] for answer in kana)
            if read:
                self._progress.count(len(read), sum(good for _thing, good in read))
            for thing, good in read:
                self._plan(thing, good)
            share = right / (len(read) + len(kana))
            passed = (
                known is None or known.kind != CHECK or (share >= PASS and len(read) + len(kana) >= LEAST)
            )
            points = right + DONE_POINTS * passed + CLEAN_POINTS * (share == 1)
            self._database.write(
                "INSERT INTO kana_points VALUES (?, ?) ON CONFLICT (day) DO UPDATE SET points = points + excluded.points",
                self._progress.today(), points,
            )  # fmt: skip
            if known and passed:
                self._database.write(
                    "INSERT INTO kana_lessons VALUES (?, 1, ?, ?) ON CONFLICT (id) DO UPDATE SET"
                    " times = times + 1, good = good + excluded.good, last = excluded.last",
                    known.id, int(share >= GOOD), self._progress.now(),
                )  # fmt: skip
                if known.kind == CHECK:
                    self._skip_to(known.id)
        return {"points": points, "passed": passed, "share": round(share, 4)}

    def open_unit(self, unit_id: object) -> None:
        """Somebody knows everything before this unit and does not want a test."""
        for unit in units():
            if unit.id == unit_id:
                with self._database.transaction():
                    self._skip_to(unit.lessons[0].id)
                return
        raise Problem("Veil could not read this choice.")

    def _skip_to(self, lesson_id: str) -> None:
        """What lies before this lesson is open. Nobody gets points for it, and it can still be done."""
        for one in lessons():
            if one == lesson_id:
                return
            self._database.write("INSERT OR IGNORE INTO kana_lessons VALUES (?, 0, 0, ?)", one, self._progress.now())  # fmt: skip

    def _plan(self, thing: str, right: bool) -> None:
        """The same rules as for single characters: see ``Progress``."""
        now = self._progress.now()
        row = next(iter(self._database.read("SELECT step, due FROM kana_things WHERE id = ?", thing)), None)
        if right and row and row["due"] > now:
            return
        step = min((row["step"] if row else 0) + 1, len(WAITS) - 1) if right else 0
        self._database.write("INSERT OR REPLACE INTO kana_things VALUES (?, ?, ?)", thing, step, now + WAITS[step])  # fmt: skip

    # --- What is known ---

    def due(self) -> list[str]:
        rows = self._database.read("SELECT id FROM kana_things WHERE due <= ? ORDER BY due, id LIMIT ?", self._progress.now(), MAX_DUE)  # fmt: skip
        return [row["id"] for row in rows if row["id"] in things()]

    def points(self, first: date, last: date) -> dict[date, float]:
        rows = self._database.read("SELECT day, points FROM kana_points WHERE day BETWEEN ? AND ?", first.toordinal(), last.toordinal())  # fmt: skip
        return {date.fromordinal(row["day"]): row["points"] for row in rows}

    def state(self) -> dict[str, Any]:
        """For each lesson whether it is mastered, done, skipped, open or locked. Who knows its characters already has done it."""
        done = {row["id"]: row for row in self._database.read("SELECT * FROM kana_lessons")}
        known = self._progress.readable()
        found: dict[str, str] = {}
        locked = False
        for lesson in lessons().values():
            row = done.get(lesson.id)
            if row and row["good"] >= MASTERED:
                found[lesson.id] = "mastered"
            elif (row and row["times"]) or (lesson.kind == "kana" and known.issuperset(lesson.items)):
                found[lesson.id] = "done"
            elif row:
                found[lesson.id] = "skipped"
            else:
                found[lesson.id] = "locked" if locked else "open"
                locked = True
        rows = self._database.read("SELECT SUM(points) AS all_, SUM(CASE WHEN day = ? THEN points END) AS today FROM kana_points", self._progress.today())  # fmt: skip
        streak, today = self._progress.streak()
        return {
            "lessons": found, "due": self.due(), "points": rows[0]["all_"] or 0, "today": rows[0]["today"] or 0,
            "streak": streak, "practised": today,
        }  # fmt: skip


def _read(value: object) -> tuple[str, bool]:
    if isinstance(value, dict):
        thing, right = value.get("id"), value.get("right")
        if isinstance(thing, str) and thing in things() and isinstance(right, bool):
            return thing, right
    raise Problem("Veil could not read this answer.")
