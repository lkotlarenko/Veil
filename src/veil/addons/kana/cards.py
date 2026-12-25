# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Characters as cards for learning."""

from __future__ import annotations

from collections.abc import Sequence

from veil.addons.kana.content import KANA, SCRIPTS, Kana, words
from veil.core.errors import Problem
from veil.core.i18n import t
from veil.core.learning import StudyCard

ROOT = "Kana"
WEAKEST = f"{ROOT}::Weakest"
EXAMPLES = 2


def _examples(kana: Kana) -> list[str]:
    """Return the words with this character that need the fewest others."""
    found = sorted((word for word in words() if kana.id in word.parts), key=lambda word: len(word.parts))
    return [f"{word.kana} ({word.romaji}): {t(word.meaning)}" for word in found[:EXAMPLES]]


def _back(kana: Kana, first: str) -> str:
    parts = [f"**{first}**", t("Sounds {sound}.", sound=kana.sound), t(kana.aid)]
    if examples := _examples(kana):
        parts.append("\n".join(f"- {text}" for text in examples))
    return "\n\n".join(parts)


def cards_for(
    ids: Sequence[object], pictures: dict[str, bytes], *, weak: bool, writing: bool
) -> dict[str, list[StudyCard]]:
    """Return the cards for each deck. ``writing`` adds cards that ask for the character."""
    decks: dict[str, list[StudyCard]] = {}
    for kana_id in dict.fromkeys(str(value) for value in ids):
        kana = KANA.get(kana_id)
        if kana is None:
            raise Problem("One of these characters does not exist.")
        script = str(SCRIPTS[kana.script])
        deck = decks.setdefault(WEAKEST if weak else f"{ROOT}::{script}", [])
        tags = ("kana", script.lower())
        picture = pictures.get(kana.id, b"")
        deck.append(StudyCard(f"{kana.id}.read", kana.sign, _back(kana, kana.romaji), tags, picture))
        if writing:
            # Some sounds have two characters. The name tells which one is meant.
            same = [
                other for other in KANA.values() if (other.script, other.romaji) == (kana.script, kana.romaji)
            ]
            front = t("Write **{sound}** in {script}", sound=kana.romaji, script=t(script).lower())
            if len(same) > 1:
                front = f"{front} ({t('the one that is typed “{name}”', name=kana.id[2:])})"
            deck.append(StudyCard(f"{kana.id}.write", front, _back(kana, kana.sign), tags, picture))
    return decks
