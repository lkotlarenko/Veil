# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The list of all books, kept in the database. Real paths never leave this module."""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from veil.addons.books.kinds import book_kind, shown_kind
from veil.addons.books.prepared import Reader, is_text
from veil.addons.books.schema import MAX_BOOKS, MAX_GONE, MAX_REVIEW, MAX_TEXT
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.finding import plain
from veil.core.folder_index import FolderIndex, Kept, in_place, number_in, readable
from veil.core.glances import one_line
from veil.core.i18n import number_text, t
from veil.core.jobs import Job
from veil.core.naming import natural

MAX_PAGE = 200
MAX_WORDS = 8
MAX_IDS = 5000
OWN = ""  # The name of the folder in which Veil itself keeps books.
STATUSES = ("want", "reading", "finished", "hold")
SORTS = {
    "title": "s.sort, s.id", "author": "s.author = '', s.author COLLATE NOCASE, s.series COLLATE NOCASE, s.place, s.sort", "newest": "s.added DESC, s.id DESC",
    "opened": "s.opened DESC, s.id DESC", "rating": "s.rating DESC, s.sort", "year": "s.year = 0, s.year DESC, s.sort", "series": "s.place, s.sort",
}  # fmt: skip
_SHOWN = "s.*, EXISTS (SELECT 1 FROM books_done d WHERE d.book = s.id) AS done"
_COLUMNS = {"author": "s.author", "series": "s.series"}
KEPT = Kept(
    folders="books_folders", files="books_items", accepts=lambda name: bool(book_kind(name)),
    # Whatever somebody read, rated, marked or put on a shelf stays in the list without its file.
    free="{row}.touched = 0 AND {row}.opened = 0 AND NOT EXISTS (SELECT 1 FROM books_on o WHERE o.book = {row}.id)", latest="opened",
    most=MAX_BOOKS, most_gone=MAX_GONE,
    too_many=lambda: t("Books can show up to {most} books. Choose smaller folders.", most=number_text(MAX_BOOKS)),
    counted=lambda count: t("{count} books found", count=number_text(count)), reading=lambda: t("Reading what the books say about themselves"),
)  # fmt: skip


@dataclass(frozen=True)
class Choice:
    """Which books to show. Everything that is left out does not matter."""

    view: str = "all"  # "all", "status", "author", "series", "shelf" or "place".
    of: str = ""
    search: str = ""
    sort: str = "title"


def own_words(value: object, most: int = MAX_TEXT) -> str:
    return one_line(value)[:most] if isinstance(value, str) else ""


class Library:
    def __init__(self, database: Database, folders: Callable[[], list[Path]], store: Callable[[], Path], reader: Reader,
                 clock: Callable[[], float] = time.time) -> None:  # fmt: skip
        self._database = database
        self._store = store
        self._reader = reader
        self._clock = clock
        self._index = FolderIndex(database, KEPT, lambda: {OWN: store(), **{str(path): path for path in folders()}}, self._read, clock)  # fmt: skip
        self.folders = self._index.folders
        self.add = self._index.add
        self.count = self._index.count
        self.number_of = self._index.number_of
        self.places = self._index.places

    def today(self) -> date:
        return date.fromtimestamp(self._clock())

    def own_folder(self) -> int:
        """The number of the folder in which Veil itself keeps books."""
        return next(number for number, path in self.folders().items() if path == self._store())

    def leave_folders(self, chosen: Sequence[str]) -> None:
        self._index.leave_folders([OWN, *chosen])

    def place_name(self, place: str) -> str:
        if place == str(self.own_folder()):
            return t("Added to Veil")
        return self._index.place_name(place)

    # --- Reading the disk ---

    def scan(self, job: Job) -> dict[str, int]:
        """Compare the folders with the list, and read what new files say about themselves."""
        seen, changed, read = self._index.scan(job)
        return {"books": seen, "changed": changed, "read": read}

    def _read(self, row: Any, root: Path, path: Path, job: Job | None) -> dict[str, Any]:
        try:
            told, broken = self._reader.about(path, book_kind(path.name), job), ""
        except Problem as exc:
            if exc.status == 503:
                return {}  # Veil is closing or busy. The next search tries it again.
            told, broken = {"about": {}}, str(exc.args[0])
        about = {**told["about"], **json.loads(row["own"])}
        name = readable(path.name)
        for ending in (".zip", Path(name).suffix, ".fb2"):
            name = name.removesuffix(ending)
        return {
            "broken": broken, "cover": int(bool(told.get("cover"))), "pages": int(told.get("pages") or 0), "letters": int(told.get("letters") or 0),
            "language": str(about.get("language") or "")[:20], "publisher": str(about.get("publisher") or "")[:MAX_TEXT],
            "about": str(about.get("about") or "")[:MAX_REVIEW], **self._names({"title": name.replace("_", " "), **{key: value for key, value in about.items() if value}}),
        }  # fmt: skip

    @staticmethod
    def _names(about: Mapping[str, Any]) -> dict[str, Any]:
        """The columns by which books are found and sorted."""
        title, author, series = (str(about.get(key) or "")[:MAX_TEXT] for key in ("title", "author", "series"))  # fmt: skip
        return {
            "title": title, "author": author, "series": series, "place": float(about.get("place") or 0) if series else 0.0, "year": int(about.get("year") or 0),
            "sort": natural(title), "search": plain("\n".join((title, author, series))),
        }  # fmt: skip

    def known(self) -> dict[str, int]:
        """All books that can be opened, by their author and title."""
        where, folders = self._index.here("s")
        rows = self._database.read(f"SELECT s.id, s.author, s.title FROM books_items s WHERE {where}", *folders)  # noqa: S608 - question marks  # fmt: skip
        return {plain(f"{row['author']}\n{row['title']}"): row["id"] for row in rows}

    # --- One book ---

    def row(self, book: object) -> Any:
        row = self._index.row(book)
        if row is None:
            raise Problem("This book is not there any more.", status=404)
        return row

    def locate(self, book: object) -> tuple[Path, Any]:
        """Return the checked file of a book and its row."""
        row = self.row(book)
        found = self._index.locate(row)
        if found is None:
            raise Problem("This book is not there any more. Maybe its folder is not connected.", status=404)
        return found[0], row

    @staticmethod
    def key(path: Path, row: Any) -> str:
        """A text that changes when the file changes."""
        return f"{path}\0{row['size']}\0{row['modified']}"

    def cover(self, book: object, *, large: bool) -> Path:
        path, row = self.locate(book)
        if not row["cover"]:
            raise Problem("This book has no cover.", status=404)
        return self._reader.cover(path, book_kind(path.name), self.key(path, row), large=large)

    def show(self, book: object) -> dict[str, Any]:
        """Everything about one book."""
        row = self.row(book)
        (public,) = self.describe([row["id"]])
        own = json.loads(row["own"])
        shelves = self._database.read("SELECT s.id, s.name FROM books_on o JOIN books_shelves s ON s.id = o.shelf WHERE o.book = ? ORDER BY s.name COLLATE NOCASE", row["id"])  # fmt: skip
        done = self._database.read("SELECT day FROM books_done WHERE book = ? ORDER BY day", row["id"])
        marks = self._database.read("SELECT kind, COUNT(*) AS n FROM books_marks WHERE book = ? GROUP BY kind", row["id"])  # fmt: skip
        return {
            **public, "about": row["about"], "publisher": row["publisher"], "language": row["language"], "size": row["size"], "review": row["review"],
            "started": row["started"], "finished": [one["day"] for one in done], "shelves": [dict(one) for one in shelves],
            "marks": {one["kind"]: one["n"] for one in marks}, "changed": sorted(own), "own": row["folder"] == self.own_folder(), "today": self.today().isoformat(),
            "place_name": self.place_name(f"{row['folder']}/{row['directory']}" if row["directory"] else str(row["folder"])),
        }  # fmt: skip

    def change(self, book: object, data: Mapping[str, Any]) -> None:
        """Correct what is known about a book. The file itself never changes. An empty text brings back what the book says."""
        row = self.row(book)
        own = json.loads(row["own"])
        for key in ("title", "author", "series"):
            if key in data:
                own[key] = own_words(data[key])
        for key, most in (("place", 100_000), ("year", 2999)):
            if key in data:
                value = data[key]
                own[key] = round(value, 2) if type(value) in {int, float} and 0 < value <= most else 0
        own = {key: value for key, value in own.items() if value}
        self._update(row["id"], {"own": json.dumps(own, ensure_ascii=False), "looked": 0, "touched": self._clock()})  # fmt: skip
        if self._index.locate(row) is not None:
            self._index.look_again(row["id"])
        else:  # Its folder is away. When it is back, the file is read again.
            self._update(row["id"], self._names({**dict(row), **own}))

    def judge(self, book: object, data: Mapping[str, Any]) -> None:
        """Change the reading status, the stars, the review and the days."""
        row = self.row(book)
        today = self.today().isoformat()
        changes: dict[str, Any] = {"touched": self._clock()}
        with self._database.transaction():
            if (status := data.get("status")) is not None:
                if status not in ("", *STATUSES):
                    raise Problem("This is not possible.")
                changes["status"] = status
                if status == "reading" and not row["started"]:
                    changes["started"] = today
                elif status == "finished" and row["status"] != "finished":
                    self._database.write("INSERT OR IGNORE INTO books_done VALUES (?, ?)", row["id"], today)
            if type(rating := data.get("rating")) is int and 0 <= rating <= 5:
                changes["rating"] = rating
            if isinstance(review := data.get("review"), str):
                changes["review"] = review.replace("\0", "").strip()[:MAX_REVIEW]
            if (started := data.get("started")) is not None:
                changes["started"] = self._day(started)
            if (finished := data.get("finished")) is not None:
                if not isinstance(finished, list) or len(finished) > 100:
                    raise Problem("This is not possible.")
                self._database.write("DELETE FROM books_done WHERE book = ?", row["id"])
                for day in {self._day(day) for day in finished} - {""}:
                    self._database.write("INSERT INTO books_done VALUES (?, ?)", row["id"], day)
            self._update(row["id"], changes)

    def _day(self, value: object) -> str:
        if value == "":
            return ""
        try:
            day = date.fromisoformat(str(value)[:10])
        except ValueError:
            raise Problem("Choose a day.") from None
        if not date(1900, 1, 1) <= day <= self.today():
            raise Problem("Choose a day that is not in the future.")
        return day.isoformat()

    def _update(self, book: int, columns: Mapping[str, Any]) -> None:
        names = ", ".join(f"{name} = ?" for name in columns)
        self._database.write(f"UPDATE books_items SET {names} WHERE id = ?", *columns.values(), book)  # noqa: S608 - fixed names  # fmt: skip

    def remove(self, books: Sequence[int]) -> int:
        """Delete books that Veil itself keeps. Those in the folders of a person are never touched."""
        own, removed = self.own_folder(), 0
        for book in books:
            row = self.row(book)
            if row["folder"] != own:
                raise Problem(t("“{name}” is in one of your folders. Veil never deletes anything there.", name=row["title"]))  # fmt: skip
            found = self._index.locate(row)
            if found is not None:
                found[0].unlink(missing_ok=True)
            removed += self._database.write("DELETE FROM books_items WHERE id = ?", row["id"])
        return removed

    def forget(self, book: object) -> None:
        """Take a book out of the list whose file is gone, with everything that belongs to it."""
        row = self.row(book)
        if not row["gone"]:
            raise Problem("The file of this book is still there.")
        self._database.write("DELETE FROM books_items WHERE id = ?", row["id"])

    # --- Finding ---

    def _where(self, choice: Choice) -> tuple[str, list[Any]]:
        condition, folders = self._index.here("s")
        found: list[Any] = [*folders]
        # Books that somebody read or keeps on a shelf also show where they are listed, when their file is away.
        where = f"({condition} OR s.gone = 1 AND s.touched > 0)" if choice.view in {"status", "shelf"} else condition  # fmt: skip
        if choice.view in _COLUMNS:
            where, found = f"{where} AND {_COLUMNS[choice.view]} = ?", [*found, choice.of]
        elif choice.view == "status":
            where, found = f"{where} AND s.status = ?", [*found, choice.of if choice.of != "none" else ""]
        elif choice.view == "shelf":
            where, found = f"{where} AND EXISTS (SELECT 1 FROM books_on o WHERE o.book = s.id AND o.shelf = ?)", [*found, number_in(choice.of)]  # noqa: S608 - fixed texts  # fmt: skip
        elif choice.view == "place":
            condition, more = in_place(choice.of, "s")
            where, found = f"{where} AND {condition}", [*found, *more]
        for word in plain(choice.search).split()[:MAX_WORDS]:
            where, found = f"{where} AND instr(s.search, ?) > 0", [*found, word]
        return where, found

    def books(self, choice: Choice, start: int = 0, limit: int = MAX_PAGE) -> tuple[list[dict[str, Any]], int]:  # fmt: skip
        """Return a part of the books, and how many there are."""
        where, values = self._where(choice)
        order, extra = SORTS.get(choice.sort, SORTS["title"]), []
        if choice.view == "shelf" and choice.sort == "own":
            order = "(SELECT o.position FROM books_on o WHERE o.book = s.id AND o.shelf = ?), s.id"
            extra = [number_in(choice.of)]
        total = self._database.read(f"SELECT COUNT(*) AS n FROM books_items s WHERE {where}", *values)[0]["n"]  # noqa: S608 - fixed texts  # fmt: skip
        rows = self._database.read(f"SELECT {_SHOWN} FROM books_items s WHERE {where} ORDER BY {order} LIMIT ? OFFSET ?", *values, *extra, min(max(limit, 1), MAX_PAGE), max(0, start))  # noqa: S608 - fixed texts  # fmt: skip
        return self._public(rows), total

    def describe(self, books: Sequence[int]) -> list[dict[str, Any]]:
        """Return these books in the same order, also those that cannot be opened at the moment."""
        found = {}
        for start in range(0, len(books), 500):
            part = books[start : start + 500]
            rows = self._database.read(f"SELECT {_SHOWN} FROM books_items s WHERE s.id IN ({','.join('?' * len(part))})", *part)  # noqa: S608 - question marks  # fmt: skip
            found.update({book["id"]: book for book in self._public(rows)})
        return [found[book] for book in books if book in found]

    def _public(self, rows: Sequence[Any]) -> list[dict[str, Any]]:
        here = set(self.folders())
        return [
            {
                "id": row["id"], "title": row["title"], "author": row["author"], "series": row["series"], "place": row["place"], "year": row["year"],
                "cover": row["cover"] > 0, "pages": row["pages"], "letters": row["letters"], "kind": shown_kind(row["relative"]), "text": is_text(book_kind(row["relative"])),
                "status": row["status"], "rating": row["rating"], "percent": row["percent"], "seconds": row["seconds"], "opened": row["opened"], "done": bool(row["done"]),
                "broken": t(row["broken"]) if row["broken"] else "", "away": bool(row["gone"]) or row["folder"] not in here, "version": int(row["modified"]),
            }
            for row in rows
        ]  # fmt: skip

    def going_on(self, limit: int = 12) -> list[dict[str, Any]]:
        """What somebody reads at the moment, the last one first."""
        where, folders = self._index.here("s")
        return self._public(self._database.read(f"SELECT {_SHOWN} FROM books_items s WHERE {where} AND s.status = 'reading' ORDER BY s.opened DESC, s.touched DESC LIMIT ?", *folders, limit))  # noqa: S608 - fixed texts  # fmt: skip

    def size(self) -> tuple[int, int]:
        """How many books there are, and how much room they take."""
        where, folders = self._index.here("s")
        row = self._database.read(f"SELECT COUNT(*) AS n, COALESCE(SUM(s.size), 0) AS size FROM books_items s WHERE {where}", *folders)[0]  # noqa: S608 - fixed texts  # fmt: skip
        return row["n"], row["size"]

    def groups(self, column: str, search: str = "", start: int = 0) -> tuple[list[dict[str, Any]], int]:
        """Return the authors or the series, with how many books each has, and a few of them for their covers."""
        key = _COLUMNS[column]
        where, values = self._where(Choice(search=search))
        where = f"{where} AND {key} <> ''"
        total = self._database.read(f"SELECT COUNT(DISTINCT {key}) AS n FROM books_items s WHERE {where}", *values)[0]["n"]  # noqa: S608 - fixed texts  # fmt: skip
        rows = self._database.read(
            f"SELECT {key} AS name, COUNT(*) AS books, SUM(EXISTS (SELECT 1 FROM books_done d WHERE d.book = s.id)) AS done, MAX(s.author) AS author"  # noqa: S608 - fixed texts
            f" FROM books_items s WHERE {where} GROUP BY {key} ORDER BY {key} COLLATE NOCASE LIMIT ? OFFSET ?", *values, MAX_PAGE, max(0, start),
        )  # fmt: skip
        return [{**dict(row), "covers": self.covers(Choice(column, row["name"], sort="series"))} for row in rows], total  # fmt: skip

    def covers(self, choice: Choice) -> list[dict[str, int]]:
        """Up to three covers of a group."""
        where, values = self._where(choice)
        order = SORTS.get(choice.sort, SORTS["title"])
        rows = self._database.read(f"SELECT s.id, s.modified FROM books_items s WHERE {where} AND s.cover > 0 AND s.gone = 0 ORDER BY {order} LIMIT 3", *values)  # noqa: S608 - fixed texts  # fmt: skip
        return [{"id": row["id"], "version": int(row["modified"])} for row in rows]

    def statuses(self) -> dict[str, int]:
        """How many books there are with each status."""
        condition, folders = self._index.here("s")
        rows = self._database.read(f"SELECT s.status, COUNT(*) AS n FROM books_items s WHERE ({condition} OR s.gone = 1 AND s.touched > 0) AND s.status <> '' GROUP BY s.status", *folders)  # noqa: S608 - fixed texts  # fmt: skip
        return {row["status"]: row["n"] for row in rows}
