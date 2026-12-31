# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Bookmarks, and passages that somebody marked with a colour or wrote something about."""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from typing import Any

from veil.addons.books.library import Library
from veil.addons.books.schema import MAX_ALL_MARKS, MAX_MARKS, MAX_NOTE, MAX_QUOTE
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.finding import plain
from veil.core.i18n import day_text, number_text, t
from veil.core.learning import MAX_TEXT, StudyCard

BOOKMARK, HIGHLIGHT = "bookmark", "highlight"
COLOURS = ("yellow", "green", "blue", "pink", "purple")
MAX_PLACE = 10**8
MAX_PAGE = 100


def _place(value: object) -> int:
    if type(value) is not int or not 0 <= value < MAX_PLACE:
        raise Problem("This place in the book does not exist.")
    return value


def _words(value: object, most: int) -> str:
    return value.replace("\0", "").strip()[:most] if isinstance(value, str) else ""


class Marks:
    def __init__(self, database: Database, library: Library, clock: Callable[[], float] = time.time) -> None:
        self._database = database
        self._library = library
        self._clock = clock

    def of(self, book: object) -> list[dict[str, Any]]:
        """All marks of one book, in the order of the book."""
        row = self._library.row(book)
        return [self._public(mark) for mark in self._database.read("SELECT * FROM books_marks WHERE book = ? ORDER BY section, start, id", row["id"])]  # fmt: skip

    @staticmethod
    def _public(row: Any) -> dict[str, Any]:
        return {name: row[name] for name in ("id", "book", "kind", "section", "start", "finish", "quote", "note", "colour", "created")}  # fmt: skip

    def one(self, mark: int) -> Any:
        rows = self._database.read("SELECT * FROM books_marks WHERE id = ?", mark)
        if not rows:
            raise Problem("This mark is no longer available.", status=404)
        return rows[0]

    def save(self, data: Mapping[str, Any]) -> dict[str, Any]:
        """Make a mark, or change the colour and the note of one."""
        colour = data.get("colour") if data.get("colour") in COLOURS else COLOURS[0]
        note, now = _words(data.get("note"), MAX_NOTE), self._clock()
        if data.get("id") is not None:
            row = self.one(data["id"] if type(data["id"]) is int else 0)
            self._database.write("UPDATE books_marks SET note = ?, colour = ?, changed = ? WHERE id = ?", note, colour if row["kind"] == HIGHLIGHT else "", now, row["id"])  # fmt: skip
            return self._public(self.one(row["id"]))
        book = self._library.row(data.get("book"))
        kind = HIGHLIGHT if data.get("kind") == HIGHLIGHT else BOOKMARK
        section, start = _place(data.get("section")), _place(data.get("start"))
        finish = _place(data.get("finish")) if kind == HIGHLIGHT else start
        if kind == HIGHLIGHT and not start < finish <= start + MAX_QUOTE * 4:
            raise Problem("Choose a shorter passage.")
        with self._database.transaction():
            if kind == BOOKMARK and (same := self._database.read("SELECT id FROM books_marks WHERE book = ? AND kind = ? AND section = ? AND start = ?", book["id"], kind, section, start)):  # fmt: skip
                return self._public(self.one(same[0]["id"]))
            for where, values, most in ((" WHERE book = ?", (book["id"],), MAX_MARKS), ("", (), MAX_ALL_MARKS)):  # fmt: skip
                if self._database.read(f"SELECT COUNT(*) AS n FROM books_marks{where}", *values)[0]["n"] >= most:  # noqa: S608 - fixed texts  # fmt: skip
                    raise Problem(t("There is room for {most} marks. Delete some first.", most=number_text(most)))  # fmt: skip
            self._database.write(
                "INSERT INTO books_marks (book, kind, section, start, finish, quote, note, colour, created, changed) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                book["id"], kind, section, start, finish, _words(data.get("quote"), MAX_QUOTE), note, colour if kind == HIGHLIGHT else "", now, now,
            )  # fmt: skip
            self._database.write("UPDATE books_items SET touched = ? WHERE id = ?", now, book["id"])
            return self._public(self.one(self._database.read("SELECT MAX(id) AS id FROM books_marks")[0]["id"]))  # fmt: skip

    def delete(self, mark: int) -> None:
        self._database.write("DELETE FROM books_marks WHERE id = ?", self.one(mark)["id"])

    def all(self, search: str = "", start: int = 0) -> tuple[list[dict[str, Any]], int]:
        """The marked passages of all books, the newest first."""
        words = plain(search).split()[:8]
        found = []
        for row in self._database.read("SELECT m.*, s.title, s.author FROM books_marks m JOIN books_items s ON s.id = m.book WHERE m.kind = ? ORDER BY m.created DESC, m.id DESC", HIGHLIGHT):  # fmt: skip
            if words:
                text = plain(f"{row['quote']}\n{row['note']}\n{row['title']}\n{row['author']}")
                if not all(word in text for word in words):
                    continue
            found.append(row)
        return [{**self._public(row), "title": row["title"], "author": row["author"]} for row in found[max(0, start) : max(0, start) + MAX_PAGE]], len(found)  # fmt: skip

    def as_note(self, book: object, titles: Callable[[int], str]) -> tuple[str, str]:
        """All passages of a book as Markdown. Return the title and the text."""
        row = self._library.row(book)
        lines = [f"# {_plain(row['title'])}"]
        if row["author"]:
            lines.append(f"*{_plain(row['author'])}*")
        chapter = ""
        passages = [mark for mark in self.of(row["id"]) if mark["kind"] == HIGHLIGHT]
        if not passages:
            raise Problem("There are no marked passages in this book yet.")
        for mark in passages:
            if (title := titles(mark["section"])) and title != chapter:
                lines.append(f"## {_plain(title)}")
                chapter = title
            lines.append(
                "\n".join(f"> {_plain(line)}" for line in mark["quote"].splitlines() if line.strip())
            )
            if mark["note"]:
                lines.append(_plain(mark["note"]))
        lines.append(t("From Books, {day}", day=day_text(self._library.today(), year=True)))
        return row["title"], "\n\n".join(lines) + "\n"

    def card(self, mark: int, front: str, back: str) -> tuple[str, StudyCard]:
        """A card for learning out of a passage. Return the name of its deck, too."""
        row = self.one(mark)
        book = self._library.row(row["book"])
        front, back = front.strip()[:MAX_TEXT], back.strip()[:MAX_TEXT]
        if not front or not back:
            raise Problem("Write something on both sides of the card.")
        return book["title"].replace("::", " "), StudyCard(f"mark-{row['id']}-{int(row['created'])}", front, back)  # fmt: skip


def _plain(text: str) -> str:
    """Signs that would mean something in Markdown stay what they are."""
    for sign in "\\`*_[]<>#":
        text = text.replace(sign, f"\\{sign}")
    return text
