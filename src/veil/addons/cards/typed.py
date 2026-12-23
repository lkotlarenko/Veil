# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Compares a typed answer with the right one, sign by sign."""

from __future__ import annotations

import unicodedata
from difflib import SequenceMatcher
from typing import Any

MAX_ANSWER = 500
Part = tuple[str, str]  # "same", "wrong" or "missing", and the text.


def _letters(text: str) -> list[str]:
    """Split a text into what a person sees as one letter: accents stay with theirs."""
    letters: list[str] = []
    for char in unicodedata.normalize("NFC", " ".join(text.split()))[:MAX_ANSWER]:
        if letters and (
            unicodedata.combining(char) or char in "\u200d\ufe0f" or letters[-1][-1:] == "\u200d"
        ):
            letters[-1] += char
        else:
            letters.append(char)
    return letters


def compare(typed: str, wanted: str) -> dict[str, Any]:
    """Return both lines in parts. Large and small letters differ, spaces at the ends do not."""
    mine, right = _letters(typed), _letters(wanted)
    first: list[Part] = []
    second: list[Part] = []
    for kind, a, b, c, d in SequenceMatcher(None, mine, right, autojunk=False).get_opcodes():
        if kind == "equal":
            first.append(("same", "".join(mine[a:b])))
            second.append(("same", "".join(right[c:d])))
            continue
        if a < b:
            first.append(("wrong", "".join(mine[a:b])))
        if c < d:
            second.append(("missing", "".join(right[c:d])))
    return {"right": mine == right, "typed": first, "wanted": second}
