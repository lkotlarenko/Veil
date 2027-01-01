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

if TYPE_CHECKING:
    from veil.core.agent.tools import AgentTool
    from veil.core.contract import Addon


def _tables() -> Sequence[Migration]:
    from veil.addons.caption.store import MIGRATIONS

    return MIGRATIONS


def _tools() -> Sequence[AgentTool]:
    from veil.addons.caption.tools import TOOLS

    return TOOLS


class AboutCaption(Described):
    migrations = Later(2, _tables)
    own_files = (OwnFiles("pictures", N("Pictures in Caption"), "pictures", tables=("caption_pictures",)),)
    can_search = True
    agent_tools = staticmethod(_tools)
    tells_figures = True
    measures = (Measure("texts", N("Texts written for pictures"), private=True), Measure("spoken", N("Subtitles written for videos"), private=True))  # fmt: skip

    @classmethod
    def load(cls) -> type[Addon]:
        from veil.addons.caption.addon import CaptionAddon

        return CaptionAddon
