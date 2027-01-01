# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What Veil knows about this addon before somebody opens it."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

from veil.core.database import Migration
from veil.core.described import Described, Later
from veil.core.i18n import N
from veil.core.measures import Measure
from veil.core.notifications.notes import Topic

if TYPE_CHECKING:
    from veil.core.agent.tools import AgentTool
    from veil.core.contract import Addon

FRESH = "fresh"


def _tables() -> Sequence[Migration]:
    from veil.addons.feeds.schema import MIGRATIONS

    return MIGRATIONS


def _tools() -> Sequence[AgentTool]:
    from veil.addons.feeds.tools import TOOLS

    return TOOLS


class AboutFeeds(Described):
    migrations = Later(1, _tables)
    # Articles can be loaded again. Only those with a star go into a backup with their whole text.
    stays_here = {"feeds_texts": "item NOT IN (SELECT id FROM feeds_items WHERE starred > 0)"}  # noqa: RUF012
    notifies = (Topic(FRESH, N("New articles"), N("When Veil looked for them by itself and found some."), usual=False),)  # fmt: skip
    measures = (Measure("read", N("Articles read"), private=True, counted=True),)
    own_times = True
    can_search = True
    agent_tools = staticmethod(_tools)

    @classmethod
    def load(cls) -> type[Addon]:
        from veil.addons.feeds.addon import FeedsAddon

        return FeedsAddon
