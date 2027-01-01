# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What a model can read in books, if the person wants that. It never changes one."""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING, Any

from veil.addons.books.about import AboutBooks
from veil.addons.books.kinds import book_kind
from veil.addons.books.library import Choice, Library
from veil.addons.books.marks import Marks
from veil.addons.books.prepared import Reader, Ready
from veil.core.agent.schema import fields, text, whole
from veil.core.agent.tools import AgentTool, ToolAnswer
from veil.core.contract import Addon
from veil.core.errors import Problem
from veil.core.i18n import N
from veil.core.text.blocks import plain_text

if TYPE_CHECKING:
    from veil.core.job import Job

MAX_FOUND, MAX_HITS = 20, 15
PART = 12_000
AROUND = 200
_ID = whole("The number of the book.", 1)
TOOLS = (
    AgentTool("find", N("Look for books"), "Find books by title, author or series.", fields("words", words=text("One to five words.", 100))),
    AgentTool("contents", N("Look at the contents of a book"), "The chapters of a book, and in which section each begins.", fields("id", id=_ID)),
    AgentTool("read", N("Read in a book"), "Read a part of one section of a book.",
              fields("id", "section", id=_ID, section=whole("The number of the section. The first one is 0."), start=whole("Where to go on, as told by the part before."))),
    AgentTool("search_inside", N("Look for words in a book"), "Find the places in one book where these words are, one after the other.",
              fields("id", "words", id=_ID, words=text("The exact words.", 100, minLength=2))),
    AgentTool("passages", N("Look at marked passages"), "Passages and notes that the person marked in books.", fields(words=text("Words in them. Leave it out for the newest ones.", 100))),
)  # fmt: skip


class BookTools(AboutBooks, Addon):
    library: Library
    reader: Reader
    marks: Marks

    def tool_find(self, job: Job, words: str) -> str:
        found, _ = self.library.books(Choice(search=words), 0, MAX_FOUND)
        return "\n".join(f"- id {book['id']}: {book['title']}{' by ' + book['author'] if book['author'] else ''} ({book['kind']}, read to {book['percent']:g}%)" for book in found) or "No books were found."  # fmt: skip

    def _prepared(self, job: Job, book: int) -> tuple[Ready, Any]:
        path, row = self.library.locate(book)
        ready = self.reader.prepare(job, Path(path), book_kind(path.name), self.library.key(path, row))
        return ready, row

    @staticmethod
    def _words(ready: Ready, at: int) -> str:
        """The words of a section. In a PDF, a section is a page, and in a comic there are none."""
        content = json.loads(ready.section(at))
        if ready.listing["text"]:
            return plain_text(content)
        return "\n".join(str(line[4]) for line in content if isinstance(line, list) and len(line) > 4)

    def tool_contents(self, job: Job, id: int) -> ToolAnswer:
        ready, row = self._prepared(job, id)
        letters = ready.letters()
        lines = [f"{'  ' * min(int(level), 5)}- {title}: section {at}" for level, title, at, *_ in ready.listing["contents"][:500]]  # fmt: skip
        return ToolAnswer(f"“{row['title']}” has {len(letters)} sections, from 0 to {len(letters) - 1}, with {sum(letters)} characters in all.\n" + "\n".join(lines), row["title"], f"book/{id}")  # fmt: skip

    def tool_read(self, job: Job, id: int, section: int, start: int = 0) -> ToolAnswer:
        ready, row = self._prepared(job, id)
        words = self._words(ready, section)
        if not words.strip():
            raise Problem("There are no words in this section.")
        end = start + PART
        more = f"\n\n[Go on with start = {end} in the same section.]" if end < len(words) else ""
        return ToolAnswer(f"“{row['title']}”, section {section}:\n\n{words[start:end]}{more}", row["title"], f"book/{id}")  # fmt: skip

    def tool_search_inside(self, job: Job, id: int, words: str) -> ToolAnswer:
        ready, row = self._prepared(job, id)
        wanted, found = " ".join(words.casefold().split()), list[str]()
        for section, letters in enumerate(ready.letters()):
            job.check()
            if not letters:
                continue
            inside = " ".join(self._words(ready, section).split())
            at = inside.casefold().find(wanted)
            while at >= 0 and len(found) < MAX_HITS:
                found.append(
                    f"- section {section}: …{inside[max(0, at - AROUND) : at + len(wanted) + AROUND]}…"
                )
                at = inside.casefold().find(wanted, at + AROUND)
            if len(found) >= MAX_HITS:
                break
        return ToolAnswer("\n".join(found) or "These words are not in the book.", row["title"], f"book/{id}")

    def tool_passages(self, job: Job, words: str = "") -> str:
        marks, total = self.marks.all(words)
        lines = [f"- “{mark['quote']}”{' (note: ' + mark['note'] + ')' if mark['note'] else ''}, from “{mark['title']}” (book {mark['book']})" for mark in marks[:50]]  # fmt: skip
        return "\n".join(lines) + (f"\n{total - 50} more were left out." if total > 50 else "") or "No passages were found."  # fmt: skip
