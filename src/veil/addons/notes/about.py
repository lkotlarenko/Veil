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
from veil.core.sharing import MODES, Shareable

if TYPE_CHECKING:
    from veil.core.agent.tools import AgentTool
    from veil.core.contract import Addon


def _tables() -> Sequence[Migration]:
    from veil.addons.notes.schema import MIGRATIONS

    return MIGRATIONS


def _tools() -> Sequence[AgentTool]:
    from veil.addons.notes.tools import TOOLS

    return TOOLS


class AboutNotes(Described):
    migrations = Later(4, _tables)
    own_files = (
        OwnFiles("images", N("Pictures in Notes"), "images", tables=("notes_images",)),
        OwnFiles("sounds", N("Sounds in Notes"), "sounds", tables=("notes_sounds",)),
    )
    calendar_feeds = (
        Feed("notes", N("Dates in notes"), N("Notes with a day in their title or text, such as 2026-03-31.")),
        Feed("tasks", N("Checklist items"), N("Checklist items that have a day.")),
    )
    own_times = True
    measures = (
        Measure("new", N("New notes"), private=True),
        Measure("changed", N("Notes last changed"), private=True),
    )
    can_search = True
    agent_tools = staticmethod(_tools)
    shares = (Shareable("note", MODES, whole=True),)

    @classmethod
    def load(cls) -> type[Addon]:
        from veil.addons.notes.addon import NotesAddon

        return NotesAddon
