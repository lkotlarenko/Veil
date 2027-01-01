# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What a model can do with notes, if the person wants that."""

from __future__ import annotations

from typing import TYPE_CHECKING

from veil.addons.notes.about import AboutNotes
from veil.addons.notes.store import MAX_BODY, MAX_TITLE, NoteStore
from veil.core.agent.schema import fields, text, whole
from veil.core.agent.tools import AgentTool, ToolAnswer
from veil.core.contract import Addon
from veil.core.i18n import N, t

if TYPE_CHECKING:
    from veil.core.job import Job

MAX_FOUND = 20
_TITLE, _TEXT = text("The title.", MAX_TITLE), text("The text, as Markdown. A checklist item is a line like - [ ] Milk", MAX_BODY)  # fmt: skip
_ID = whole("The number of the note.", 1)
TOOLS = (
    AgentTool("find", N("Look for notes"), "Find notes by words in them. Without words, the newest ones.", fields(words=text("One to five words.", 200))),
    AgentTool("read", N("Read a note"), "Read a whole note, with its version, which change needs.", fields("id", id=_ID)),
    AgentTool("create", N("Write a new note"), "Make a new note.", fields("text", title=_TITLE, text=_TEXT), changes=True),
    AgentTool("add", N("Add to a note"), "Add text at the end of a note.", fields("id", "text", id=_ID, text=_TEXT), changes=True),
    AgentTool("change", N("Change a note"), "Replace the whole text of a note. Read it first, and keep what should stay.",
              fields("id", "version", "text", id=_ID, version=whole("The version that read told."), title=_TITLE, text=_TEXT), changes=True),
)  # fmt: skip


class NoteTools(AboutNotes, Addon):
    notes: NoteStore

    def tool_find(self, job: Job, words: str = "") -> str:
        rows = self.notes.find(words, "", "", 0, MAX_FOUND)["notes"]
        return "\n".join(f"- id {row['id']}: {row['title'] or '(no title)'}: {row['excerpt']}" for row in rows) or "No notes were found."  # fmt: skip

    def tool_read(self, job: Job, id: int) -> ToolAnswer:
        note = self.notes.get(id)
        return ToolAnswer(f"id {note['id']}, version {note['version']}\nTitle: {note['title']}\n\n{note['body']}", note["title"], f"note/{id}")  # fmt: skip

    def _saved(self, note: dict[str, object]) -> ToolAnswer:
        return ToolAnswer(f"Saved as the note with the id {note['id']}, version {note['version']}.", str(note["title"] or t("Note")), f"note/{note['id']}")  # fmt: skip

    def tool_create(self, job: Job, text: str, title: str = "") -> ToolAnswer:
        return self._saved(self.notes.save({"title": title, "body": text}))

    def tool_add(self, job: Job, id: int, text: str) -> ToolAnswer:
        note = self.notes.get(id)
        return self._saved(self.notes.save({"id": id, "version": note["version"], "body": f"{note['body'].rstrip()}\n\n{text}".strip()}))  # fmt: skip

    def tool_change(self, job: Job, id: int, version: int, text: str, title: str | None = None) -> ToolAnswer:
        return self._saved(self.notes.save({"id": id, "version": version, "body": text, **({} if title is None else {"title": title})}))  # fmt: skip
