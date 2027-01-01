# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What a model can do with cards for learning, if the person wants that."""

from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING, Any

from veil.addons.cards.about import AboutCards
from veil.addons.cards.decks import Decks
from veil.core.agent.schema import fields, text
from veil.core.agent.tools import AgentTool, ToolAnswer
from veil.core.contract import Addon
from veil.core.i18n import N
from veil.core.learning import MAX_TEXT, StudyCard

if TYPE_CHECKING:
    from veil.core.job import Job

MAX_CARDS = 100  # At once, so that somebody can still look at all of them.
_CARD = fields(
    "front",
    "back",
    front=text("The question.", MAX_TEXT, minLength=1),
    back=text("The answer.", MAX_TEXT, minLength=1),
)
TOOLS = (
    AgentTool("decks", N("Look at the decks"), "The names of all decks with cards for learning.", fields()),
    AgentTool("create", N("Make cards"), "Put new cards for learning into a deck. The deck is made if there is none with this name.",
              fields("deck", "cards", deck=text("The name of the deck.", 60, minLength=1),
                     cards={"type": "array", "description": "Short questions with short answers, as Markdown.", "items": _CARD, "minItems": 1, "maxItems": MAX_CARDS}), changes=True),
)  # fmt: skip


class CardTools(AboutCards, Addon):
    @property
    def decks(self) -> Decks:
        raise NotImplementedError

    def tool_decks(self, job: Job) -> str:
        return "\n".join(f"- {deck.name}" for deck in self.decks.all()[:500]) or "There are no decks yet."

    def tool_create(self, job: Job, deck: str, cards: list[dict[str, Any]]) -> ToolAnswer:
        made = {
            (key := hashlib.sha256(f"{deck}\0{card['front']}".encode("utf-8", "replace")).hexdigest()[:32]): StudyCard(key, card["front"], card["back"])
            for card in cards
        }  # fmt: skip
        for card in made.values():
            card.check()
        kept = self.keep_cards("agent", " ".join(deck.split()), list(made.values()))
        return ToolAnswer(f"{kept.added} new cards, {kept.changed} changed, {kept.same + kept.own} were there already.", deck, "")  # fmt: skip
