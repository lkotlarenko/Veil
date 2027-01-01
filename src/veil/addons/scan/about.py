# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What Veil knows about this addon before somebody opens it."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

from veil.core.database import Migration
from veil.core.described import Described, Later, OwnFiles
from veil.core.i18n import N

if TYPE_CHECKING:
    from veil.core.agent.tools import AgentTool
    from veil.core.contract import Addon


def _tables() -> Sequence[Migration]:
    from veil.addons.scan.schema import MIGRATIONS

    return MIGRATIONS


def _tools() -> Sequence[AgentTool]:
    from veil.addons.scan.tools import TOOLS

    return TOOLS


class AboutScan(Described):
    migrations = Later(2, _tables)
    own_files = (
        OwnFiles("pages", N("Scanned pages"), "pages", tables=("scan_documents", "scan_pages", "scan_texts")),
    )
    can_search = True
    agent_tools = staticmethod(_tools)

    @classmethod
    def load(cls) -> type[Addon]:
        from veil.addons.scan.addon import ScanAddon

        return ScanAddon
