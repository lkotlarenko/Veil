# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Kana: learn to read and write hiragana and katakana."""

from __future__ import annotations

import base64
import binascii
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict
from typing import Any

from veil.addons.kana.about import AboutKana
from veil.addons.kana.progress import STRONG, Progress
from veil.core.contract import Addon, AddonContext, Call, Reply, Route
from veil.core.errors import Problem
from veil.core.figures import Figures, Number, Part
from veil.core.finding import Found, Query
from veil.core.i18n import t
from veil.core.learning import MAX_PICTURE

MAX_SENT = 40  # Characters in one request. The page sends more in parts, so it can show how far it is.
MAX_BODY = MAX_SENT * (MAX_PICTURE * 4 // 3 + 100) + 10_000


class KanaAddon(AboutKana, Addon):
    def __init__(self, context: AddonContext, clock: Callable[[], float] = time.time) -> None:
        super().__init__(context)
        self.progress = Progress(context.database, clock)

    def find_items(self, query: Query) -> Sequence[Found]:
        """A character by its sign or its sound, and words by their sound or meaning."""
        from veil.addons.kana.content import KANA, SCRIPTS
        from veil.addons.kana.content import words as all_words

        signs = [
            Found(f"{kana.sign} · {kana.romaji}", f"chart/{kana.id}", SCRIPTS[kana.script])
            for kana in KANA.values()
            if query.text.strip() == kana.sign or query.words[0] in kana.answers
        ]
        words = [
            Found(f"{word.kana} · {word.romaji}", f"words/{word.romaji}", word.meaning)
            for word in all_words()
            if query.fits(word.kana, word.romaji, word.meaning)
        ]
        return [*signs, *sorted(words, key=lambda word: query.words[0] not in word.text.casefold().split())]

    def figures(self) -> Figures | None:
        from veil.addons.kana.content import HIRAGANA, KANA, KATAKANA

        known = self.progress.all()
        if not known:
            return None
        parts = []
        for script, name in ((HIRAGANA, t("Hiragana")), (KATAKANA, t("Katakana"))):
            all_ = [kana for kana, info in KANA.items() if info.script == script]
            strong = sum(kana in known and known[kana]["score"] >= STRONG for kana in all_)
            parts.append(Part(name, strong / len(all_), f"{strong} of {len(all_)} mastered"))
        seen, right = (sum(entry[name] for entry in known.values()) for name in ("seen", "correct"))
        return Figures(
            (Number(t("Answers in all"), f"{seen:,}"), Number(t("Right answers"), f"{100 * right // max(1, seen)} %")), parts=parts
        )  # fmt: skip

    @property
    def routes(self) -> Sequence[Route]:
        return (
            Route("GET", "content", self._content),
            Route("GET", "state", lambda call: self._state()),
            Route("POST", "answer", self._answer),
            Route("POST", "prefs", self._prefs),
            Route("POST", "reset", self._reset),
            Route("POST", "cards", self._cards, max_body=MAX_BODY),
        )

    def _content(self, call: Call) -> Reply:
        """Everything there is to learn. It only changes with a new version of Veil."""
        from veil.addons.kana.content import public

        return public()

    def _state(self) -> dict[str, Any]:
        return {
            "progress": self.progress.all(), "weakest": self.progress.weakest(), "mixups": self.progress.mixups(),
            "prefs": self.progress.prefs(), "keepers": self.context.card_keepers(),
        }  # fmt: skip

    def _changed(self) -> dict[str, Any]:
        self.context.tell_pages()
        return self._state()

    def _answer(self, call: Call) -> Reply:
        self.progress.answer(call.data.get("answers"))
        return self._changed()

    def _prefs(self, call: Call) -> Reply:
        self.progress.set_prefs(call.data.get("prefs"))
        return self._changed()

    def _reset(self, call: Call) -> Reply:
        self.progress.reset()
        return self._changed()

    def _cards(self, call: Call) -> Reply:
        """Give characters to an addon that keeps cards. The pictures were drawn by the page."""
        from veil.addons.kana.cards import cards_for

        ids, pictures = call.data.get("ids"), call.data.get("pictures", {})
        if not isinstance(ids, list) or not 1 <= len(ids) <= MAX_SENT or not isinstance(pictures, dict):
            raise Problem(t("Choose between 1 and {most} characters.", most=MAX_SENT))
        kept = {"added": 0, "changed": 0, "same": 0, "own": 0}
        drawn = {name: _picture(value) for name, value in pictures.items()}
        decks = cards_for(
            ids, drawn, weak=call.data.get("weak") is True, writing=call.data.get("writing") is True
        )
        for deck, cards in decks.items():
            done = asdict(self.context.keep_cards(call.text("to", 50), deck, cards))
            kept = {name: count + done[name] for name, count in kept.items()}
        return kept


def _picture(value: object) -> bytes:
    try:
        data = base64.b64decode(value if isinstance(value, str) else b"!", validate=True)
    except (binascii.Error, ValueError):
        data = b""
    if not data.startswith(b"\x89PNG\r\n\x1a\n") or len(data) > MAX_PICTURE:
        raise Problem("One of the pictures is not complete.")
    return data
