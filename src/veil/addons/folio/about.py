# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What Veil knows about this addon before somebody opens it."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, ClassVar

from veil.core.database import Migration
from veil.core.described import Described, Later, OwnFiles
from veil.core.i18n import N

if TYPE_CHECKING:
    from veil.core.contract import Addon


def _tables() -> Sequence[Migration]:
    from veil.addons.folio.schema import MIGRATIONS

    return MIGRATIONS


class AboutFolio(Described):
    migrations = Later(1, _tables)
    own_files = (OwnFiles("books", N("Books and downloaded chapters"), large=True),)
    # Nobody confirmed the programs of a backup, so extensions are never brought by one.
    stays_here: ClassVar[Mapping[str, str]] = {"folio_extensions": "1"}
    tells_figures = True
    can_search = True

    @classmethod
    def load(cls) -> type[Addon]:
        from veil.addons.folio.addon import FolioAddon

        return FolioAddon
