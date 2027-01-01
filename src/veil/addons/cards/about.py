# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What Veil knows about this addon before somebody opens it."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

from veil.core.calendar_feeds import Feed
from veil.core.database import Migration
from veil.core.described import Described, Later, OwnFiles
from veil.core.i18n import N
from veil.core.measures import Measure
from veil.core.notifications.notes import Topic
from veil.core.sharing import Shareable

if TYPE_CHECKING:
    from veil.core.agent.tools import AgentTool
    from veil.core.contract import Addon

DAILY = "daily"  # The topic of the reminder, and its key.


def _tables() -> Sequence[Migration]:
    from veil.addons.cards.schema import MIGRATIONS

    return MIGRATIONS


def _tools() -> Sequence[AgentTool]:
    from veil.addons.cards.tools import TOOLS

    return TOOLS


class AboutCards(Described):
    migrations = Later(3, _tables)
    own_files = (OwnFiles("media", N("Pictures and sounds of cards")),)
    notifies = (
        Topic(
            DAILY,
            N("Daily reminder"),
            N(
                "How many cards wait and how long they take, on the days that you choose. If nothing waits, no one is disturbed."
            ),
            settings=("remind_at", "remind_days", "remind_least"),
        ),
    )
    calendar_feeds = (Feed("due", N("Cards that are due"), N("How many cards come back on each day.")),)
    tells_figures = True
    measures = (
        Measure("answers", N("Answers"), path="stats"),
        Measure("remembered", N("Remembered"), "%", 100, mean=True, path="stats"),
        Measure("time", N("Learning time"), "min", path="stats"),
    )
    can_search = True
    agent_tools = staticmethod(_tools)
    shares = (Shareable("deck", whole=True),)

    @classmethod
    def load(cls) -> type[Addon]:
        from veil.addons.cards.addon import CardsAddon

        return CardsAddon
