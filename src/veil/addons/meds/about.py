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

DOSE, SUPPLY = "dose", "supply"
REFILLS = "refills"


def _tables() -> Sequence[Migration]:
    from veil.addons.meds.schema import MIGRATIONS

    return MIGRATIONS


def _tools() -> Sequence[AgentTool]:
    from veil.addons.meds.tools import TOOLS

    return TOOLS


class AboutMeds(Described):
    migrations = Later(2, _tables)
    own_files = (OwnFiles("photos", N("Photos of medicines"), folder="photos"),)
    notifies = (
        Topic(DOSE, N("Time to take something"), N("At the planned time, with a button to say that you took it. The names of medicines are only shown inside of Veil."), outside=N("Medicine reminder")),
        Topic(SUPPLY, N("Running low"), N("When the supply of a medicine falls to the number that you chose for it."), outside=N("Medicine reminder")),
    )  # fmt: skip
    shares = (Shareable("medicine", whole=True),)
    calendar_feeds = (
        Feed("doses", N("Doses"), N("When to take something, and what you took.")),
        Feed(
            REFILLS, N("Refills"), N("The day on which a supply will run low, if you keep to your schedule.")
        ),
    )
    measures = (Measure("taken", N("Doses taken"), "%", 100, mean=True, path="history"),)
    tells_figures = True
    can_search = True
    agent_tools = staticmethod(_tools)
    private = True

    @classmethod
    def load(cls) -> type[Addon]:
        from veil.addons.meds.addon import MedsAddon

        return MedsAddon
