# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What Veil knows about this addon before somebody opens it."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, ClassVar

from veil.core.database import Migration
from veil.core.described import Described, Later
from veil.core.household.common import Common, Part, Together
from veil.core.i18n import N
from veil.core.measures import Measure
from veil.core.settings import Setting
from veil.core.sharing import Shareable

if TYPE_CHECKING:
    from veil.core.agent.tools import AgentTool
    from veil.core.contract import Addon

DAY = 86400.0
KEEP: dict[str, float | None] = {N("Until I delete them"): None, N("24 hours"): DAY, N("7 days"): 7 * DAY}


def _tables() -> Sequence[Migration]:
    from veil.addons.drop.schema import MIGRATIONS

    return MIGRATIONS


def _tools() -> Sequence[AgentTool]:
    from veil.addons.drop.tools import TOOLS

    return TOOLS


def _begin(common: Common) -> Part:
    from veil.addons.drop.together import begin

    return begin(common)


TOGETHER = Together(
    N("Shared Drop"),
    N("A second Drop that everyone who uses this Veil can use. Everyone sees all files in it. The own Drop of each person stays private."),
    Later(3, _tables),
    _begin,
    (
        Setting("capacity", "number", N("Space for files"), default=5, minimum=1, maximum=10000, presets=(2, 5, 10, 50), unit=N("GB"),
                help=N("Veil always leaves at least 1 GB of the disk free, even if less fits then.")),
        Setting("keep", "choice", N("Delete files"), default="7 days", choices=tuple(KEEP)),
    ),
)  # fmt: skip


class AboutDrop(Described):
    migrations = Later(3, _tables)
    stays_here: ClassVar[Mapping[str, str]] = {"drop_files": "1"}  # They are only passing through.
    together = TOGETHER
    own_times = True
    measures = (
        Measure("files", N("Files dropped"), private=True, counted=True),
        Measure("size", N("Size of these files"), "B", private=True, counted=True),
    )
    can_search = True
    agent_tools = staticmethod(_tools)
    shares = (Shareable("file"),)
    lends = "file"

    @classmethod
    def load(cls) -> type[Addon]:
        from veil.addons.drop.addon import DropAddon

        return DropAddon
