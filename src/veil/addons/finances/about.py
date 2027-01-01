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
from veil.core.sharing import MODES, Shareable

if TYPE_CHECKING:
    from veil.core.agent.tools import AgentTool
    from veil.core.contract import Addon

BILL, OVER = "bill", "over"


def _tables() -> Sequence[Migration]:
    from veil.addons.finances.schema import MIGRATIONS

    return MIGRATIONS


def _tools() -> Sequence[AgentTool]:
    from veil.addons.finances.tools import TOOLS

    return TOOLS


class AboutFinances(Described):
    migrations = Later(1, _tables)
    own_files = (OwnFiles("receipts", N("Photos of receipts"), folder="receipts"),)
    notifies = (
        Topic(BILL, N("A bill is coming up"), N("As many days before as you chose for it. Names and amounts are only shown inside of Veil."), settings=("remind_at",), outside=N("Finance reminder")),
        Topic(OVER, N("A budget is used up"), N("Once in each month or year, when you spent more than you planned."), outside=N("Finance reminder")),
    )  # fmt: skip
    calendar_feeds = (
        Feed("bills", N("Bills"), N("When bills and subscriptions are due, without their amounts.")),
    )
    shares = (Shareable("budget", MODES, whole=True),)
    tells_figures = True
    measures = (
        Measure("out", N("Spent"), private=True, path="insights"),
        Measure("in", N("Income"), private=True, path="insights"),
        Measure("entries", N("Entries"), private=True, path="entries"),
    )
    can_search = True
    agent_tools = staticmethod(_tools)
    private = True

    @classmethod
    def load(cls) -> type[Addon]:
        from veil.addons.finances.addon import FinancesAddon

        return FinancesAddon
