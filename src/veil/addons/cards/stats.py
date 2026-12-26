# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Numbers about learning. They are made when somebody looks at them and never leave this computer."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from typing import Any

from veil.addons.cards.decks import Decks
from veil.addons.cards.schedule import MATURE, day_of, start_of
from veil.core.database import Database

YEAR = 371  # 53 weeks
MONTH = 30


class Stats:
    def __init__(self, database: Database, decks: Decks, clock: Callable[[], float]) -> None:
        self._database = database
        self._decks = decks
        self._clock = clock

    def read(self, deck_id: int = 0) -> dict[str, Any]:
        now = self._clock()
        today = day_of(now)
        where, ids = "1", []
        if deck_id:
            ids = [deck.id for deck in self._decks.family(deck_id)]
            where = f"deck IN ({', '.join('?' * len(ids))})"
        days = {
            row["day"]: row
            for row in self._database.read(
                "SELECT day, COUNT(*) AS n, SUM(took) AS took, SUM(state = 0) AS new FROM cards_reviews"  # noqa: S608 - fixed texts
                f" WHERE {where} GROUP BY day", *ids,
            )
        }  # fmt: skip
        first = today - YEAR + 1
        first -= date.fromordinal(first).weekday()  # Weeks begin on Monday.
        cards = self._database.read(
            "SELECT COUNT(*) AS total, SUM(state = 0) AS new, SUM(state IN (1, 3)) AS learning,"  # noqa: S608 - fixed texts
            " SUM(state = 2 AND days < ?) AS young, SUM(state = 2 AND days >= ?) AS mature,"
            f" SUM(suspended) AS suspended FROM cards_cards WHERE {where}",
            MATURE, MATURE, *ids,
        )[0]  # fmt: skip
        return {
            "today": date.fromordinal(today).isoformat(), "first": date.fromordinal(first).isoformat(),
            "days": [days[day]["n"] if day in days else 0 for day in range(first, today + 1)],
            "streak": self._streak(set(days), today), "longest": self._longest(sorted(days)),
            "answers": sum(row["n"] for row in days.values()),
            "seconds": sum(row["took"] for row in days.values()) // 1000,
            "today_answers": days[today]["n"] if today in days else 0,
            "today_seconds": days[today]["took"] // 1000 if today in days else 0,
            "retention": self._retention(where, ids, today), "forecast": self._forecast(where, ids, now),
            "cards": {name: cards[name] or 0 for name in cards.keys()},  # noqa: SIM118 - a row is no dict
        }  # fmt: skip

    def daily(self, measure: str, first: date, last: date) -> dict[date, float]:
        """Reviews in learning say nothing about what was remembered, so they do not count there."""
        what, more = {
            "answers": ("COUNT(*)", ""), "time": ("SUM(took) / 60000.0", ""), "remembered": ("100.0 * SUM(rating > 1) / COUNT(*)", " AND state = 2"),
        }[measure]  # fmt: skip
        rows = self._database.read(
            f"SELECT day, {what} AS n FROM cards_reviews WHERE day BETWEEN ? AND ?{more} GROUP BY day",  # noqa: S608 - fixed texts
            first.toordinal(), last.toordinal(),
        )  # fmt: skip
        return {date.fromordinal(row["day"]): row["n"] for row in rows}

    def kept(self, first: date, last: date) -> float | None:
        """How much was remembered in all these days together, in percent."""
        row = self._database.read("SELECT COUNT(*) AS n, SUM(rating > 1) AS known FROM cards_reviews WHERE state = 2 AND day BETWEEN ? AND ?", first.toordinal(), last.toordinal())[0]  # fmt: skip
        return 100 * row["known"] / row["n"] if row["n"] else None

    @staticmethod
    def _streak(days: set[int], today: int) -> int:
        """Count days in a row. Today only counts once something was learned, but breaks nothing."""
        day = today if today in days else today - 1
        count = 0
        while day in days:
            count, day = count + 1, day - 1
        return count

    @staticmethod
    def _longest(days: list[int]) -> int:
        best = run = 0
        before = None
        for day in days:
            run = run + 1 if before is not None and day == before + 1 else 1
            best, before = max(best, run), day
        return best

    def _retention(self, where: str, ids: list[int], today: int) -> dict[str, Any]:
        """How many reviews were remembered in the last 30 days. Cards in learning do not count."""
        rows = self._database.read(
            "SELECT days >= ? AS mature, COUNT(*) AS n, SUM(rating > 1) AS known FROM cards_reviews"  # noqa: S608 - fixed texts
            f" WHERE state = 2 AND day > ? AND {where} GROUP BY mature",
            MATURE, today - MONTH, *ids,
        )  # fmt: skip
        found = {bool(row["mature"]): (row["n"], row["known"]) for row in rows}
        young, mature = found.get(False, (0, 0)), found.get(True, (0, 0))

        def percent(count: int, known: int) -> float | None:
            return round(100 * known / count, 1) if count else None

        return {
            "all": percent(young[0] + mature[0], young[1] + mature[1]), "young": percent(*young),
            "mature": percent(*mature), "reviews": young[0] + mature[0],
        }  # fmt: skip

    def due_days(self, first: int, last: int) -> dict[int, int]:
        """How many cards come back on each study day. What is late counts for today."""
        now = self._clock()
        today = day_of(now)
        found: dict[int, int] = {}
        for row in self._database.read(
            "SELECT due, COUNT(*) AS n FROM cards_cards WHERE state != 0 AND suspended = 0 AND due < ? GROUP BY due", start_of(last + 1)
        ):  # fmt: skip
            day = max(today, day_of(row["due"] + 1))
            if first <= day <= last:
                found[day] = found.get(day, 0) + row["n"]
        return found

    def _forecast(self, where: str, ids: list[int], now: float) -> list[int]:
        """How many reviews are due on each of the next 30 days. What is late counts for today."""
        today = day_of(now)
        counts = [0] * MONTH
        rows = self._database.read(
            "SELECT due, COUNT(*) AS n FROM cards_cards WHERE state != 0 AND suspended = 0 AND due < ?"  # noqa: S608 - fixed texts
            f" AND {where} GROUP BY due", start_of(today + MONTH), *ids,
        )  # fmt: skip
        for row in rows:
            counts[max(0, day_of(row["due"] + 1) - today)] += row["n"]
        return counts
