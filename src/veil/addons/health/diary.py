# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What somebody writes down about a day: drinks, weight and other measures, sleep, mood, energy, own trackers and a note."""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from datetime import date, datetime, timedelta
from typing import Any

from veil.addons.health.checked import (  # fmt: skip
    COLOURS,
    GONE,
    ICONS,
    KINDS,
    MARKS,
    METRICS,
    NUMBER,
    PRESSURE,
    SCALE,
    UNREADABLE,
    WATER,
    YES,
    Metric,
    day_of,
    key,
    line,
    number,
    one_of,
    time_of,
    words,
)
from veil.addons.health.schema import MAX_A_DAY, MAX_CUPS, MAX_NAME, MAX_NOTE, MAX_TRACKERS, MAX_VALUES
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.i18n import N, t

DAY = timedelta(days=1)
WATER_GOAL = 2000.0  # Until somebody chooses another one.
CUPS = (
    (N("Small glass"), 200, "glass-water"),
    (N("Large glass"), 300, "cup-soda"),
    (N("Bottle"), 500, "milk"),
)
PAGE = 60
ALWAYS = "0001-01-01"  # Since when a first goal counts.
_SCALE, _YES, _NUMBER = Metric("", "", 1, 5, 0, "star"), Metric("", "", 0, 1, 0, "check"), Metric("", "", -1e9, 1e9, 2, "hash")  # fmt: skip


class Diary:
    """All methods may be called by any thread."""

    def __init__(self, database: Database, clock: Callable[[], float] = time.time) -> None:
        self._database = database
        self._clock = clock

    def now(self) -> datetime:
        return datetime.fromtimestamp(self._clock()).replace(microsecond=0)

    def today(self) -> date:
        return self.now().date()

    # --- Reading ---

    def cups(self) -> list[dict[str, Any]]:
        """Own cups, or those that Veil suggests until somebody changes them. They have no number then."""
        rows = self._database.read("SELECT id, name, amount, icon FROM health_cups ORDER BY amount, id")
        return [dict(row) for row in rows] or [{"id": 0, "name": t(name), "amount": amount, "icon": icon} for name, amount, icon in CUPS]  # fmt: skip

    def trackers(self) -> list[dict[str, Any]]:
        rows = self._database.read("SELECT * FROM health_trackers ORDER BY archived, id")
        return [{**dict(row), "archived": bool(row["archived"]), "what": f"t{row['id']}"} for row in rows]

    def day(self, day: date) -> dict[str, Any]:
        name = day.isoformat()
        values = self._database.read("SELECT id, what, time, value, second, note FROM health_values WHERE day = ? ORDER BY time, id", name)  # fmt: skip
        marks = self._database.read("SELECT what, value FROM health_marks WHERE day = ?", name)
        notes = self._database.read("SELECT text FROM health_notes WHERE day = ?", name)
        return {
            "day": name, "values": [dict(row) for row in values], "marks": {row["what"]: row["value"] for row in marks},
            "note": notes[0]["text"] if notes else "", "goal": self.water_goal(day),
        }  # fmt: skip

    def newest(self) -> dict[str, dict[str, Any]]:
        """The last value of everything that was ever measured."""
        rows = self._database.read(
            "SELECT what, day, time, value, second FROM (SELECT *, ROW_NUMBER() OVER (PARTITION BY what ORDER BY day DESC, time DESC, id DESC) AS place"
            " FROM health_values WHERE what != ?) WHERE place = 1", WATER,
        )  # fmt: skip
        return {row["what"]: dict(row) for row in rows}

    def listed(self, what: str, before: str) -> dict[str, Any]:
        """The values of one kind, the newest first. ``before`` is the end of the last answer."""
        if what not in METRICS:
            raise Problem(GONE, status=404)
        at, _, last = before.partition("_")
        rows = self._database.read(
            "SELECT id, day, time, value, second, note FROM health_values WHERE what = ? AND (? = '' OR (day || time, id) < (?, ?))"
            " ORDER BY day DESC, time DESC, id DESC LIMIT ?", what, at, at, key(last), PAGE + 1,
        )  # fmt: skip
        shown = [dict(row) for row in rows[:PAGE]]
        end = f"{shown[-1]['day']}{shown[-1]['time']}_{shown[-1]['id']}" if len(rows) > PAGE else ""
        return {"values": shown, "before": end}

    def daily(self, what: str, first: date, last: date) -> dict[date, float]:
        """One number for each day that has any: the sum of all drinks, or the average of everything else."""
        if what in METRICS:
            way = "SUM" if what == WATER else "AVG"
            rows = self._database.read(f"SELECT day, {way}(value) AS value FROM health_values WHERE what = ? AND day BETWEEN ? AND ? GROUP BY day", what, first.isoformat(), last.isoformat())  # fmt: skip  # noqa: S608 - fixed text
        else:
            rows = self._database.read("SELECT day, value FROM health_marks WHERE what = ? AND day BETWEEN ? AND ? ORDER BY day", what, first.isoformat(), last.isoformat())  # fmt: skip
        return {date.fromisoformat(row["day"]): row["value"] for row in rows}

    def lower(self, first: date, last: date) -> dict[date, float]:
        """The lower number of the blood pressure."""
        rows = self._database.read("SELECT day, AVG(second) AS value FROM health_values WHERE what = ? AND day BETWEEN ? AND ? GROUP BY day", PRESSURE, first.isoformat(), last.isoformat())  # fmt: skip
        return {date.fromisoformat(row["day"]): row["value"] for row in rows}

    # --- Goals ---

    def goal(self, what: str, day: date) -> tuple[float | None, float | None]:
        """The goal that counted on a day."""
        rows = self._database.read("SELECT low, high FROM health_goals WHERE what = ? AND since <= ? ORDER BY since DESC LIMIT 1", what, day.isoformat())  # fmt: skip
        return (rows[0]["low"], rows[0]["high"]) if rows else (None, None)

    def water_goal(self, day: date) -> float:
        return self.goal(WATER, day)[0] or WATER_GOAL

    def set_goal(self, data: Mapping[str, Any]) -> None:
        """Drinks have one number, and everything else a range that may be open on one side."""
        what, today = one_of(data.get("what"), METRICS), self.today().isoformat()
        metric = METRICS[what]
        if what == WATER:
            low: float | None = number(data.get("low"), Metric(t("The goal"), "ml", 100, 10_000, 0, ""))
            high = None
        else:
            low, high = (None if data.get(name) is None else number(data[name], metric) for name in ("low", "high"))  # fmt: skip
            if low is not None and high is not None and low > high:
                raise Problem("The first number has to be the smaller one.")
        with self._database.transaction():
            known = self._database.read("SELECT 1 FROM health_goals WHERE what = ? LIMIT 1", what)
            # The first goal counts for the days before as well. Otherwise nobody could see how they did.
            since = today if known else ALWAYS
            self._database.write("INSERT OR REPLACE INTO health_goals (what, since, low, high) VALUES (?, ?, ?, ?)", what, since, low, high)  # fmt: skip

    def water_streak(self) -> dict[str, int]:
        """Days in a row on which the goal was reached. Today only counts once it is, and never against anybody."""
        today = self.today()
        drunk = self.daily(WATER, date(1900, 1, 1), today)
        goals = [(date.fromisoformat(row["since"]), row["low"]) for row in self._database.read("SELECT since, low FROM health_goals WHERE what = ? ORDER BY since", WATER)]  # fmt: skip

        def reached(day: date) -> bool:
            goal = next((low for since, low in reversed(goals) if since <= day), None) or WATER_GOAL
            return drunk.get(day, 0) >= goal

        days = [day for day in sorted(drunk) if reached(day)]
        longest = run = 0
        for index, day in enumerate(days):
            run = run + 1 if index and day - days[index - 1] == DAY else 1
            longest = max(longest, run)
        return {
            "now": run if days and days[-1] >= today - DAY else 0,
            "longest": longest,
            "reached": len(days),
        }

    # --- Writing ---

    def add(self, data: Mapping[str, Any]) -> int:
        """Write down a value, or change the one with this id."""
        what, now = one_of(data.get("what"), METRICS), self.now()
        metric = METRICS[what]
        day = day_of(data["day"], now.date()) if data.get("day") else now.date()
        clock = time_of(data["time"]) if data.get("time") else now.strftime("%H:%M")
        value, second = number(data.get("value"), metric), None
        if what == PRESSURE:
            second = number(data.get("second"), Metric(t("The lower number"), metric.unit, 20, 250, 0, ""))
            if second >= value:
                raise Problem("The first number of a blood pressure is the larger one.")
        note = words(data.get("note"), MAX_NOTE)
        with self._database.transaction():
            if data.get("id"):
                rows = self._database.read("UPDATE health_values SET day = ?, time = ?, value = ?, second = ?, note = ? WHERE id = ? AND what = ? RETURNING id", day.isoformat(), clock, value, second, note, key(data["id"]), what)  # fmt: skip
                if not rows:
                    raise Problem(GONE, status=404)
                return int(rows[0]["id"])
            if self._database.read("SELECT COUNT(*) AS n FROM health_values WHERE what = ? AND day = ?", what, day.isoformat())[0]["n"] >= MAX_A_DAY:  # fmt: skip
                raise Problem("There are too many entries on this day.")
            if self._database.read("SELECT COUNT(*) AS n FROM health_values")[0]["n"] >= MAX_VALUES:
                raise Problem("There is no more room for entries. Delete some that you do not need any more.", status=507)  # fmt: skip
            row = self._database.read("INSERT INTO health_values (what, day, time, value, second, note) VALUES (?, ?, ?, ?, ?, ?) RETURNING id", what, day.isoformat(), clock, value, second, note)  # fmt: skip
            return int(row[0]["id"])

    def remove(self, value_id: object) -> None:
        if not self._database.read("DELETE FROM health_values WHERE id = ? RETURNING id", key(value_id)):
            raise Problem(GONE, status=404)

    def check_in(self, data: Mapping[str, Any]) -> None:
        """Write down how a day was. Whatever is not named stays, and nothing takes something away."""
        day, marks = day_of(data.get("day"), self.today()).isoformat(), data.get("marks", {})
        if not isinstance(marks, dict) or len(marks) > len(MARKS) + MAX_TRACKERS:
            raise Problem(UNREADABLE)
        own = {tracker["what"]: tracker for tracker in self.trackers()}
        found: dict[str, float | None] = {}
        for what, value in marks.items():
            tracker = own.get(what)
            if what not in MARKS and tracker is None:
                raise Problem(GONE, status=404)
            metric = {SCALE: _SCALE, YES: _YES, NUMBER: _NUMBER}[tracker["kind"]] if tracker else MARKS[what]
            if tracker:
                metric = Metric(tracker["name"], "", metric.low, metric.high, metric.digits, "")
            found[what] = None if value is None else number(value, metric)
        with self._database.transaction():
            for what, value in found.items():
                if value is None:
                    self._database.write("DELETE FROM health_marks WHERE what = ? AND day = ?", what, day)
                else:
                    self._database.write("INSERT OR REPLACE INTO health_marks (what, day, value) VALUES (?, ?, ?)", what, day, value)  # fmt: skip
            if "note" in data:
                text = words(data["note"], MAX_NOTE)
                if text:
                    self._database.write("INSERT OR REPLACE INTO health_notes (day, text) VALUES (?, ?)", day, text)  # fmt: skip
                else:
                    self._database.write("DELETE FROM health_notes WHERE day = ?", day)

    def checked_in(self, day: date) -> bool:
        return bool(self._database.read("SELECT 1 FROM health_marks WHERE day = ? LIMIT 1", day.isoformat()))

    def save_cups(self, given: object) -> None:
        """All cups at once. Without any, those that Veil suggests are back."""
        if not isinstance(given, list) or len(given) > MAX_CUPS or not all(isinstance(cup, dict) for cup in given):  # fmt: skip
            raise Problem(t("There can be up to {most} cups.", most=MAX_CUPS))
        cups = [
            (line(cup.get("name"), MAX_NAME, N("Give the cup a name.")), int(number(cup.get("amount"), Metric(t("A cup"), "ml", 10, 5000, 0, ""))), one_of(cup.get("icon"), ICONS))
            for cup in given
        ]  # fmt: skip
        with self._database.transaction():
            self._database.write("DELETE FROM health_cups")
            for cup in cups:
                self._database.write("INSERT INTO health_cups (name, amount, icon) VALUES (?, ?, ?)", *cup)

    def save_tracker(self, data: Mapping[str, Any]) -> int:
        name = line(data.get("name"), MAX_NAME, N("Give the tracker a name."))
        icon, colour = one_of(data.get("icon"), ICONS), one_of(data.get("colour"), COLOURS)
        unit, archived = line(data.get("unit"), 12), data.get("archived") is True
        with self._database.transaction():
            if data.get("id"):
                # The kind stays, because the old days would mean something else otherwise.
                rows = self._database.read("UPDATE health_trackers SET name = ?, unit = ?, icon = ?, colour = ?, archived = ? WHERE id = ? RETURNING id", name, unit, icon, colour, archived, key(data["id"]))  # fmt: skip
                if not rows:
                    raise Problem(GONE, status=404)
                return int(rows[0]["id"])
            if self._database.read("SELECT COUNT(*) AS n FROM health_trackers")[0]["n"] >= MAX_TRACKERS:
                raise Problem(t("There can be up to {most} trackers.", most=MAX_TRACKERS))
            kind = one_of(data.get("kind"), KINDS)
            rows = self._database.read("INSERT INTO health_trackers (name, kind, unit, icon, colour) VALUES (?, ?, ?, ?, ?) RETURNING id", name, kind, unit, icon, colour)  # fmt: skip
            return int(rows[0]["id"])

    def remove_tracker(self, tracker: object) -> None:
        """Delete a tracker with everything that was written down for it."""
        with self._database.transaction():
            if not self._database.read("DELETE FROM health_trackers WHERE id = ? RETURNING id", key(tracker)):
                raise Problem(GONE, status=404)
            self._database.write("DELETE FROM health_marks WHERE what = ?", f"t{key(tracker)}")
