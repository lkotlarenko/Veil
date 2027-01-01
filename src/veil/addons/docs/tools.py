# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What a model can do with documents, if the person wants that. It reads and writes them as Markdown."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from veil.addons.docs.about import AboutDocs
from veil.addons.docs.given import as_markdown, merged
from veil.addons.docs.store import MAX_TITLE, DocumentStore
from veil.core.agent.schema import fields, text, whole
from veil.core.agent.tools import AgentTool, ToolAnswer
from veil.core.contract import Addon
from veil.core.i18n import N, t

if TYPE_CHECKING:
    from veil.core.job import Job

MAX_FOUND = 20
MAX_WORDS = 200_000
PART = 15_000
_TITLE, _TEXT = text("The title.", MAX_TITLE), text("The text, as Markdown.", MAX_WORDS)
_ID = whole("The number of the document.", 1)
TOOLS = (
    AgentTool("find", N("Look for documents"), "Find documents by words in them. Without words, the newest ones.", fields(words=text("One to five words.", 200))),
    AgentTool("read", N("Read a document"), "Read a document as Markdown, with its version, which change needs. Long ones come in parts.",
              fields("id", id=_ID, start=whole("Where to go on, as told by the part before. 0 is the beginning."))),
    AgentTool("create", N("Write a new document"), "Make a new document out of Markdown.", fields("title", "text", title=_TITLE, text=_TEXT), changes=True),
    AgentTool("add", N("Add to a document"), "Add text at the end of a document.", fields("id", "text", id=_ID, text=_TEXT), changes=True),
    AgentTool("change", N("Change a document"), "Replace the whole text of a document. Read all of it first, and keep what should stay. The old version can be brought back.",
              fields("id", "version", "text", id=_ID, version=whole("The version that read told."), title=_TITLE, text=_TEXT), changes=True),
)  # fmt: skip


class DocumentTools(AboutDocs, Addon):
    documents: DocumentStore

    def tool_find(self, job: Job, words: str = "") -> str:
        rows = self.documents.find(words, "", 0, MAX_FOUND)["items"]
        return "\n".join(f"- id {row['id']}: {row['title'] or '(no title)'}: {row['excerpt']}" for row in rows if row["type"] == "document") or "No documents were found."  # fmt: skip

    def tool_read(self, job: Job, id: int, start: int = 0) -> ToolAnswer:
        document = self.documents.get(id)
        words = as_markdown(document["blocks"])
        end = start + PART
        more = f"\n\n[This is only a part. Go on with start = {end}.]" if end < len(words) else ""
        return ToolAnswer(f"id {id}, version {document['version']}\nTitle: {document['title']}\n\n{words[start:end]}{more}", document["title"], f"document/{id}")  # fmt: skip

    def _saved(self, document: dict[str, Any]) -> ToolAnswer:
        return ToolAnswer(f"Saved as the document with the id {document['id']}, version {document['version']}.", document["title"] or t("Document"), f"document/{document['id']}")  # fmt: skip

    def tool_create(self, job: Job, title: str, text: str) -> ToolAnswer:
        return self._saved(self.documents.save({"title": title, "blocks": merged([], text)}))

    def tool_add(self, job: Job, id: int, text: str) -> ToolAnswer:
        document = self.documents.get(id)
        return self._saved(self.documents.save({"id": id, "version": document["version"], "blocks": [*document["blocks"], *merged([], text)]}))  # fmt: skip

    def tool_change(self, job: Job, id: int, version: int, text: str, title: str | None = None) -> ToolAnswer:
        document = self.documents.get(id)
        changes = {"id": id, "version": version, "blocks": merged(document["blocks"], text)}
        return self._saved(self.documents.save({**changes, **({} if title is None else {"title": title})}))
