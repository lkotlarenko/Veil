# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What a model can do with scanned documents, if the person wants that. It only reads them."""

from __future__ import annotations

from typing import TYPE_CHECKING

from veil.addons.scan.about import AboutScan
from veil.addons.scan.store import ScanStore
from veil.addons.scan.texts import PageTexts
from veil.core.agent.schema import fields, text, whole
from veil.core.agent.tools import AgentTool, ToolAnswer
from veil.core.contract import Addon
from veil.core.finding import Query
from veil.core.i18n import N

if TYPE_CHECKING:
    from veil.core.job import Job

MAX_FOUND = 30
MAX_WORDS = 15_000
TOOLS = (
    AgentTool("find", N("Look for scanned documents"), "Find scanned documents by words in their name or in the text that was recognised on their pages. Without words, the newest ones.",
              fields(words=text("One to five words.", 200))),
    AgentTool("read", N("Read a scanned document"), "The recognised text of a document, page by page. Pages whose text was not recognised yet are missing.",
              fields("id", id=whole("The number of the document.", 1), start=whole("After which page to go on, as told by the part before."))),
)  # fmt: skip


class ScanTools(AboutScan, Addon):
    store: ScanStore
    texts: PageTexts

    def tool_find(self, job: Job, words: str = "") -> str:
        named = [f"- id {one['id']}: {one['name']}, pages: {one['pages']}" for one in self.store.documents(words)[:MAX_FOUND]]  # fmt: skip
        inside = self.texts.find(Query.of(words))
        found = [f"- id {one.path.split('/')[1]}: {one.title}. {one.text}" for one in inside]
        return "\n".join([*named, *found]) or "Nothing was found."

    def tool_read(self, job: Job, id: int, start: int = 0) -> ToolAnswer:
        name, size = self.store.document(id)["name"], 0
        parts: list[str] = []
        answer = self.texts.texts(id, start)
        for page in answer["pages"]:
            room = MAX_WORDS - size
            if parts and len(page["text"]) > room:
                answer["next"] = page["number"] - 1
                break
            cut = "\n[The rest of this page is too long.]" if len(page["text"]) > room else ""
            parts.append(f"Page {page['number']}:\n{page['text'][:room]}{cut}")
            size += len(page["text"])
        more = f"\n\n[Go on with start = {answer['next']}.]" if answer["next"] is not None else ""
        return ToolAnswer("\n\n".join(parts) + more or "No text was recognised yet. The person can do this in Scan with “Extract text”.", name, f"document/{id}")  # fmt: skip
