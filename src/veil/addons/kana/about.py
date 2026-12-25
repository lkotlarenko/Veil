# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What Veil knows about this addon before somebody opens it."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

from veil.core.database import Migration
from veil.core.described import Described, Later

if TYPE_CHECKING:
    from veil.core.contract import Addon


def _tables() -> Sequence[Migration]:
    from veil.addons.kana.progress import MIGRATIONS

    return MIGRATIONS


class AboutKana(Described):
    migrations = Later(1, _tables)
    tells_figures = True
    can_search = True

    @classmethod
    def load(cls) -> type[Addon]:
        from veil.addons.kana.addon import KanaAddon

        return KanaAddon
