# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Staying away from something, or doing something every day.

Starting again is no failure here: the time before stays visible, and all days without something count together.
"""

from __future__ import annotations

import sqlite3
from collections import Counter
from collections.abc import Callable, Mapping
from datetime import date, datetime, timedelta
from typing import Any

from veil.addons.health.checked import (  # fmt: skip
    COLOURS,
    GONE,
    ICONS,
    UNREADABLE,
    day_of,
    key,
    line,
    moment_of,
    one_of,
    wall,
    words,
)
from veil.addons.health.schema import MAX_HABITS, MAX_NAME, MAX_NOTE, MAX_RUNS, MAX_TEXT, MAX_URGES
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.i18n import N, many, t

QUIT, BUILD = "quit", "build"
DAY = timedelta(days=1)
MILESTONES = (1, 3, 7, 14, 30, 60, 90, 180)  # Days. After that, each year.
SHOWN_URGES = 200
SHOWN_DAYS = 126  # Days of a habit that the page shows: 18 weeks.


def next_milestone(days: int) -> int:
    """The first milestone after so many days."""
    return next((step for step in MILESTONES if step > days), 0) or (days // 365 + 1) * 365


def last_milestone(days: int) -> int:
    """The largest one that was reached, or 0."""
    return days // 365 * 365 if days >= 365 else max((step for step in MILESTONES if step <= days), default=0)


def milestone_text(days: int) -> str:
    if days >= 365:
        return many(days // 365, "One year", "{n} years")
    return many(days, "One day", "{n} days")


def streaks(days: list[date], today: date) -> tuple[int, int]:
    """Days in a row until now, and the most ever. Today is still open, so it only counts if it is done."""
    longest = run = 0
    for index, day in enumerate(days):
        run = run + 1 if index and day - days[index - 1] == DAY else 1
        longest = max(longest, run)
    return (run if days and days[-1] >= today - DAY else 0), longest


class Habits:
    """All methods may be called by any thread. ``now`` is the clock on the wall."""

    def __init__(self, database: Database, now: Callable[[], datetime]) -> None:
        self._database = database
        self._now = now

    # --- Reading ---

    def _row(self, habit: object) -> sqlite3.Row:
        rows = self._database.read("SELECT * FROM health_habits WHERE id = ?", key(habit))
        if not rows:
            raise Problem(GONE, status=404)
        return rows[0]

    def mark(self, habit: object) -> str:
        """What stays the same as long as it is the same habit."""
        return str(self._row(habit)["mark"])

    def all(self) -> list[dict[str, Any]]:
        rows = self._database.read("SELECT * FROM health_habits ORDER BY archived, id")
        return [self._public(row) for row in rows]

    def _public(self, row: sqlite3.Row) -> dict[str, Any]:
        now = self._now()
        habit = {
            name: row[name] for name in ("id", "name", "kind", "began", "reason", "helps", "icon", "colour")
        }
        habit["archived"] = bool(row["archived"])
        if row["kind"] == BUILD:
            ticks = [date.fromisoformat(one["day"]) for one in self._database.read("SELECT day FROM health_ticks WHERE habit = ? ORDER BY day", row["id"])]  # fmt: skip
            days, longest = streaks(ticks, now.date())
            return {**habit, "days": days, "longest": longest, "total": len(ticks), "today": bool(ticks) and ticks[-1] == now.date(),
                    "next": next_milestone(days), "runs": 0}  # fmt: skip
        began = datetime.fromisoformat(row["began"])
        days = max(0, (now - began).days)
        lengths = [
            (datetime.fromisoformat(run["ended"]) - datetime.fromisoformat(run["began"])).days
            for run in self._database.read("SELECT began, ended FROM health_runs WHERE habit = ?", row["id"])
        ]
        return {
            **habit, "days": days, "hours": max(0, int((now - began).total_seconds() // 3600)) % 24, "longest": max([days, *lengths]),
            "total": days + sum(lengths), "next": next_milestone(days), "runs": len(lengths), "today": False,
        }  # fmt: skip

    def one(self, habit: object) -> dict[str, Any]:
        """Everything about one habit: the times before, cravings, and what set them off most."""
        row = self._row(habit)
        runs = self._database.read("SELECT id, began, ended, note FROM health_runs WHERE habit = ? ORDER BY ended DESC, id DESC", row["id"])  # fmt: skip
        urges = self._database.read("SELECT id, at, strength, trigger, note FROM health_urges WHERE habit = ? ORDER BY at DESC, id DESC", row["id"])  # fmt: skip
        triggers = Counter(urge["trigger"] for urge in urges if urge["trigger"])
        since = (self._now().date() - timedelta(days=SHOWN_DAYS)).isoformat()
        ticks = self._database.read("SELECT day FROM health_ticks WHERE habit = ? AND day > ? ORDER BY day", row["id"], since)  # fmt: skip
        return {
            "habit": self._public(row), "ticks": [one["day"] for one in ticks],
            "runs": [{**dict(run), "days": (datetime.fromisoformat(run["ended"]) - datetime.fromisoformat(run["began"])).days} for run in runs],
            "urges": [dict(urge) for urge in urges[:SHOWN_URGES]], "urge_count": len(urges),
            "triggers": [{"name": name, "count": count} for name, count in triggers.most_common(8)],
        }  # fmt: skip

    def next_moment(self, after: datetime) -> tuple[datetime, int, sqlite3.Row] | None:
        """The next milestone of all habits that somebody stays away from."""
        found = []
        for row in self._database.read("SELECT * FROM health_habits WHERE kind = ? AND archived = 0", QUIT):
            began = datetime.fromisoformat(row["began"])
            days = next_milestone(max(0, (after - began).days))
            found.append((began + timedelta(days=days), days, row))
        return min(found, key=lambda one: one[0], default=None)

    def reached(self) -> list[tuple[sqlite3.Row, int]]:
        """Milestones that nobody was told about yet."""
        now, found = self._now(), []
        for row in self._database.read("SELECT * FROM health_habits WHERE kind = ? AND archived = 0", QUIT):
            days = last_milestone(max(0, (now - datetime.fromisoformat(row["began"])).days))
            if days > row["told"]:
                found.append((row, days))
        return found

    def told(self, habit: int, days: int) -> None:
        self._database.write("UPDATE health_habits SET told = ? WHERE id = ?", days, habit)

    def milestones(self, first: date, last: date) -> list[tuple[sqlite3.Row, date, int]]:
        """All milestones of the present time between two days."""
        found = []
        for row in self._database.read("SELECT * FROM health_habits WHERE kind = ? AND archived = 0", QUIT):
            began, days = datetime.fromisoformat(row["began"]).date(), 0
            days = max(0, (first - began).days - 1)
            while (day := began + timedelta(days=(days := next_milestone(days)))) <= last:
                if day >= first:
                    found.append((row, day, days))
        return found

    # --- Writing ---

    def save(self, data: Mapping[str, Any]) -> int:
        name, now = line(data.get("name"), MAX_NAME, N("Give it a name.")), self._now()
        fields = (
            name, words(data.get("reason"), MAX_TEXT), words(data.get("helps"), MAX_TEXT), one_of(data.get("icon"), ICONS),
            one_of(data.get("colour"), COLOURS), data.get("archived") is True,
        )  # fmt: skip
        began = wall(moment_of(data["began"], now)) if data.get("began") else ""
        with self._database.transaction():
            if data.get("id"):
                row = self._row(data["id"])
                # Milestones that this new beginning has behind it are no news.
                days = last_milestone((now - datetime.fromisoformat(began)).days) if began else 0
                if began and self._database.read("SELECT 1 FROM health_runs WHERE habit = ? AND ended > ? LIMIT 1", row["id"], began):  # fmt: skip
                    raise Problem("There is an earlier time that ended after this. Choose a later moment.")
                self._database.write("UPDATE health_habits SET name = ?, reason = ?, helps = ?, icon = ?, colour = ?, archived = ? WHERE id = ?", *fields, row["id"])  # fmt: skip
                if began and began != row["began"]:
                    self._database.write("UPDATE health_habits SET began = ?, told = ? WHERE id = ?", began, days, row["id"])  # fmt: skip
                return int(row["id"])
            if self._database.read("SELECT COUNT(*) AS n FROM health_habits")[0]["n"] >= MAX_HABITS:
                raise Problem(t("There can be up to {most} habits.", most=MAX_HABITS))
            began = began or wall(now)
            told = last_milestone((now - datetime.fromisoformat(began)).days)
            rows = self._database.read(
                "INSERT INTO health_habits (name, reason, helps, icon, colour, archived, kind, began, told, mark) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, lower(hex(randomblob(8)))) RETURNING id",
                *fields, one_of(data.get("kind"), (QUIT, BUILD)), began, told,
            )  # fmt: skip
            return int(rows[0]["id"])

    def remove(self, habit: object) -> None:
        if not self._database.read("DELETE FROM health_habits WHERE id = ? RETURNING id", key(habit)):
            raise Problem(GONE, status=404)

    def start_again(self, data: Mapping[str, Any]) -> None:
        """Begin a new time. The one that ends now stays in the list."""
        with self._database.transaction():
            row, now = self._row(data.get("id")), self._now()
            if row["kind"] != QUIT:
                raise Problem(UNREADABLE)
            at = moment_of(data["at"], now) if data.get("at") else now
            if wall(at) < row["began"]:
                raise Problem("Choose a moment after the beginning.")
            if self._database.read("SELECT COUNT(*) AS n FROM health_runs WHERE habit = ?", row["id"])[0]["n"] >= MAX_RUNS:  # fmt: skip
                raise Problem("There is no more room for earlier times. Delete some of them.", status=507)
            self._database.write("INSERT INTO health_runs (habit, began, ended, note) VALUES (?, ?, ?, ?)", row["id"], row["began"], wall(at), words(data.get("note"), MAX_NOTE))  # fmt: skip
            self._database.write(
                "UPDATE health_habits SET began = ?, told = 0 WHERE id = ?", wall(at), row["id"]
            )

    def undo_start(self, habit: object) -> None:
        """Take back the last new beginning, such as after a wrong click."""
        with self._database.transaction():
            row = self._row(habit)
            runs = self._database.read("SELECT id, began, ended FROM health_runs WHERE habit = ? ORDER BY ended DESC, id DESC LIMIT 1", row["id"])  # fmt: skip
            if not runs:
                raise Problem(GONE, status=404)
            days = last_milestone((self._now() - datetime.fromisoformat(runs[0]["began"])).days)
            self._database.write("DELETE FROM health_runs WHERE id = ?", runs[0]["id"])
            self._database.write("UPDATE health_habits SET began = ?, told = ? WHERE id = ?", runs[0]["began"], days, row["id"])  # fmt: skip

    def remove_run(self, run: object) -> None:
        if not self._database.read("DELETE FROM health_runs WHERE id = ? RETURNING id", key(run)):
            raise Problem(GONE, status=404)

    def feel(self, data: Mapping[str, Any]) -> None:
        """Write down a craving that somebody got through, or is just in."""
        strength, now = data.get("strength"), self._now()
        if type(strength) is not int or not 1 <= strength <= 5:
            raise Problem("Choose how strong it is.")
        at = moment_of(data["at"], now) if data.get("at") else now
        with self._database.transaction():
            row = self._row(data.get("id"))
            if self._database.read("SELECT COUNT(*) AS n FROM health_urges WHERE habit = ?", row["id"])[0]["n"] >= MAX_URGES:  # fmt: skip
                raise Problem("There is no more room for entries. Delete some that you do not need any more.", status=507)  # fmt: skip
            self._database.write("INSERT INTO health_urges (habit, at, strength, trigger, note) VALUES (?, ?, ?, ?, ?)", row["id"], wall(at), strength, line(data.get("trigger"), MAX_NAME), words(data.get("note"), MAX_NOTE))  # fmt: skip

    def remove_urge(self, urge: object) -> None:
        if not self._database.read("DELETE FROM health_urges WHERE id = ? RETURNING id", key(urge)):
            raise Problem(GONE, status=404)

    def tick(self, data: Mapping[str, Any]) -> None:
        """Something was done on a day, or was not."""
        row, day = self._row(data.get("id")), day_of(data.get("day"), self._now().date()).isoformat()
        if row["kind"] != BUILD:
            raise Problem(UNREADABLE)
        if data.get("done") is True:
            self._database.write(
                "INSERT OR IGNORE INTO health_ticks (habit, day) VALUES (?, ?)", row["id"], day
            )
        else:
            self._database.write("DELETE FROM health_ticks WHERE habit = ? AND day = ?", row["id"], day)
