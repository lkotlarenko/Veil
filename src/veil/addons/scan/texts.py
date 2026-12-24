# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The text of pages: read by a task, kept with its places, and turned into cards.

A text remembers which version of its page was read. When the page is changed, its text is still there, but out of date.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from collections.abc import Callable, Sequence
from typing import Any

from veil.addons.scan.store import ScanStore
from veil.core.database import Database, Migration
from veil.core.errors import Problem
from veil.core.finding import Found, Query, plain
from veil.core.jobs import Job
from veil.core.learning import MAX_TEXT as MAX_SIDE
from veil.core.learning import StudyCard
from veil.core.recognition import PageText, TextReader, Unreadable
from veil.core.workers import WorkerPool

TEXTS: Migration = (
    "CREATE TABLE scan_texts (page INTEGER PRIMARY KEY, version INTEGER NOT NULL, languages TEXT NOT NULL, width INTEGER NOT NULL,"
    " height INTEGER NOT NULL, text TEXT NOT NULL, search TEXT NOT NULL, lines TEXT NOT NULL, size INTEGER NOT NULL, made REAL NOT NULL)",
    "CREATE TABLE scan_languages (id TEXT PRIMARY KEY, place INTEGER NOT NULL)",
)
MAX_TOTAL = 500 * 1024**2  # Of all texts with their places.
MAX_ANSWER = 1_000_000  # Characters of one answer. Pages ask for the rest.
MAX_CARDS = 1000
MAX_FRONT = 500
_MARKS = re.compile(r"([\\`*_{}\[\]<>()#+\-.!|~$^=:&])")
_PAIR = re.compile(r"\s*(?:=|\t| [-\u2013\u2014] )\s*")


class PageTexts:
    """All methods may be called by any thread."""

    def __init__(self, database: Database, store: ScanStore, changed: Callable[[], None]) -> None:
        self._database, self._store, self._changed = database, store, changed

    # --- Languages ---

    def chosen(self) -> list[str]:
        """The languages of the last time."""
        return [row["id"] for row in self._database.read("SELECT id FROM scan_languages ORDER BY place")]

    def remember(self, languages: Sequence[str]) -> None:
        with self._database.transaction():
            self._database.write("DELETE FROM scan_languages")
            for place, language in enumerate(languages):
                self._database.write("INSERT INTO scan_languages (id, place) VALUES (?, ?)", language, place)

    # --- Texts ---

    def states(self, document: int) -> dict[int, dict[str, Any]]:
        """Say for each page with a text when it was read, and whether it is ``ready`` or ``old``."""
        rows = self._database.read(
            "SELECT t.page, t.made, t.version = p.version AS fresh FROM scan_texts t JOIN scan_pages p ON p.id = t.page"
            " WHERE p.document = ?", document,
        )  # fmt: skip
        return {
            row["page"]: {"text": "ready" if row["fresh"] else "old", "read": row["made"]} for row in rows
        }

    def keep(self, page: int, version: int, languages: Sequence[str], found: PageText) -> None:
        """Keep the text of a page, unless the page was deleted meanwhile."""
        lines = json.dumps(found.lines, ensure_ascii=False, separators=(",", ":"))
        search = plain(" ".join(found.text.split()))
        size = sum(len(part.encode()) for part in (lines, found.text, search))
        with self._database.transaction():
            used = self._database.read(
                "SELECT COALESCE(SUM(size), 0) AS used FROM scan_texts WHERE page != ?", page
            )
            if used[0]["used"] + size > MAX_TOTAL:
                raise Problem("There is no room for more text. Delete documents that you do not need.", status=507)  # fmt: skip
            self._database.write(
                "INSERT OR REPLACE INTO scan_texts (page, version, languages, width, height, text, search, lines, size, made)"
                " SELECT id, ?, ?, ?, ?, ?, ?, ?, ?, ? FROM scan_pages WHERE id = ?",
                version, json.dumps(list(languages)), found.width, found.height, found.text, search, lines, size, time.time(), page,
            )  # fmt: skip
        self._changed()

    def texts(self, document: int, start: int = 0) -> dict[str, Any]:
        """Return the texts of a document from one page on, as many as fit in an answer."""
        self._store.document(document)
        rows = self._database.read(
            "SELECT p.id, t.version = p.version AS fresh, LENGTH(t.text) AS length FROM scan_pages p"
            " LEFT JOIN scan_texts t ON t.page = p.id WHERE p.document = ? ORDER BY p.place, p.id", document,
        )  # fmt: skip
        pages: list[dict[str, Any]] = []
        size = 0
        for number, row in enumerate(rows, 1):
            if number <= start or row["length"] is None:
                continue
            size += row["length"]
            if pages and size > MAX_ANSWER:
                return {"pages": pages, "next": number - 1}
            found = self._database.read("SELECT text FROM scan_texts WHERE page = ?", row["id"])
            if found:
                pages.append({"id": row["id"], "number": number, "old": not row["fresh"], "text": found[0]["text"]})  # fmt: skip
        return {"pages": pages, "next": None}

    def find(self, query: Query) -> list[Found]:
        """Return pages with all words in their text, the newest documents first."""
        words = [plain(word) for word in query.words]
        if not words:
            return []
        rows = self._database.read(
            "SELECT d.id, d.name, t.page, t.text, (SELECT COUNT(*) FROM scan_pages o WHERE o.document = p.document"
            " AND (o.place, o.id) <= (p.place, p.id)) AS number FROM scan_texts t JOIN scan_pages p ON p.id = t.page"
            " JOIN scan_documents d ON d.id = p.document"
            " WHERE NOT EXISTS (SELECT 1 FROM json_each(?) AS word WHERE INSTR(t.search, word.value) = 0)"
            " ORDER BY d.changed DESC, d.id DESC, number LIMIT ?", json.dumps(words), query.limit,
        )  # fmt: skip
        return [
            Found(row["name"], f"document/{row['id']}/{row['page']}", f"Page {row['number']}: {_near(row['text'], words)}")
            for row in rows
        ]  # fmt: skip

    def words(self, page: int) -> dict[str, Any]:
        """Return where each word stands on a page, for a text that is not out of date."""
        rows = self._database.read(
            "SELECT t.width, t.height, t.lines FROM scan_texts t JOIN scan_pages p ON p.id = t.page AND p.version = t.version"
            " WHERE p.id = ?", page,
        )  # fmt: skip
        if not rows:
            raise Problem("This page has no text yet.", status=404)
        return {"width": rows[0]["width"], "height": rows[0]["height"], "lines": json.loads(rows[0]["lines"])}

    # --- The task ---

    def wanted(self, document: int, pages: object) -> list[int]:
        """Return the pages to read, in their order. Without a choice, all of them."""
        known = [page["id"] for page in self._store.pages(document)]
        if pages is None:
            chosen = known
        elif isinstance(pages, list) and all(type(page) is int for page in pages):
            chosen = [page for page in known if page in set(pages)]
        else:
            raise Problem("Veil could not read this request.")
        if not chosen:
            raise Problem("Choose at least one page.")
        return chosen

    def read(self, job: Job, pages: Sequence[int], languages: Sequence[str], reader: TextReader, pictures: WorkerPool) -> dict[str, Any]:  # fmt: skip
        """Read one page after another. A page that does not work does not stop the others."""
        done, empty, failed = 0, 0, 0
        with reader.open(job, pictures, languages) as reading:
            for at, page in enumerate(pages):
                job.check()
                job.progress(done=at, total=len(pages), current=f"Page {at + 1} of {len(pages)}")
                try:
                    version = self._store.page(page)["version"]
                    found = reading.read(self._store.file(page, "page"))
                except Unreadable:
                    failed += 1
                    continue
                except Problem as exc:
                    if exc.status != 404:
                        raise
                    continue  # Somebody deleted this page meanwhile.
                self.keep(page, version, languages, found)
                done, empty = done + 1, empty + (not found.text)
        job.progress(done=len(pages), total=len(pages), current="")
        if failed and not done:
            raise Problem("The text of these pages could not be read.")
        return {"done": done, "empty": empty, "failed": failed}

    # --- Cards ---

    def cards(self, document: int, *, pairs: bool) -> list[StudyCard]:
        """Make one card of each page, or one of each line with a question and an answer."""
        name = self._store.document(document)["name"]
        rows = self._database.read(
            "SELECT p.id, t.text FROM scan_pages p LEFT JOIN scan_texts t ON t.page = p.id WHERE p.document = ?"
            " ORDER BY p.place, p.id", document,
        )  # fmt: skip
        cards: dict[str, StudyCard] = {}
        for number, row in enumerate(rows, 1):
            text = row["text"] or ""
            if not pairs:
                if text.strip():
                    front = f"{_literal(name)}, page {number}"
                    cards[f"page{row['id']}"] = StudyCard(f"page{row['id']}", front, _literal(text)[:MAX_SIDE].rstrip("\\"), ("scan",))  # fmt: skip
                continue
            for line in text.splitlines():
                front, *rest = _PAIR.split(line.strip(), maxsplit=1)
                if rest and front and rest[0] and len(front) <= MAX_FRONT:
                    key = f"page{row['id']}.{hashlib.sha256(front.encode()).hexdigest()[:16]}"
                    cards[key] = StudyCard(key, _literal(front), _literal(rest[0])[:MAX_SIDE].rstrip("\\"), ("scan",))  # fmt: skip
        if not cards:
            raise Problem("No line has a question and an answer, such as “word = meaning”." if pairs else "There is no text yet.")  # fmt: skip
        if len(cards) > MAX_CARDS:
            raise Problem(f"This would be more than {MAX_CARDS:,} cards. Use a smaller document.")
        return list(cards.values())


def _near(text: str, words: Sequence[str]) -> str:
    """Return the line with most of these words, so that people see why a page was found."""
    lines = [line.strip() for line in text.splitlines()]
    return max(lines, key=lambda line: sum(word in plain(line) for word in words), default="")


def _literal(text: str) -> str:
    """Write text so that a card shows it as it is, and nothing in it becomes a picture, a link or a heading."""
    return re.sub(r"(?<!\n)\n(?!\n)", "  \n", _MARKS.sub(r"\\\1", text))
