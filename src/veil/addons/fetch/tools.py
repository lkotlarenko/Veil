# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What a model can do with downloads, if the person wants that."""

from __future__ import annotations

from typing import TYPE_CHECKING

from veil.addons.fetch.about import AboutFetch
from veil.addons.fetch.links import checked_link, checked_name
from veil.addons.fetch.store import Goal, NewItem, Store
from veil.core.agent.schema import fields, text
from veil.core.agent.tools import AgentTool, ToolAnswer
from veil.core.contract import Addon
from veil.core.i18n import N

if TYPE_CHECKING:
    from veil.addons.fetch.runner import Runner
    from veil.core.job import Job

MAX_FOUND = 50
TOOLS = (
    AgentTool("downloads", N("Look at the downloads"), "The newest downloads, and how far each one is.", fields()),
    AgentTool("add", N("Download a file"), "Put the address of a file on the list of downloads. It has to lead to the file itself.",
              fields("address", "name", address=text("Such as https://example.com/file.zip", 2000, minLength=8), name=text("What the file is called, with its ending.", 200, minLength=1)),
              changes=True, site="address"),
)  # fmt: skip


class FetchTools(AboutFetch, Addon):
    store: Store
    runner: Runner

    def tool_downloads(self, job: Job) -> str:
        items = list(reversed(self.store.items()))[:MAX_FOUND]
        return "\n".join(f"- {item.name}: {item.state}{', ' + str(item.size) + ' bytes' if item.size > 0 else ''}" for item in items) or "There are no downloads."  # fmt: skip

    def tool_add(self, job: Job, address: str, name: str) -> ToolAnswer:
        item = NewItem(checked_link(address), checked_name(name), -1, "", "")
        self.store.add(item.name, Goal(), [item], start=True, unpack=False, speed=0, connections=0)
        self.runner.wake()
        return ToolAnswer(f"{item.name} is on the list now. It loads by itself.", item.name, "")
