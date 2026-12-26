# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""How much somebody reads: their place in each book, the time, the goal of the year and the statistics."""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from datetime import date, timedelta
from typing import Any

from veil.addons.books.library import Library
from veil.addons.books.schema import MAX_DAYS, MAX_GOAL
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.i18n import number_text, t
from veil.core.measures import by_day

MOST_AT_ONCE = 900.0  # Seconds. A page tells it at least every minute, or later if the connection was away.
SPANS = {"week": 7, "month": 30, "year": 365, "all": 0}
TOP = 10
TOP_SHOWN = 5  # In each list of the statistics.
PAGE = 1800  # Letters of a page, for books that have none.
QUICKEST = 10.0  # Seconds for a page. Whoever is faster looks for something and does not read.


class Reading:
    def __init__(self, database: Database, library: Library, clock: Callable[[], float] = time.time) -> None:
        self._database = database
        self._library = library
        self._clock = clock

    def note(self, book: object, section: int, letter: int, sizes: Sequence[int], seconds: float) -> dict[str, Any]:  # fmt: skip
        """Remember where somebody is in a book. ``sizes`` says how long each part of it is, or is all ones for pages."""
        row = self._library.row(book)
        if not 0 <= section < len(sizes) or not 0 <= letter < 10**8:
            raise Problem("This place in the book does not exist.")
        whole = max(1, sum(sizes))
        percent = min(100.0, 100 * (sum(sizes[:section]) + min(letter, sizes[section])) / whole)
        seconds = min(max(0.0, seconds), MOST_AT_ONCE)
        today, now = self._library.today().isoformat(), self._clock()
        starts = row["status"] in {"", "want", "hold"} and (seconds > 0 or percent > 0)
        with self._database.transaction():
            self._database.write(
                "UPDATE books_items SET section = ?, letter = ?, percent = ?, seconds = seconds + ?, opened = ?, status = ?, started = ? WHERE id = ?",
                section, letter, round(percent, 2), seconds, now, "reading" if starts else row["status"], row["started"] or (today if starts else ""), row["id"],
            )  # fmt: skip
            if seconds:
                length = row["pages"] or row["letters"] / PAGE
                pages = min(max(0.0, percent - row["percent"]) / 100 * length, seconds / QUICKEST)
                self._database.write(
                    "INSERT INTO books_days (day, book, seconds, pages) VALUES (?, ?, ?, ?) ON CONFLICT (day, book)"
                    " DO UPDATE SET seconds = seconds + excluded.seconds, pages = pages + excluded.pages", today, row["id"], seconds, pages,
                )  # fmt: skip
                if self._database.read("SELECT COUNT(*) AS n FROM books_days")[0]["n"] > MAX_DAYS:
                    self._database.write("DELETE FROM books_days WHERE day = (SELECT MIN(day) FROM books_days)")  # fmt: skip
        return {"percent": round(percent, 2), "status": "reading" if starts else row["status"]}

    def forget(self) -> None:
        """Forget when and how long somebody read. The place in each book, the status and the marks stay."""
        with self._database.transaction():
            self._database.write("DELETE FROM books_days")
            self._database.write("UPDATE books_items SET seconds = 0 WHERE seconds > 0")

    # --- The goal of a year ---

    def goal(self) -> dict[str, Any]:
        year = self._library.today().year
        rows = self._database.read("SELECT books FROM books_goals WHERE year = ?", year)
        done = self._database.read("SELECT COUNT(*) AS n FROM books_done WHERE day >= ? AND day <= ?", f"{year}-01-01", f"{year}-12-31")[0]["n"]  # fmt: skip
        return {"year": year, "goal": rows[0]["books"] if rows else 0, "done": done}

    def set_goal(self, books: object) -> None:
        if type(books) is not int or not 0 <= books <= MAX_GOAL:
            raise Problem(t("Choose a number up to {most}.", most=number_text(MAX_GOAL)))
        year = self._library.today().year
        if books:
            self._database.write("INSERT INTO books_goals VALUES (?, ?) ON CONFLICT (year) DO UPDATE SET books = excluded.books", year, books)  # fmt: skip
        else:
            self._database.write("DELETE FROM books_goals WHERE year = ?", year)

    # --- Statistics ---

    def daily(self, measure: str, first: str, last: str) -> dict[date, float]:
        source = {
            "read": "SELECT day, SUM(seconds) / 60 AS n FROM books_days",
            "pages": "SELECT day, NULLIF(ROUND(SUM(pages)), 0) AS n FROM books_days",
            "finished": "SELECT day, COUNT(*) AS n FROM books_done",
        }[measure]
        return by_day(self._database.read(f"{source} WHERE day BETWEEN ? AND ? GROUP BY day", first, last))

    def most_read(self, first: str, last: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """The books and the authors somebody spent most time with."""
        found = []
        for name, more in (("s.title", ""), ("s.author", " AND s.author <> ''")):
            key = "s.id" if name == "s.title" else name
            rows = self._database.read(
                f"SELECT MAX({name}) AS name, SUM(d.seconds) AS seconds FROM books_days d JOIN books_items s ON s.id = d.book"  # noqa: S608 - fixed texts
                f" WHERE d.day BETWEEN ? AND ?{more} GROUP BY {key} ORDER BY seconds DESC, name LIMIT ?", first, last, TOP_SHOWN,
            )  # fmt: skip
            found.append([dict(row) for row in rows])
        return found[0], found[1]

    def streak(self) -> int:
        """On how many days in a row somebody read. Today only counts once there is something."""
        days = {row["day"] for row in self._database.read("SELECT DISTINCT day FROM books_days")}
        day, count = self._library.today(), 0
        if day.isoformat() not in days:
            day -= timedelta(days=1)
        while day.isoformat() in days:
            count, day = count + 1, day - timedelta(days=1)
        return count

    def seconds_since(self, first: date) -> float:
        return float(self._database.read("SELECT COALESCE(SUM(seconds), 0) AS n FROM books_days WHERE day >= ?", first.isoformat())[0]["n"])  # fmt: skip

    def statistics(self, span: str) -> dict[str, Any]:
        days = SPANS.get(span, SPANS["month"])
        today = self._library.today()
        since = (today - timedelta(days=days - 1)).isoformat() if days else ""
        sums = {row["day"]: row["n"] for row in self._database.read("SELECT day, SUM(seconds) AS n FROM books_days WHERE day >= ? GROUP BY day", since)}  # fmt: skip
        finished: dict[str, int] = {}
        for row in self._database.read("SELECT day FROM books_done WHERE day >= ?", since):
            finished[row["day"][:7]] = finished.get(row["day"][:7], 0) + 1
        if 0 < days <= 31:
            names = [(today - timedelta(days=back)).isoformat() for back in range(days - 1, -1, -1)]
            by_name = sums
        else:  # Months: the last 12, or all that there are, up to 36.
            first = min([*sums, *(f"{month}-01" for month in finished)], default=today.isoformat())[:7]
            names, by_name = _months(today, 12 if days else 36, "" if days else first), {}
            for day, seconds in sums.items():
                by_name[day[:7]] = by_name.get(day[:7], 0) + seconds
        top = self._database.read("SELECT d.book, SUM(d.seconds) AS seconds FROM books_days d WHERE d.day >= ? GROUP BY d.book ORDER BY seconds DESC LIMIT ?", since, TOP)  # fmt: skip
        authors = self._database.read("SELECT s.author AS name, SUM(d.seconds) AS seconds FROM books_days d JOIN books_items s ON s.id = d.book WHERE d.day >= ? AND s.author <> ''"
                                      " GROUP BY s.author ORDER BY seconds DESC LIMIT ?", since, TOP)  # fmt: skip
        known = {book["id"]: book for book in self._library.describe([row["book"] for row in top])}
        count, size = self._library.size()
        return {
            "seconds": sum(sums.values()), "days": len(sums), "streak": self.streak(), "finished": sum(finished.values()),
            "columns": [{"name": name, "seconds": by_name.get(name, 0)} for name in names],
            "months": [{"name": name, "books": finished.get(name, 0)} for name in (names if not 0 < days <= 31 else [])],
            "books": [{**known[row["book"]], "seconds": row["seconds"]} for row in top if row["book"] in known], "authors": [dict(row) for row in authors],
            "library": {"books": count, "size": size}, "goal": self.goal(),
        }  # fmt: skip


def _months(today: date, most: int, first: str) -> list[str]:
    found: list[str] = []
    year, month = today.year, today.month
    while len(found) < most and f"{year:04}-{month:02}" >= first:
        found.append(f"{year:04}-{month:02}")
        year, month = (year, month - 1) if month > 1 else (year - 1, 12)
    return found[::-1]
