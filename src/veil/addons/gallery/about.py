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
from veil.core.sharing import Shareable

if TYPE_CHECKING:
    from veil.core.agent.tools import AgentTool
    from veil.core.contract import Addon


def _tables() -> Sequence[Migration]:
    from veil.addons.gallery.tables import MIGRATIONS

    return MIGRATIONS


def _tools() -> Sequence[AgentTool]:
    from veil.addons.gallery.tools import TOOLS

    return TOOLS


class AboutGallery(Described):
    migrations = Later(10, _tables)
    shows_new_files = True
    # The recycle bin of this computer, as far as the numbers of the folders still mean the same.
    stays_here: ClassVar[Mapping[str, str]] = {
        "gallery_deleted": "folder IN (SELECT old.id FROM here.gallery_folders old JOIN main.gallery_folders new"
        " ON new.id = old.id AND new.path = old.path)"
    }
    tells_figures = True
    measures = (Measure("taken", N("Pictures and videos from these days"), private=True),)
    can_search = True
    agent_tools = staticmethod(_tools)
    shares = (Shareable("file"), Shareable("album"))

    @classmethod
    def load(cls) -> type[Addon]:
        from veil.addons.gallery.addon import GalleryAddon

        return GalleryAddon
