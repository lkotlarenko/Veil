# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What a model can do with the feeds, if the person wants that."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from veil.addons.feeds.about import AboutFeeds
from veil.addons.feeds.store import Store, Which
from veil.core.agent.schema import fields, text, whole
from veil.core.agent.tools import AgentTool, ToolAnswer
from veil.core.contract import Addon
from veil.core.i18n import N
from veil.core.text.blocks import plain_text

if TYPE_CHECKING:
    from veil.core.job import Job

MAX_LISTED, MAX_TEXT = 30, 20_000
TOOLS = (
    AgentTool("unread", N("Look at new articles"), "The newest articles of the person's feeds that they did not read yet.", fields()),
    AgentTool("find", N("Look for articles"), "Find articles in the feeds by words.", fields("words", words=text("One to five words.", 200))),
    AgentTool("read", N("Read an article"), "The text of one article.", fields("id", id=whole("The number of the article.", 1))),
)  # fmt: skip


class FeedTools(AboutFeeds, Addon):
    store: Store

    def _told(self, which: Which) -> str:
        found = self.store.page(which, 0, MAX_LISTED)
        lines = [f"- {item['title']} ({item['source']}, {datetime.fromtimestamp(item['published']):%Y-%m-%d}, id {item['id']})" for item in found["items"]]  # fmt: skip
        more = f"\nThere are {found['total']} in total." if found["total"] > len(lines) else ""
        return "\n".join(lines) + more or "There are no such articles."

    def tool_unread(self, job: Job) -> str:
        return self._told(Which("unread"))

    def tool_find(self, job: Job, words: str) -> str:
        return self._told(Which(words=words))

    def tool_read(self, job: Job, id: int) -> ToolAnswer:
        row = self.store.row(id)
        blocks, _ = self.store.text(id)
        return ToolAnswer(f"{row['title']}\n{row['source']}, {row['link']}\n\n{plain_text(blocks)[:MAX_TEXT]}", row["title"], f"article/{id}")  # fmt: skip
