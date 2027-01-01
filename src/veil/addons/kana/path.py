# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The learning path: units, and in each of them lessons of a few minutes that build on each other."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import asdict, dataclass
from functools import cache
from typing import Any

from veil.addons.kana import grammar, vocabulary
from veil.addons.kana.content import HIRAGANA, KANA, KATAKANA
from veil.addons.kana.material import contrasts, loanwords
from veil.core.i18n import N

CHECK = "check"
NEW_ROWS = (("ga", "za"), ("da", "ba", "pa"), ("kya", "sha", "cha"), ("nya", "hya", "mya", "rya"), ("gya", "ja", "bya", "pya"))  # fmt: skip
BASIC_ROWS = ("a", "ka", "sa", "ta", "na", "ha", "ma", "ya", "ra", "wa")
# What each level of the exam is about, in plain words.
ABOUT = {
    "N5": N("Your first 40 kanji, and the words around them."),
    "N4": N("Everyday life: work, places, requests and reasons."),
    "N3": N("From everyday life to news: changes, causes and purposes."),
    "N2": N("Work and society: reports, contracts and written language."),
    "N1": N("Fine shades: literature, speeches and elegant expressions."),
}


@dataclass(frozen=True)
class Lesson:
    """``items`` are what it teaches: characters, words, kanji, sentences or points of grammar."""

    id: str
    kind: str  # "kana", "pairs", "words", "kanji", "grammar", "phrases", "text" or "check".
    name: str
    items: tuple[str, ...]
    sign: str = ""  # A character that stands for it.


@dataclass(frozen=True)
class Unit:
    id: str
    name: str
    text: str
    lessons: tuple[Lesson, ...]


def _kana(script: str, rows: Sequence[str]) -> Lesson:
    found = [kana for row in rows for kana in KANA.values() if (kana.script, kana.row) == (script, row)]
    name = N("{first} to {last}", first=found[0].sign, last=found[-1].sign)
    return Lesson(f"{script}-{'-'.join(rows)}", "kana", name, tuple(kana.id for kana in found), found[0].sign)


def _parts(
    unit: str, kind: str, name: str, items: Sequence[str], size: int, signs: Sequence[str] = ()
) -> Iterator[Lesson]:
    for at in range(0, len(items), size):
        sign = signs[at] if signs else ""
        yield Lesson(f"{unit}-{kind}-{at // size + 1}", kind, N("{name}, part {n}", name=name, n=at // size + 1) if len(items) > size else name, tuple(items[at : at + size]), sign)  # fmt: skip


def _check(unit: str, lessons: Sequence[Lesson]) -> tuple[Lesson, ...]:
    """Every unit ends with a look back. It is also the test for whoever wants to jump ahead."""
    items = tuple(dict.fromkeys(item for lesson in lessons for item in lesson.items if not item.startswith("t:")))  # fmt: skip
    return (*lessons, Lesson(f"{unit}-{CHECK}", CHECK, N("Checkpoint"), items))


def _grammar(unit: str, points: Sequence[grammar.Point]) -> Iterator[Lesson]:
    for at in range(0, len(points), 2):
        pair = points[at : at + 2]
        name = N("{first} and {second}", first=_short(pair[0]), second=_short(pair[-1]))
        yield Lesson(f"{unit}-grammar-{at // 2 + 1}", "grammar", name, tuple(point.id for point in pair), _short(pair[0])[0])  # fmt: skip


def _short(point: grammar.Point) -> str:
    return point.name.partition(":")[0]


def _level(level: str) -> Iterator[Lesson]:
    """Kanji, then the words with them, and grammar in between."""
    unit = level.lower()
    kanji = [*_parts(unit, "kanji", N("Kanji"), [one.id for one in vocabulary.kanji_of(level)], vocabulary.AT_ONCE, [one.sign for one in vocabulary.kanji_of(level)])]  # fmt: skip
    words = [*_parts(unit, "words", N("Words with these kanji"), [one.id for one in vocabulary.words_of(level)], vocabulary.AT_ONCE)]  # fmt: skip
    rules = [] if level == "N5" else [*_grammar(unit, grammar.points(level))]
    for at, lesson in enumerate(kanji):
        yield lesson
        yield words[at]
        yield from rules[at : at + 1]
    for text in grammar.texts(level):
        yield Lesson(f"{unit}-text-{text.id[2:]}", "text", text.name, (text.id,), "文")


@cache
def units() -> tuple[Unit, ...]:
    early = [(f"daily-words-{at + 1}", name, words) for at, (name, words) in enumerate(vocabulary.themes())]
    phrases = [sentence.id for sentence in grammar.survival()]
    plans: tuple[tuple[str, str, str, list[Lesson]], ...] = (
        ("hiragana", N("Hiragana Foundations"), N("The 46 characters that everything in Japanese begins with."),
         [_kana(HIRAGANA, (row,)) for row in BASIC_ROWS]),
        ("rhythm", N("Dakuten, Yōon and Rhythm"), N("Marks that change a sound, joined characters, and long and short beats."),
         [*(_kana(HIRAGANA, rows) for rows in NEW_ROWS), *_parts("rhythm", "pairs", N("Long and short"), [word.kana for pair in contrasts() for word in pair][:24], 12)]),
        ("katakana", N("Katakana and Loanwords"), N("The same sounds in straight lines, for words from other languages."),
         [*(_kana(KATAKANA, (row,)) for row in BASIC_ROWS), *(_kana(KATAKANA, rows) for rows in (*NEW_ROWS, ("fa", "ti", "wi", "she"))),
          *_parts("katakana", "loan", N("Loanwords"), [word.kana for word in loanwords()][:32], 8)]),
        ("daily", N("Essential Words and Survival Phrases"), N("Greet, count, buy something, ask for the way."),
         [*(Lesson(key, "words", name, tuple(word.id for word in words)) for key, name, words in early), *_parts("daily", "phrases", N("Survival phrases"), phrases, 8)]),
        ("grammar", N("Core Grammar and Particles"), N("How words become sentences."), [*_grammar("grammar", grammar.points("N5"))]),
        *((level.lower(), N("Kanji and Reading: {level}", level=level), ABOUT[level], [*_level(level)]) for level in vocabulary.LEVELS),
    )  # fmt: skip
    return tuple(Unit(key, name, text, _check(key, lessons)) for key, name, text, lessons in plans)


@cache
def lessons() -> dict[str, Lesson]:
    """All lessons in their order."""
    return {lesson.id: lesson for unit in units() for lesson in unit.lessons}


@cache
def things() -> frozenset[str]:
    """Everything that an answer can be about, apart from single characters."""
    sounds = (word.kana for word in (*(word for pair in contrasts() for word in pair), *loanwords()))
    return frozenset((*vocabulary.entries(), *vocabulary.all_kanji(), *grammar.sentences(), *(f"x:{sound}" for sound in sounds)))  # fmt: skip


def public() -> dict[str, Any]:
    return {"units": [asdict(unit) for unit in units()]}
