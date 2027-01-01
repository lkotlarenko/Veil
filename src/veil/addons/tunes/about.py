# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What Veil knows about this addon before somebody opens it."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING

from veil.core.database import Database, Migration
from veil.core.described import Described, Later
from veil.core.i18n import N
from veil.core.measures import Measure
from veil.core.sharing import Shareable

if TYPE_CHECKING:
    from veil.core.agent.tools import AgentTool
    from veil.core.contract import Addon


def _tables() -> Sequence[Migration]:
    from veil.addons.tunes.schema import MIGRATIONS

    return MIGRATIONS


def _tools() -> Sequence[AgentTool]:
    from veil.addons.tunes.tools import TOOLS

    return TOOLS


class AboutTunes(Described):
    migrations = Later(1, _tables)
    shows_new_files = True
    keeps_sounds = True
    tells_figures = True
    measures = (
        Measure("listened", N("Listening time"), "min", path="statistics"),
        Measure("songs", N("Songs played"), path="statistics"),
        Measure("shows", N("Podcasts"), "min", path="statistics"),
    )
    can_search = True
    agent_tools = staticmethod(_tools)
    shares = (Shareable("song"), Shareable("album"), Shareable("playlist", whole=True))

    @classmethod
    def load(cls) -> type[Addon]:
        from veil.addons.tunes.addon import TunesAddon

        return TunesAddon

    @classmethod
    def restored(cls, database: Database, storage: Path) -> None:
        """Downloaded episodes are not part of a backup. They can be loaded again."""
        database.write("UPDATE tunes_episodes SET file = '' WHERE file <> ''")
