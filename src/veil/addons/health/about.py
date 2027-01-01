# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What Veil knows about this addon before somebody opens it."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

from veil.core.calendar_feeds import Feed
from veil.core.database import Migration
from veil.core.described import Described, Later
from veil.core.i18n import N
from veil.core.measures import Measure
from veil.core.notifications.notes import Topic
from veil.core.sharing import Shareable

if TYPE_CHECKING:
    from veil.core.agent.tools import AgentTool
    from veil.core.contract import Addon

DRINK, CHECK_IN, MILESTONE = "drink", "check-in", "milestone"


def _tables() -> Sequence[Migration]:
    from veil.addons.health.schema import MIGRATIONS

    return MIGRATIONS


def _tools() -> Sequence[AgentTool]:
    from veil.addons.health.tools import TOOLS

    return TOOLS


class AboutHealth(Described):
    migrations = Later(2, _tables)
    notifies = (
        Topic(DRINK, N("Time for some water"), N("Only between the two times that you choose, and only until you reached your goal of the day."), settings=("water_from", "water_until", "water_every"), outside=N("Health reminder")),
        Topic(CHECK_IN, N("How was your day?"), N("Once a day, if you did not write anything down yet."), settings=("check_in_at",), outside=N("Health reminder")),
        Topic(MILESTONE, N("A milestone"), N("When you stayed away from something for a week, a month and so on. What it is about is only shown inside of Veil."), outside=N("Health reminder")),
    )  # fmt: skip
    shares = (Shareable("habit", whole=True),)
    calendar_feeds = (
        Feed("milestones", N("Milestones"), N("When you will reach the next ones. The calendar does not say what they are about.")),
        Feed("water", N("Water goal"), N("The days on which you reached it.")),
        Feed("days", N("How your days were"), N("Sleep, mood and energy, as you wrote them down.")),
    )  # fmt: skip
    measures = (
        Measure("water", N("Water"), "l", digits=1, path="trends/water"),
        Measure("sleep", N("Sleep"), "h", 24, mean=True, digits=1, path="trends/sleep"),
        Measure("mood", N("Mood"), "", 5, mean=True, digits=1, path="trends/mood"),
        Measure("energy", N("Energy"), "", 5, mean=True, digits=1, path="trends/energy"),
    )
    tells_figures = True
    can_search = True
    agent_tools = staticmethod(_tools)
    private = True

    @classmethod
    def load(cls) -> type[Addon]:
        from veil.addons.health.addon import HealthAddon

        return HealthAddon
