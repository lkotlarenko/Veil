# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What Veil knows about this addon before somebody opens it."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, ClassVar

from veil.core.database import Migration
from veil.core.described import Described, Later
from veil.core.i18n import N
from veil.core.measures import Measure
from veil.core.notifications.notes import Topic

if TYPE_CHECKING:
    from veil.core.agent.tools import AgentTool
    from veil.core.contract import Addon


TOPIC = Topic(
    "downloads",
    N("Finished downloads"),
    N("When everything in the list is loaded, or something could not be."),
)


def _tables() -> Sequence[Migration]:
    from veil.addons.fetch.schema import MIGRATIONS

    return MIGRATIONS


def _tools() -> Sequence[AgentTool]:
    from veil.addons.fetch.tools import TOOLS

    return TOOLS


class AboutFetch(Described):
    migrations = Later(4, _tables)
    # They are about files on this computer, and links may hold something private.
    stays_here: ClassVar[Mapping[str, str]] = {
        "fetch_packages": "1",
        "fetch_items": "1",
        "fetch_batches": "1",
        "fetch_links": "1",
    }
    notifies = (TOPIC,)
    measures = (
        Measure("files", N("Finished downloads"), private=True, counted=True),
        Measure("size", N("Downloaded"), "B", private=True, counted=True),
    )
    can_search = True
    agent_tools = staticmethod(_tools)

    @classmethod
    def load(cls) -> type[Addon]:
        from veil.addons.fetch.addon import FetchAddon

        return FetchAddon
