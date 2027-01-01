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
    from veil.core.contract import Addon


def _tables() -> Sequence[Migration]:
    from veil.addons.chat.schema import MIGRATIONS

    return MIGRATIONS


class AboutChat(Described):
    migrations = Later(2, _tables)
    own_files = (
        OwnFiles("pictures", N("Pictures in Chat"), "pictures", tables=("chat_files",)),
        OwnFiles("portraits", N("Portraits of characters in Chat"), "portraits"),
    )
    shares = (Shareable("character", whole=True),)
    measures = (Measure("answers", N("Answers in Chat"), private=True),)
    can_search = True

    @classmethod
    def load(cls) -> type[Addon]:
        from veil.addons.chat.addon import ChatAddon

        return ChatAddon
