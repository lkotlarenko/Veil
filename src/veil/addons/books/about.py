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
from veil.core.sharing import Shareable

if TYPE_CHECKING:
    from veil.core.agent.tools import AgentTool
    from veil.core.contract import Addon


def _tables() -> Sequence[Migration]:
    from veil.addons.books.schema import MIGRATIONS

    return MIGRATIONS


def _tools() -> Sequence[AgentTool]:
    from veil.addons.books.tools import TOOLS

    return TOOLS


class AboutBooks(Described):
    migrations = Later(2, _tables)
    own_files = (OwnFiles("books", N("Books that you added"), "books", large=True),)
    shows_new_files = True
    tells_figures = True
    measures = (
        Measure("read", N("Reading time"), "min", path="statistics"),
        Measure("pages", N("Pages read"), path="statistics"),
        Measure("finished", N("Books finished"), path="statistics"),
    )
    can_search = True
    agent_tools = staticmethod(_tools)
    shares = (Shareable("book"), Shareable("shelf", whole=True))

    @classmethod
    def load(cls) -> type[Addon]:
        from veil.addons.books.addon import BooksAddon

        return BooksAddon
