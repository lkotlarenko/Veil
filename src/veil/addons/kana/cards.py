# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Characters as cards for learning."""

from __future__ import annotations

import hashlib
from collections.abc import Sequence

from veil.addons.kana.content import KANA, SCRIPTS, Kana, Word, words
from veil.addons.kana.grammar import sentences
from veil.addons.kana.material import Phrase, loanwords, phrases
from veil.addons.kana.vocabulary import Entry, all_kanji, entries
from veil.core.errors import Problem
from veil.core.i18n import t
from veil.core.learning import StudyCard

ROOT = "Kana"
WEAKEST = f"{ROOT}::Weakest"
EXAMPLES = 2
WORDS, LOANWORDS, SENTENCES = f"{ROOT}::Words", f"{ROOT}::Loanwords", f"{ROOT}::Sentences"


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


def _cards_of_path(wanted: object, most: int) -> dict[str, list[StudyCard]]:
    """Words, kanji and sentences of the learning path. Each level has decks of its own."""
    if not isinstance(wanted, list) or not 1 <= len(wanted) <= most:
        raise Problem(t("Choose between 1 and {most} words.", most=most))
    decks: dict[str, list[StudyCard]] = {}
    for name in dict.fromkeys(str(value) for value in wanted):
        key = f"path.{hashlib.sha256(name.encode()).hexdigest()[:20]}"
        if kanji := all_kanji().get(name):
            lines = [f"**{t(kanji.meaning)}**"]
            if kanji.on:
                lines.append(t("From China: {readings}", readings=", ".join(kanji.on)))
            if kanji.kun:
                lines.append(t("From Japan: {readings}", readings=", ".join(kanji.kun)))
            examples = [f"- {word.text} ({word.reading}): {t(word.meaning)}" for word in entries().values() if kanji.sign in word.text][:EXAMPLES]  # fmt: skip
            decks.setdefault(f"{ROOT}::{kanji.level} Kanji", []).append(StudyCard(key, kanji.sign, "\n\n".join([*lines, "\n".join(examples)]), ("kana", kanji.level.lower())))  # fmt: skip
        elif entry := entries().get(name) or sentences().get(name):
            said = entry.reading if isinstance(entry, Entry) else entry.sound
            deck = f"{ROOT}::{entry.level} {'Words' if isinstance(entry, Entry) else 'Sentences'}"
            decks.setdefault(deck, []).append(StudyCard(key, entry.text, f"**{said}** · {entry.romaji}\n\n{t(entry.meaning)}", ("kana", entry.level.lower())))  # fmt: skip
        else:
            raise Problem("One of these words does not exist.")
    return decks


def cards_of_words(kind: str, wanted: object, most: int) -> dict[str, list[StudyCard]]:
    """Return a card for each of these words or sentences. ``kind`` names the list they come from."""
    known: dict[str, dict[str, Phrase | Word]] = {
        "words": {word.kana: word for word in words()}, "loanwords": {word.kana: word for word in loanwords()},
        "phrases": {phrase.kana: phrase for phrase in phrases()},
    }  # fmt: skip
    if kind == "path":
        return _cards_of_path(wanted, most)
    if kind not in known or not isinstance(wanted, list) or not 1 <= len(wanted) <= most:
        raise Problem(t("Choose between 1 and {most} words.", most=most))
    deck = {"words": WORDS, "loanwords": LOANWORDS, "phrases": SENTENCES}[kind]
    cards = []
    for text in dict.fromkeys(str(value) for value in wanted):
        item = known[kind].get(text)
        if item is None:
            raise Problem("One of these words does not exist.")
        # Most of the key is a fingerprint, because a key has no Japanese letters.
        key = f"word.{hashlib.sha256(text.encode()).hexdigest()[:20]}"
        cards.append(StudyCard(key, item.kana, f"**{item.romaji}**\n\n{t(item.meaning)}", ("kana", kind)))
    return {deck: cards}
