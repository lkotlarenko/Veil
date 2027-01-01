# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What Veil knows about this addon before somebody opens it."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

from veil.core.database import Migration
from veil.core.described import Described, Later, OwnFiles
from veil.core.i18n import N
from veil.core.measures import Measure
from veil.core.sharing import MODES, Shareable

if TYPE_CHECKING:
    from veil.core.agent.tools import AgentTool
    from veil.core.contract import Addon


def _tables() -> Sequence[Migration]:
    from veil.addons.docs.schema import MIGRATIONS

    return MIGRATIONS


def _tools() -> Sequence[AgentTool]:
    from veil.addons.docs.tools import TOOLS

    return TOOLS


class AboutDocs(Described):
    migrations = Later(1, _tables)
    own_files = (
        OwnFiles("pictures", N("Pictures in documents"), "pictures"),
        OwnFiles("papers", N("PDFs that you work on"), "papers", large=True),
    )
    measures = (
        Measure("documents", N("New documents"), private=True),
        Measure("papers", N("New PDFs"), private=True),
    )
    can_search = True
    agent_tools = staticmethod(_tools)
    shares = (Shareable("document", MODES, whole=True),)

    @classmethod
    def load(cls) -> type[Addon]:
        from veil.addons.docs.addon import DocsAddon

        return DocsAddon
