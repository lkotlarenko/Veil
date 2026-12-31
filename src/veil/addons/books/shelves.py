# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Shelves that people make themselves. A book can stand on many of them."""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from typing import Any

from veil.addons.books.library import Choice, Library
from veil.addons.books.schema import MAX_NAME, MAX_ON_SHELF, MAX_SHELVES
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.glances import one_line
from veil.core.i18n import number_text, t


def book_ids(value: object, most: int = MAX_ON_SHELF) -> list[int]:
    if not isinstance(value, list) or not value or len(value) > most or not all(type(book) is int and 0 < book < 10**15 for book in value):  # fmt: skip
        raise Problem(t("Choose up to {most} books.", most=number_text(most)))
    return list(dict.fromkeys(value))


class Shelves:
    def __init__(self, database: Database, library: Library, clock: Callable[[], float] = time.time) -> None:
        self._database = database
        self._library = library
        self._clock = clock

    def all(self) -> list[dict[str, Any]]:
        rows = self._database.read("SELECT s.id, s.name, COUNT(o.book) AS books FROM books_shelves s LEFT JOIN books_on o ON o.shelf = s.id GROUP BY s.id ORDER BY s.name COLLATE NOCASE, s.id")  # fmt: skip
        return [{**dict(row), "covers": self._library.covers(Choice("shelf", str(row["id"])))} for row in rows]  # fmt: skip

    def row(self, shelf: int) -> Any:
        rows = self._database.read("SELECT * FROM books_shelves WHERE id = ?", shelf)
        if not rows:
            raise Problem("This shelf is no longer available.", status=404)
        return rows[0]

    def books(self, shelf: int) -> list[int]:
        return [row["book"] for row in self._database.read("SELECT book FROM books_on WHERE shelf = ? ORDER BY position, book", shelf)]  # fmt: skip

    def save(self, shelf: int, name: str) -> int:
        """Make a shelf, or give one another name. Return its number."""
        name = one_line(name)[:MAX_NAME]
        if not name:
            raise Problem("Give the shelf a name.")
        if shelf:
            self._database.write(
                "UPDATE books_shelves SET name = ? WHERE id = ?", name, self.row(shelf)["id"]
            )
            return shelf
        with self._database.transaction():
            if self._database.read("SELECT COUNT(*) AS n FROM books_shelves")[0]["n"] >= MAX_SHELVES:
                raise Problem(t("You can have up to {most} shelves.", most=number_text(MAX_SHELVES)))
            self._database.write("INSERT INTO books_shelves (name, created) VALUES (?, ?)", name, self._clock())  # fmt: skip
            return int(self._database.read("SELECT MAX(id) AS id FROM books_shelves")[0]["id"])

    def put(self, shelf: int, books: Sequence[int]) -> int:
        """Put books at the end of a shelf. Return how many are new there."""
        self.row(shelf)
        known = {book["id"] for book in self._library.describe(books)}
        added = 0
        with self._database.transaction():
            last = self._database.read("SELECT COUNT(*) AS n, COALESCE(MAX(position), 0) AS last FROM books_on WHERE shelf = ?", shelf)[0]  # fmt: skip
            if last["n"] + len(known) > MAX_ON_SHELF:
                raise Problem(t("A shelf can hold up to {most} books.", most=number_text(MAX_ON_SHELF)))
            for place, book in enumerate((book for book in books if book in known), start=last["last"] + 1):
                added += self._database.write("INSERT OR IGNORE INTO books_on VALUES (?, ?, ?)", shelf, book, place)  # fmt: skip
        return added

    def take(self, shelf: int, books: Sequence[int]) -> None:
        with self._database.transaction():
            for book in books:
                self._database.write("DELETE FROM books_on WHERE shelf = ? AND book = ?", shelf, book)

    def delete(self, shelf: int) -> None:
        """Only the shelf goes. Its books stay."""
        self._database.write("DELETE FROM books_shelves WHERE id = ?", self.row(shelf)["id"])
