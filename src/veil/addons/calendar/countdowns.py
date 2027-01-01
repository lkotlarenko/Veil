# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Days that somebody looks forward to. The page counts, and the homepage shows the next one."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass
from datetime import date
from typing import Any

from veil.addons.calendar.schema import FIRST_YEAR, LAST_YEAR, MAX_COUNTDOWNS, MAX_NAME
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.i18n import t


@dataclass(frozen=True)
class Countdown:
    id: int
    name: str
    day: str
    yearly: bool

    def goal(self, today: date) -> date:
        """The day itself, or the next time that it comes round."""
        day = date.fromisoformat(self.day)
        if not self.yearly or day >= today:
            return day
        now = _in_year(day, today.year)
        return now if now >= today else _in_year(day, today.year + 1)


def _in_year(day: date, year: int) -> date:
    try:
        return day.replace(year=year)
    except ValueError:  # February 29.
        return date(year, 2, 28)


class Countdowns:
    def __init__(self, database: Database) -> None:
        self._database = database

    def all(self) -> list[Countdown]:
        rows = self._database.read("SELECT id, name, day, yearly FROM calendar_countdowns ORDER BY id")
        return [Countdown(row["id"], row["name"], row["day"], bool(row["yearly"])) for row in rows]

    def public(self) -> list[dict[str, Any]]:
        return [asdict(one) for one in self.all()]

    def next(self, today: date) -> tuple[Countdown, int] | None:
        """The one that comes first, with the days until then."""
        waiting = [(days, one) for one in self.all() if (days := (one.goal(today) - today).days) >= 0]
        if not waiting:
            return None
        days, one = min(waiting, key=lambda item: (item[0], item[1].id))
        return one, days

    def save(self, number: int, data: Mapping[str, Any]) -> None:
        given = data.get("name")
        name = " ".join(given.split())[:MAX_NAME] if isinstance(given, str) else ""
        if not name.isprintable() or not name:
            raise Problem("Give the countdown a name.")
        try:
            day = date.fromisoformat(str(data.get("day"))[:10])
        except ValueError:
            raise Problem("Choose a day.") from None
        if not FIRST_YEAR - 100 <= day.year <= LAST_YEAR:
            raise Problem("Choose a day.")
        yearly = data.get("yearly") is True
        with self._database.transaction():
            if number:
                if not self._database.read("UPDATE calendar_countdowns SET name = ?, day = ?, yearly = ? WHERE id = ? RETURNING id", name, day.isoformat(), yearly, number):  # fmt: skip
                    raise Problem("This countdown is no longer there.", status=404)
                return
            if self._database.read("SELECT COUNT(*) AS n FROM calendar_countdowns")[0]["n"] >= MAX_COUNTDOWNS:
                raise Problem(t("There can be up to {most} countdowns.", most=MAX_COUNTDOWNS))
            self._database.write("INSERT INTO calendar_countdowns (name, day, yearly) VALUES (?, ?, ?)", name, day.isoformat(), yearly)  # fmt: skip

    def remove(self, number: int) -> None:
        self._database.write("DELETE FROM calendar_countdowns WHERE id = ?", number)
