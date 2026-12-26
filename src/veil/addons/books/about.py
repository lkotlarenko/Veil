# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What Veil knows about this addon before somebody opens it."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

from veil.core.database import Migration
from veil.core.described import Described, Later, OwnFiles
from veil.core.i18n import N
from veil.core.sharing import Shareable

if TYPE_CHECKING:
    from veil.core.contract import Addon


def _tables() -> Sequence[Migration]:
    from veil.addons.books.schema import MIGRATIONS

    return MIGRATIONS


class AboutBooks(Described):
    migrations = Later(1, _tables)
    own_files = (OwnFiles("books", N("Books that you added"), "books", large=True),)
    shows_new_files = True
    tells_figures = True
    can_search = True
    shares = (Shareable("book"), Shareable("shelf", whole=True))

    @classmethod
    def load(cls) -> type[Addon]:
        from veil.addons.books.addon import BooksAddon

        return BooksAddon
