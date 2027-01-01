# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Finds questions and answers in what a model wrote, so that they can become cards for learning."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterator

from veil.core.learning import MAX_CARDS, MAX_TEXT, StudyCard

_ROW = re.compile(r"^\s*\|(.+)\|\s*$")
_RULE = re.compile(r"^[\s|:-]+$")
_MARK = r"(?:[-*+]|\d{1,3}[.)])?\s*(?:\*\*|__)?"
# The words in front of a question and an answer in the languages of Veil, and their short forms.
_ASKS = re.compile(rf"^\s*{_MARK}(?:Q|F|P|Question|Front|Pregunta|Anverso|Pergunta|Frente)\s*\d{{0,3}}\s*(?:\*\*|__)?\s*:\s*(?:\*\*|__)?\s*(.+?)(?:\*\*|__)?\s*$", re.IGNORECASE)  # fmt: skip
_TELLS = re.compile(rf"^\s*{_MARK}(?:A|B|R|Answer|Back|Respuesta|Reverso|Resposta|Verso)\s*\d{{0,3}}\s*(?:\*\*|__)?\s*:\s*(?:\*\*|__)?\s*(.+?)\s*$", re.IGNORECASE)  # fmt: skip
_TERM = re.compile(
    r"^\s*(?:[-*+]|\d{1,3}[.)])\s+(?:\*\*|__)(.{1,200}?)(?:\*\*|__)\s*[:\u2013\u2014-]\s*(.+?)\s*$"
)


def _pairs(text: str) -> Iterator[tuple[str, str]]:
    rows = 0
    front = ""
    lines = text.splitlines()
    for at, line in enumerate(lines):
        if found := _ROW.match(line):
            cells = [cell.strip().replace("\\|", "|") for cell in re.split(r"(?<!\\)\|", found[1])]
            rows += 1
            # The first row of a table has the names of its columns.
            heading = rows == 1 and at + 1 < len(lines) and _RULE.match(lines[at + 1])
            if len(cells) >= 2 and not heading and not _RULE.match(line):
                yield cells[0], cells[1]
            continue
        rows = 0
        if found := _ASKS.match(line):
            front = found[1]
        elif front and (found := _TELLS.match(line)):
            yield front, found[1]
            front = ""
        elif found := _TERM.match(line):
            yield found[1].rstrip(": "), found[2]


def cards_in(text: str) -> list[StudyCard]:
    """Return the cards, each one once. Asking again for the same text updates them and never adds them twice."""
    found: dict[str, StudyCard] = {}
    for front, back in _pairs(text):
        front, back = front.strip()[:MAX_TEXT], back.strip()[:MAX_TEXT]
        if front and back and len(found) < MAX_CARDS:
            key = hashlib.sha256(front.casefold().encode("utf-8", "replace")).hexdigest()[:32]
            found.setdefault(key, StudyCard(key, front, back))
    return list(found.values())
