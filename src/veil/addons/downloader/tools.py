# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What a model can do with videos on the web, if the person wants that."""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from veil.addons.downloader.about import AboutDownloader
from veil.core.agent.schema import fields, text
from veil.core.agent.tools import AgentTool
from veil.core.contract import Addon
from veil.core.i18n import N

if TYPE_CHECKING:
    from veil.core.job import Job

TOOLS = (
    AgentTool("add", N("Save a video or its sound"), "Save the video on a page, or only its sound. It loads in the background, and the finished file waits in the list of tasks."
              " Only for pages that the person named, and that they may save.",
              fields("address", address=text("The address of the page with the video.", 2000, minLength=8), title=text("What it is called, if you know it.", 200),
                     sound={"type": "boolean", "description": "Only the sound, as M4A."}),
              changes=True, site="address"),
)  # fmt: skip


class DownloaderTools(AboutDownloader, Addon):
    if TYPE_CHECKING:

        def order(self, data: Mapping[str, Any]) -> dict[str, Any]: ...

    def tool_add(self, job: Job, address: str, title: str = "", sound: bool = False) -> str:
        made = self.order({"url": address, "title": title, "sound": "m4a" if sound else "", "cover": sound})  # fmt: skip
        return f"{made['title']}: this has begun. The person sees it in the list of tasks."
