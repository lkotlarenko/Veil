# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The forms of Japanese verbs and adjectives, made by rule. ``[…]`` holds how the kanji in front of it are read."""

from __future__ import annotations

from functools import cache
from typing import Any

from veil.addons.kana.content import romaji
from veil.addons.kana.vocabulary import reading, written
from veil.core.i18n import N, glossary

# The number is the group: 1 for verbs whose ending changes, 2 for those on る that only lose it, 3 for the two that follow no rule.
_WORDS = glossary("""
書[か]く:1 to write|行[い]く:1 to go|泳[およ]ぐ:1 to swim|話[はな]す:1 to speak|待[ま]つ:1 to wait|飲[の]む:1 to drink|読[よ]む:1 to read|遊[あそ]ぶ:1 to play|買[か]う:1 to buy|帰[かえ]る:1 to go home
食[た]べる:2 to eat|見[み]る:2 to see|起[お]きる:2 to get up|寝[ね]る:2 to sleep|開[あ]ける:2 to open|する:3 to do|来[く]る:3 to come
高[たか]い:i high; expensive|新[あたら]しい:i new|楽[たの]しい:i fun|いい:i good|静[しず]か:na quiet|便利[べんり]:na practical|元気[げんき]:na healthy; lively
""")  # fmt: skip
GROUPS = {
    "1": N(
        "The last character moves through its row of the table: 書く, 書かない, 書きます, 書けば, 書こう."
    ),
    "2": N("る goes away and the ending takes its place: 食べる, 食べない, 食べます."),
    "3": N("する and 来る follow no rule. You learn their forms by heart."),
    "i": N("The last い changes: 高い, 高くない, 高かった. Only いい takes its forms from よい."),
    "na": N("The word itself never changes. Only what stands behind it does: 静かです, 静かな部屋."),
}
FORMS = {
    "plain": (N("Plain form"), N("As it stands in a dictionary. You use it with friends.")),
    "polite": (N("Polite"), N("For everybody you do not know well.")),
    "not": (N("Not"), N("It is not so, or nobody does it.")),
    "past": (N("Past"), N("It is over.")),
    "not-past": (N("Not, in the past"), N("It was not so.")),
    "te": (N("て form"), N("It connects sentences, and it is needed for ている and てください.")),
    "can": (N("Can"), N("Somebody is able to do it.")),
    "let": (N("Let us"), N("An invitation, or what somebody is going to do.")),
    "if": (N("If"), N("Under this condition.")),
    "passive": (N("Is done"), N("Something is done to somebody.")),
    "make": (N("Make somebody do it"), N("Somebody makes or lets another person do it.")),
}
_ROWS = {"う": "わいうえお", "く": "かきくけこ", "ぐ": "がぎぐげご", "す": "さしすせそ", "つ": "たちつてと", "ぶ": "ばびぶべぼ", "む": "まみむめも", "る": "らりるれろ"}  # fmt: skip
_TE = {"う": "って", "つ": "って", "る": "って", "む": "んで", "ぶ": "んで", "く": "いて", "ぐ": "いで", "す": "して"}  # fmt: skip


def _past(te: str) -> str:
    return te[:-1] + ("だ" if te.endswith("で") else "た")


def _verb(a: str, i: str, te: str, can: str, let: str, condition: str, passive: str, make: str, plain: str) -> dict[str, str]:  # fmt: skip
    return {
        "plain": plain, "polite": f"{i}ます", "not": f"{a}ない", "past": _past(te), "not-past": f"{a}なかった", "te": te,
        "can": can, "let": let, "if": condition, "passive": passive, "make": make,
    }  # fmt: skip


def forms(ruby: str, group: str) -> dict[str, str]:
    """All forms of a word, written like ``ruby``."""
    stem, last = ruby[:-1], ruby[-1]
    if group == "1":
        a, i, _u, e, o = tuple(_ROWS[last])
        te = "って" if written(ruby) == "行く" else _TE[last]
        return _verb(stem + a, stem + i, stem + te, f"{stem}{e}る", f"{stem}{o}う", f"{stem}{e}ば", f"{stem}{a}れる", f"{stem}{a}せる", ruby)  # fmt: skip
    if group == "2":
        return _verb(stem, stem, f"{stem}て", f"{stem}られる", f"{stem}よう", f"{stem}れば", f"{stem}られる", f"{stem}させる", ruby)  # fmt: skip
    if group == "3" and ruby == "する":
        return _verb("し", "し", "して", "できる", "しよう", "すれば", "される", "させる", ruby)
    if group == "3":
        return _verb("来[こ]", "来[き]", "来[き]て", "来[こ]られる", "来[こ]よう", "来[く]れば", "来[こ]られる", "来[こ]させる", ruby)  # fmt: skip
    if group == "i":
        stem = "よ" if ruby == "いい" else stem
        return {"plain": ruby, "polite": f"{ruby}です", "not": f"{stem}くない", "past": f"{stem}かった", "not-past": f"{stem}くなかった", "te": f"{stem}くて", "if": f"{stem}ければ"}  # fmt: skip
    return {"plain": f"{ruby}だ", "polite": f"{ruby}です", "not": f"{ruby}じゃない", "past": f"{ruby}だった", "not-past": f"{ruby}じゃなかった", "te": f"{ruby}で", "if": f"{ruby}なら"}  # fmt: skip


@cache
def table() -> tuple[dict[str, Any], ...]:
    found = []
    for key, meaning in _WORDS.items():
        ruby, _, group = key.partition(":")
        made = {name: {"ruby": form, "reading": reading(form), "romaji": romaji(reading(form))} for name, form in forms(ruby, group).items()}  # fmt: skip
        found.append({"id": written(ruby), "ruby": ruby, "group": group, "meaning": meaning, "forms": made})
    return tuple(found)


def public() -> dict[str, Any]:
    return {
        "conjugation": {
            "words": table(), "groups": GROUPS, "forms": [{"id": key, "name": name, "text": text} for key, (name, text) in FORMS.items()],
        }
    }  # fmt: skip
