# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
# ruff: noqa: S608 - only fixed texts and question marks are put into SQL
"""The library: works, their chapters, and what the reader did with them."""

from __future__ import annotations

import json
import time
import zlib
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from veil.addons.folio.names import reading_order
from veil.addons.folio.schema import (
    MAX_ABOUT,
    MAX_LIST,
    MAX_MARKS,
    MAX_NAME,
    MAX_NOTE,
    MAX_NOTES,
    MAX_SHELVES,
    MAX_TITLE,
    MAX_VISITED,
    MAX_WORK_CHAPTERS,
    MAX_WORKS,
    MODES,
    STATUSES,
)
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.naming import natural

MAX_WORDS = 10
SORTS = {
    "title": "w.sort, w.id",
    "read": "w.opened DESC, w.sort, w.id",
    "updated": "w.changed DESC, w.sort, w.id",
    "added": "w.added DESC, w.id DESC",
}
_LIVE = "SELECT 1 FROM folio_chapters c WHERE c.work = w.id AND c.gone = 0"
# Works from the internet stay in the library even if they have no chapters yet.
_SHOWN = f"w.kept = 1 AND (w.origin NOT IN ('folder', 'own') OR EXISTS ({_LIVE}))"
_WITH_WORK = (
    "SELECT c.*, (SELECT f.kind FROM folio_files f WHERE f.id = c.file) AS file_kind, w.origin, w.key AS work_key, w.title AS work_title, w.mode, w.chosen_mode, w.kept"
    " FROM folio_chapters c JOIN folio_works w ON w.id = c.work"
)


_FROM_SOURCE = ("title", "number", "volume", "language", "team", "published", "link", "locked", "extra")


@dataclass(frozen=True)
class Chapter:
    """A chapter as a source describes it. ``extra`` is only for the source itself."""

    key: str
    title: str = ""
    number: float | None = None
    volume: float | None = None
    language: str = ""
    team: str = ""
    published: float = 0.0
    link: str = ""
    locked: bool = False
    pages: int = 0
    extra: str = ""


def marks(values: Sequence[object]) -> str:
    return ",".join("?" * len(values))


class Library:
    def __init__(self, database: Database, clock: Callable[[], float] = time.time) -> None:
        self._database = database
        self._clock = clock

    # --- Works, as sources write them ---

    def work(self, origin: str, key: str, title: str, now: float | None = None, *, kept: bool = True) -> int:
        """Return the id of a work, and make it if it is new. If not ``kept``, it is only remembered for a while."""
        rows = self._database.read("SELECT id FROM folio_works WHERE origin = ? AND key = ?", origin, key)
        if rows:
            return int(rows[0]["id"])
        if self._database.read("SELECT COUNT(*) AS n FROM folio_works")[0]["n"] >= MAX_WORKS:
            raise Problem(f"Folio can hold up to {MAX_WORKS:,} works.")
        title = title.strip()[:MAX_TITLE] or "Untitled"
        self._database.write(
            "INSERT INTO folio_works (origin, key, title, sort, search, added, kept) VALUES (?, ?, ?, ?, ?, ?, ?)",
            origin, key, title, natural(title), title.casefold(), now or self._clock(), kept,
        )  # fmt: skip
        return self.work(origin, key, title)

    def describe(self, work: int, details: Mapping[str, Any]) -> None:
        """Take over what a source knows about a work. What is missing stays as it is."""
        row = self.row(work)
        title = str(details.get("title") or row["title"]).strip()[:MAX_TITLE] or row["title"]
        people = [str(name)[:200] for name in details.get("people") or json.loads(row["people"])][:50]
        tags = [str(tag)[:100] for tag in details.get("tags") or json.loads(row["tags"])][:200]
        mode = details.get("mode") if details.get("mode") in MODES else row["mode"]
        search = "\n".join((title, *people, *tags)).casefold()
        values = [
            details[name] if details.get(name) else row[name]
            for name in ("state", "rating", "link", "cover", "extra")
        ]
        self._database.write(
            "UPDATE folio_works SET title = ?, sort = ?, search = ?, people = ?, tags = ?, mode = ?, about = ?,"
            " state = ?, rating = ?, link = ?, cover = ?, extra = ?, checked = ? WHERE id = ?",
            title, natural(title), search, json.dumps(people), json.dumps(tags), mode,
            str(details.get("about") or row["about"])[:MAX_ABOUT], *values, self._clock(), work,
        )  # fmt: skip

    def update_chapters(self, work: int, chapters: Sequence[Chapter], *, ordered: bool) -> int:
        """Take over the chapters that a source has now. Return how many are new.

        ``ordered`` means that they are in the order for reading. Downloaded chapters stay, even if the
        source does not have them any more.
        """
        now = self._clock()
        chapters = list({chapter.key: chapter for chapter in chapters}.values())[:MAX_WORK_CHAPTERS]
        known = {
            row["key"]: row
            for row in self._database.read("SELECT * FROM folio_chapters WHERE work = ?", work)
        }
        if not chapters:
            return 0  # Mostly the source has a problem. What is known stays.
        fresh = 0
        with self._database.transaction():
            for place, chapter in enumerate(chapters):
                row = known.pop(chapter.key, None)
                values = (
                    chapter.title[:MAX_TITLE], chapter.number, chapter.volume, chapter.language[:20], chapter.team[:200],
                    chapter.published, chapter.link, chapter.locked, chapter.extra,
                )  # fmt: skip
                if row is None:
                    fresh += 1
                    self._database.write(
                        "INSERT INTO folio_chapters (work, key, kind, known, title, number, volume, language, team,"
                        " published, link, locked, extra, pages, place, added)"
                        " VALUES (?, ?, 'online', 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        work, chapter.key, *values, chapter.pages, place, now,
                    )  # fmt: skip
                    continue
                before = tuple(row[name] for name in _FROM_SOURCE)
                if before != values or row["gone"] or (ordered and row["place"] != place):
                    self._database.write(
                        f"UPDATE folio_chapters SET {', '.join(f'{name} = ?' for name in _FROM_SOURCE)}, gone = 0,"
                        " place = ? WHERE id = ?",
                        *values, place, row["id"],
                    )  # fmt: skip
            for row in known.values():
                if not row["file"] and not row["gone"]:
                    self.leave(row["id"])
            if fresh:
                self._database.write("UPDATE folio_works SET changed = ? WHERE id = ?", now, work)
        if not ordered:
            self.put_in_order(work)
        return fresh

    def keep(self, work: int, kept: bool) -> None:
        """Put a work into the library, or take it out. What was read is remembered for a while."""
        self.row(work)
        self._database.write(
            "UPDATE folio_works SET added = CASE WHEN kept THEN added ELSE ? END, kept = ? WHERE id = ?",
            self._clock(), kept, work,
        )  # fmt: skip

    def forget_visited(self, most: int = MAX_VISITED) -> None:
        """Forget what somebody only looked at, the oldest first. Downloads and bookmarks keep their work."""
        self._database.write(
            "DELETE FROM folio_works WHERE id IN (SELECT w.id FROM folio_works w WHERE w.kept = 0 AND w.notes = ''"
            " AND NOT EXISTS (SELECT 1 FROM folio_chapters c WHERE c.work = w.id AND (c.file <> '' OR c.id IN"
            " (SELECT chapter FROM folio_marks))) ORDER BY MAX(w.opened, w.checked, w.added) DESC LIMIT -1 OFFSET ?)",
            most,
        )

    def put_in_order(self, work: int) -> None:
        rows = self._database.read(
            "SELECT id, volume, number, key, place FROM folio_chapters WHERE work = ? AND gone = 0", work
        )
        order = reading_order([(row["volume"], row["number"], row["key"]) for row in rows])
        with self._database.transaction():
            for place, at in enumerate(order):
                if rows[at]["place"] != place:
                    self._database.write(
                        "UPDATE folio_chapters SET place = ? WHERE id = ?", place, rows[at]["id"]
                    )

    def leave(self, chapter: int) -> None:
        """A chapter is no longer there. Remember it only if the reader did something with it."""
        used = "page > 0 OR read OR opened > 0 OR id IN (SELECT chapter FROM folio_marks)"
        if not self._database.write(
            f"UPDATE folio_chapters SET gone = 1, file = '' WHERE id = ? AND ({used})",
            chapter,
        ):
            self._database.write("DELETE FROM folio_chapters WHERE id = ?", chapter)

    def tidy(self) -> None:
        """Forget works without chapters, unless the user keeps them or wrote something about them."""
        self._database.write(
            "DELETE FROM folio_works WHERE origin IN ('folder', 'own') AND notes = '' AND status = ''"
            " AND id NOT IN (SELECT work FROM folio_chapters) AND id NOT IN (SELECT work FROM folio_shelved)"
        )

    # --- Finding ---

    def row(self, work: int) -> Any:
        rows = self._database.read("SELECT * FROM folio_works WHERE id = ?", work)
        if not rows:
            raise Problem("This is no longer in the library.", status=404)
        return rows[0]

    def find(self, *, search: str = "", status: str = "", shelf: int = 0, unread: bool = False,
             sort: str = "title", start: int = 0, limit: int = MAX_LIST) -> dict[str, Any]:  # fmt: skip
        where, values = [_SHOWN], list[Any]()
        for word in search.casefold().split()[:MAX_WORDS]:
            where.append("instr(w.search, ?) > 0")
            values.append(word)
        if status in STATUSES:
            where.append("w.status = ?")
            values.append(status)
        if shelf:
            where.append("w.id IN (SELECT work FROM folio_shelved WHERE shelf = ?)")
            values.append(shelf)
        if unread:
            where.append(f"EXISTS ({_LIVE} AND c.read = 0)")
        rule = " AND ".join(where)
        total = self._database.read(f"SELECT COUNT(*) AS n FROM folio_works w WHERE {rule}", *values)[0]["n"]
        rows = self._database.read(
            f"SELECT w.* FROM folio_works w WHERE {rule} ORDER BY {SORTS.get(sort, SORTS['title'])} LIMIT ? OFFSET ?",
            *values, max(1, min(limit, MAX_LIST)), max(0, start),
        )  # fmt: skip
        return {"items": self.public(rows), "total": total}

    def public(self, rows: Sequence[Any]) -> list[dict[str, Any]]:
        """Describe works for a list, with how much of them is unread."""
        counts = {
            row["work"]: row
            for row in self._database.read(
                "SELECT work, COUNT(*) AS chapters, SUM(read = 0) AS unread, MAX(modified) AS modified"
                f" FROM folio_chapters WHERE gone = 0 AND work IN ({marks(rows)}) GROUP BY work",
                *(row["id"] for row in rows),
            )
        }  # fmt: skip
        items = []
        for row in rows:
            count = counts.get(row["id"])
            version = int(count["modified"] if count else 0)
            items.append({
                "id": row["id"], "title": row["title"], "people": json.loads(row["people"])[:3],
                "status": row["status"], "chapters": count["chapters"] if count else 0,
                "unread": count["unread"] if count else 0, "origin": row["origin"], "kept": bool(row["kept"]),
                "cover": f"/api/addons/folio/cover/{row['id']}?v={version}-{hash_of(row['cover'])}",
            })  # fmt: skip
        return items

    def counts(self) -> dict[str, Any]:
        rows = self._database.read(
            f"SELECT w.status, COUNT(*) AS n FROM folio_works w WHERE {_SHOWN} GROUP BY 1"
        )
        shelves = self._database.read(
            "SELECT s.id, s.name, (SELECT COUNT(*) FROM folio_shelved h JOIN folio_works w ON w.id = h.work"
            f" WHERE h.shelf = s.id AND {_SHOWN}) AS works FROM folio_shelves s ORDER BY s.place, s.id"
        )
        return {
            "total": sum(row["n"] for row in rows),
            "online": self._database.read(
                "SELECT COUNT(*) AS n FROM folio_works WHERE kept = 1 AND origin NOT IN ('folder', 'own')"
            )[0]["n"],
            "statuses": {row["status"]: row["n"] for row in rows if row["status"]},
            "shelves": [dict(row) for row in shelves],
        }

    # --- Going on ---

    def next_chapter(self, work: int) -> Any | None:
        """Return the chapter to go on with: the last one if it is unfinished, or the one after it."""
        last = self._database.read(
            "SELECT * FROM folio_chapters WHERE work = ? AND gone = 0 AND opened > 0 ORDER BY opened DESC LIMIT 1",
            work,
        )
        if last and not last[0]["read"]:
            return last[0]
        after = last[0]["place"] if last else -1
        rows = self._database.read(
            "SELECT * FROM folio_chapters WHERE work = ? AND gone = 0 AND read = 0 AND place > ? ORDER BY place LIMIT 1",
            work, after,
        )  # fmt: skip
        return rows[0] if rows else None

    def unfinished(self, limit: int = 12) -> list[dict[str, Any]]:
        """Return the works that somebody is reading, the newest first."""
        found = []
        rows = self._database.read(
            f"SELECT w.* FROM folio_works w WHERE {_SHOWN} AND w.opened > 0 AND w.status NOT IN ('dropped', 'paused')"
            " ORDER BY w.opened DESC LIMIT ?",
            limit * 3,
        )
        for item in self.public(rows):
            chapter = self.next_chapter(item["id"])
            if chapter is not None:
                found.append({**item, "chapter": public_chapter(chapter)})
            if len(found) == limit:
                break
        return found

    # --- One work ---

    def show(self, work: int) -> dict[str, Any]:
        row = self.row(work)
        chapters = self._database.read(
            "SELECT * FROM folio_chapters WHERE work = ? AND gone = 0 ORDER BY place LIMIT ?",
            work,
            MAX_WORK_CHAPTERS,
        )
        go_on = self.next_chapter(work)
        return {
            **self.public([row])[0], "people": json.loads(row["people"]), "about": row["about"],
            "tags": json.loads(row["tags"]), "state": row["state"], "rating": row["rating"], "link": row["link"],
            "notes": row["notes"], "mode": row["chosen_mode"] or row["mode"], "checked": row["checked"],
            "shelves": [
                item["shelf"] for item in self._database.read("SELECT shelf FROM folio_shelved WHERE work = ?", work)
            ],
            "list": [public_chapter(chapter) for chapter in chapters],
            "next": go_on["id"] if go_on is not None else 0, "started": row["opened"] > 0,
        }  # fmt: skip

    def change(self, work: int, data: Mapping[str, Any]) -> None:
        """Change what the reader decides: status, notes, shelves, and how it is read."""
        self.row(work)
        with self._database.transaction():
            for name, allowed in (("status", ("", *STATUSES)), ("mode", ("", *MODES))):
                if name in data:
                    if data[name] not in allowed:
                        raise Problem("Veil could not read this request.")
                    column = "chosen_mode" if name == "mode" else name
                    self._database.write(
                        f"UPDATE folio_works SET {column} = ? WHERE id = ?", data[name], work
                    )
            if isinstance(data.get("notes"), str):
                self._database.write(
                    "UPDATE folio_works SET notes = ? WHERE id = ?", data["notes"][:MAX_NOTES], work
                )
            if isinstance(data.get("shelves"), list):
                self._database.write("DELETE FROM folio_shelved WHERE work = ?", work)
                for shelf in data["shelves"][:MAX_SHELVES]:
                    if type(shelf) is int:
                        self._database.write(
                            "INSERT OR IGNORE INTO folio_shelved SELECT id, ? FROM folio_shelves WHERE id = ?",
                            work,
                            shelf,
                        )

    # --- Reading ---

    def chapter(self, chapter: int) -> Any:
        rows = self._database.read(f"{_WITH_WORK} WHERE c.id = ? AND c.gone = 0", chapter)
        if not rows:
            raise Problem("This chapter is no longer there.", status=404)
        return rows[0]

    def first_chapter(self, work: int) -> Any | None:
        rows = self._database.read(
            f"{_WITH_WORK} WHERE c.work = ? AND c.gone = 0 AND (c.kind <> 'online' OR c.file <> '')"
            " ORDER BY c.place LIMIT 1",
            work,
        )
        return rows[0] if rows else None

    def neighbours(self, row: Any) -> dict[str, Any]:
        """Return the chapters before and after one."""
        found = {}
        for name, sign, order in (("previous", "<", "DESC"), ("next", ">", "ASC")):
            rows = self._database.read(
                f"SELECT * FROM folio_chapters WHERE work = ? AND gone = 0 AND place {sign} ? ORDER BY place {order} LIMIT 1",
                row["work"], row["place"],
            )  # fmt: skip
            found[name] = public_chapter(rows[0]) if rows else None
        return found

    def progress(self, chapter: int, page: int) -> dict[str, Any]:
        """Remember how far somebody is. All devices share this."""
        row = self.chapter(chapter)
        page = max(0, min(page, row["pages"] - 1 if row["pages"] else page))
        finished = bool(row["pages"]) and page >= row["pages"] - 1
        now = self._clock()
        with self._database.transaction():
            self._database.write(
                "UPDATE folio_chapters SET page = ?, opened = ?, read = MAX(read, ?) WHERE id = ?",
                page, now, finished, chapter,
            )  # fmt: skip
            self._database.write(
                "UPDATE folio_works SET opened = ?, status = CASE WHEN status IN ('', 'planned') THEN 'reading'"
                " ELSE status END WHERE id = ?",
                now, row["work"],
            )  # fmt: skip
        return {"page": page, "read": finished or bool(row["read"])}

    def mark_read(self, chapters: Sequence[int], read: bool) -> None:
        with self._database.transaction():
            for start in range(0, len(chapters), 500):
                part = chapters[start : start + 500]
                self._database.write(
                    f"UPDATE folio_chapters SET read = ?, page = 0 WHERE id IN ({marks(part)})", read, *part
                )

    def mark_all(self, work: int, read: bool) -> None:
        self._database.write(
            "UPDATE folio_chapters SET read = ?, page = 0 WHERE work = ? AND gone = 0",
            read,
            self.row(work)["id"],
        )

    def count_pages(self, chapter: int, pages: int) -> None:
        self._database.write("UPDATE folio_chapters SET pages = ? WHERE id = ?", pages, chapter)

    # --- Shelves ---

    def save_shelf(self, name: str, shelf: int = 0) -> int:
        name = " ".join(name.split())[:MAX_NAME]
        if not name:
            raise Problem("Give the shelf a name.")
        with self._database.transaction():
            rows = self._database.read("SELECT id, name FROM folio_shelves")
            if any(row["name"].casefold() == name.casefold() and row["id"] != shelf for row in rows):
                raise Problem("There is a shelf with this name already.")
            if shelf:
                if not self._database.write("UPDATE folio_shelves SET name = ? WHERE id = ?", name, shelf):
                    raise Problem("This shelf no longer exists.", status=404)
                return shelf
            if len(rows) >= MAX_SHELVES:
                raise Problem(f"Folio can hold up to {MAX_SHELVES} shelves.")
            self._database.write(
                "INSERT INTO folio_shelves (name, place) SELECT ?, COALESCE(MAX(place), 0) + 1 FROM folio_shelves",
                name,
            )
            return int(self._database.read("SELECT id FROM folio_shelves WHERE name = ?", name)[0]["id"])

    def remove_shelf(self, shelf: int) -> None:
        self._database.write("DELETE FROM folio_shelves WHERE id = ?", shelf)

    def order_shelves(self, shelves: Iterable[object]) -> None:
        with self._database.transaction():
            for place, shelf in enumerate(shelves):
                if type(shelf) is int:
                    self._database.write("UPDATE folio_shelves SET place = ? WHERE id = ?", place, shelf)

    # --- Bookmarks and history ---

    def mark(self, chapter: int, page: int, note: str | None) -> None:
        """Set a bookmark on a page, or change its note. Without a note text, it is removed."""
        if note is None:
            self._database.write("DELETE FROM folio_marks WHERE chapter = ? AND page = ?", chapter, page)
            return
        row = self.chapter(chapter)
        if page < 0 or (row["pages"] and page >= row["pages"]):
            raise Problem("This page does not exist.")
        if self._database.read("SELECT COUNT(*) AS n FROM folio_marks")[0]["n"] >= MAX_MARKS:
            raise Problem(f"Folio can hold up to {MAX_MARKS:,} bookmarks.")
        self._database.write(
            "INSERT INTO folio_marks (chapter, page, note, created) VALUES (?, ?, ?, ?)"
            " ON CONFLICT (chapter, page) DO UPDATE SET note = excluded.note",
            chapter, page, note.strip()[:MAX_NOTE], self._clock(),
        )  # fmt: skip

    def marks_of(self, chapter: int) -> list[dict[str, Any]]:
        rows = self._database.read(
            "SELECT page, note FROM folio_marks WHERE chapter = ? ORDER BY page", chapter
        )
        return [dict(row) for row in rows]

    def _with_work(self, tables: str, order: str, start: int) -> list[Any]:
        return self._database.read(
            "SELECT c.*, w.title AS work_title, w.cover, m.page AS mark, m.note, m.created AS marked"
            f" FROM {tables} JOIN folio_works w ON w.id = c.work WHERE c.gone = 0 AND {order} LIMIT ? OFFSET ?",
            MAX_LIST, max(0, start),
        )  # fmt: skip

    def all_marks(self, start: int = 0) -> list[dict[str, Any]]:
        rows = self._with_work(
            "folio_marks m JOIN folio_chapters c ON c.id = m.chapter", "1 ORDER BY m.created DESC", start
        )
        return [
            {**_entry(row), "mark": row["mark"], "note": row["note"], "created": row["marked"]}
            for row in rows
        ]

    def history(self, start: int = 0) -> list[dict[str, Any]]:
        rows = self._with_work(
            "folio_chapters c LEFT JOIN folio_marks m ON m.id = 0",
            "c.opened > 0 ORDER BY c.opened DESC",
            start,
        )
        return [_entry(row) for row in rows]

    def forget(self, chapters: Sequence[int] | None) -> None:
        """Remove chapters from the history, or all of them. How far they were read stays."""
        with self._database.transaction():
            if chapters is None:
                self._database.write("UPDATE folio_chapters SET opened = 0 WHERE opened > 0")
                self._database.write("UPDATE folio_works SET opened = 0 WHERE opened > 0")
                return
            for chapter in chapters:
                self._database.write("UPDATE folio_chapters SET opened = 0 WHERE id = ?", chapter)
                self._database.write(
                    "UPDATE folio_works SET opened = COALESCE((SELECT MAX(opened) FROM folio_chapters WHERE work ="
                    " folio_works.id), 0) WHERE id = (SELECT work FROM folio_chapters WHERE id = ?)",
                    chapter,
                )


def hash_of(text: str) -> int:
    """Return a short number that changes with the text, and is the same after a restart."""
    return zlib.crc32(text.encode())


def chapter_name(row: Any, *, short: bool = False) -> str:
    """Name a chapter for people. The same as chapterName in ui/parts.js."""
    parts = [
        f"{word} {row[name]:g}"
        for name, word in (("volume", "Volume"), ("number", "Chapter"))
        if row[name] is not None
    ]
    return " – ".join(filter(None, (", ".join(parts), row["title"]))) or ("" if short else "All pages")


def _entry(row: Any) -> dict[str, Any]:
    return {
        "chapter": public_chapter(row), "work": row["work"], "title": row["work_title"], "opened": row["opened"],
        "cover": f"/api/addons/folio/cover/{row['work']}?v={int(row['modified'])}-{hash_of(row['cover'])}",
    }  # fmt: skip


def public_chapter(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"], "work": row["work"], "title": row["title"], "number": row["number"], "volume": row["volume"],
        "language": row["language"], "team": row["team"], "published": row["published"], "locked": bool(row["locked"]),
        "pages": row["pages"], "page": row["page"], "read": bool(row["read"]), "problem": row["problem"],
        "opened": row["opened"], "online": row["kind"] == "online", "here": row["kind"] != "online" or bool(row["file"]),
    }  # fmt: skip
