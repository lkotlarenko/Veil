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
from veil.core.sharing import MODES, Shareable

if TYPE_CHECKING:
    from veil.core.agent.tools import AgentTool
    from veil.core.contract import Addon

SOON = "soon"


def _tables() -> Sequence[Migration]:
    from veil.addons.calendar.schema import MIGRATIONS

    return MIGRATIONS


def _tools() -> Sequence[AgentTool]:
    from veil.addons.calendar.tools import TOOLS

    return TOOLS


class AboutCalendar(Described):
    migrations = Later(2, _tables)
    notifies = (Topic(SOON, N("Something is coming up"), N("At the time that you chose for an event."), settings=("titles",)),)  # fmt: skip
    own_times = True
    can_search = True
    agent_tools = staticmethod(_tools)
    shares = (Shareable("event", MODES, whole=True),)

    @classmethod
    def load(cls) -> type[Addon]:
        from veil.addons.calendar.addon import CalendarAddon

        return CalendarAddon
