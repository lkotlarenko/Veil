# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What Veil knows about this addon before somebody opens it."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

from veil.core.database import Migration
from veil.core.described import Described, Later
from veil.core.i18n import N
from veil.core.notifications.notes import Topic

if TYPE_CHECKING:
    from veil.core.agent.tools import AgentTool
    from veil.core.contract import Addon


TOPIC = Topic("saved", N("Finished downloads"), N("When a video or a song is saved, or could not be."))


def _tables() -> Sequence[Migration]:
    from veil.addons.downloader.choice import MIGRATIONS

    return MIGRATIONS


def _tools() -> Sequence[AgentTool]:
    from veil.addons.downloader.tools import TOOLS

    return TOOLS


class AboutDownloader(Described):
    loads_sounds = True
    migrations = Later(1, _tables)
    notifies = (TOPIC,)
    agent_tools = staticmethod(_tools)

    @classmethod
    def load(cls) -> type[Addon]:
        from veil.addons.downloader.addon import DownloaderAddon

        return DownloaderAddon
