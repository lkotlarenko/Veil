# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Learning cards that one addon makes and another one keeps, without either knowing the other."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from veil.core.errors import Problem
from veil.core.i18n import t

MAX_CARDS = 1000  # At once.
MAX_TEXT = 5000  # Characters of one side.
MAX_TAGS = 10
MAX_PICTURE = 64 * 1024
_KEY = re.compile(r"[a-z0-9][a-z0-9.-]{0,79}")


@dataclass(frozen=True)
class StudyCard:
    """One card. ``key`` never changes, so the same card is updated and never added twice.

    Both sides are Markdown. ``picture`` is shown below the back.
    """

    key: str
    front: str
    back: str
    tags: tuple[str, ...] = ()
    picture: bytes = b""

    def check(self) -> None:
        if (
            not _KEY.fullmatch(self.key)
            or not self.front.strip()
            or not self.back.strip()
            or max(len(self.front), len(self.back)) > MAX_TEXT
            or len(self.tags) > MAX_TAGS
            or len(self.picture) > MAX_PICTURE
        ):
            raise Problem("One of the cards is not complete.")


@dataclass(frozen=True)
class KeptCards:
    """What happened. ``changed`` counts new texts, ``own`` cards that a person rewrote and that stay as they are."""

    added: int = 0
    changed: int = 0
    same: int = 0
    own: int = 0


class CardKeeper(Protocol):
    def keep_cards(self, source: str, deck: str, cards: Sequence[StudyCard]) -> KeptCards: ...


class Learning:
    """Knows the addons that keep cards."""

    def __init__(self) -> None:
        self._keepers: dict[str, tuple[str, CardKeeper]] = {}

    def take(self, keeper_id: str, name: str, keeper: CardKeeper) -> None:
        self._keepers[keeper_id] = name, keeper

    def arrange(self, addon_ids: Sequence[str]) -> None:
        """Keep only these addons, in this order."""
        self._keepers = {name: self._keepers[name] for name in addon_ids if name in self._keepers}

    def keepers(self) -> list[dict[str, str]]:
        """The addons to which cards can be given. Empty if the user switched them off."""
        return [{"id": keeper_id, "name": name} for keeper_id, (name, _keeper) in self._keepers.items()]

    def keep(self, keeper_id: str, source: str, deck: str, cards: Sequence[StudyCard]) -> KeptCards:
        """Give cards to another addon. ``source`` is the id of the addon that made them."""
        keeper = self._keepers.get(keeper_id)
        if keeper is None:
            raise Problem("The addon for these cards is switched off. You can switch it on in the settings.")
        if not 1 <= len(cards) <= MAX_CARDS or len({card.key for card in cards}) != len(cards):
            raise Problem(t("Choose between 1 and {most} different cards.", most=MAX_CARDS))
        for card in cards:
            card.check()
        return keeper[1].keep_cards(source, deck, cards)
