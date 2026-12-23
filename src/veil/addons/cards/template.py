# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Makes the two sides of a card from the fields of a note.

A template is HTML with ``{{Name}}`` where a field goes, as in Anki. What a field contains is put in
once and never read as a template again. The result still goes through ``content.build``.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from html import escape, unescape

from veil.addons.cards.content import GAP, SOLVED, TYPED, build, plain

MAX_GAPS = 100
MAX_NESTED = 8
MAX_SIDE = 400_000  # Characters
_PLACE = re.compile(r"\{\{([^{}]{1,300})\}\}")
_CLOZE = re.compile(r"\{\{c(\d{1,3})::|\}\}")
_READING = re.compile(r" ?([^ <>\[\]&]{1,50})\[([^\[\]<>]{1,100})\]")
_TAG = re.compile(r"<[^<>]{0,2000}>")


@dataclass
class Gap:
    """A part of a text that a card asks for. ``parts`` are texts and gaps."""

    number: int
    parts: list[str | Gap] = field(default_factory=list)

    def source(self) -> str:
        return "".join(part if isinstance(part, str) else part.source() for part in self.parts)

    def split(self) -> tuple[list[str | Gap], str]:
        """Return the hidden text and the hint behind the last ``::``."""
        for index in range(len(self.parts) - 1, -1, -1):
            part = self.parts[index]
            if isinstance(part, Gap):
                break
            before, found, hint = part.rpartition("::")
            if found:
                rest = "".join(str(item) for item in self.parts[index + 1 :])
                return [*self.parts[:index], before], hint + rest
        return self.parts, ""


def read_gaps(text: str) -> list[str | Gap]:
    """Find ``{{c1::text::hint}}``, also inside of each other. Whatever never ends stays as it is."""
    root = Gap(0)
    opened: list[tuple[Gap, str]] = [(root, "")]
    end = 0
    for found in _CLOZE.finditer(text):
        opened[-1][0].parts.append(text[end : found.start()])
        end = found.end()
        number = int(found[1] or 0)
        if 0 < number <= MAX_GAPS and len(opened) <= MAX_NESTED:
            opened.append((Gap(number), found[0]))
        elif found[1] is None and len(opened) > 1:
            gap, _ = opened.pop()
            opened[-1][0].parts.append(gap)
        else:
            opened[-1][0].parts.append(found[0])
    opened[-1][0].parts.append(text[end:])
    while len(opened) > 1:
        gap, start = opened.pop()
        opened[-1][0].parts += [start, *gap.parts]
    return root.parts


def gap_numbers(text: str) -> set[int]:
    """Return which gaps a text has. Each number becomes a card."""
    numbers: set[int] = set()

    def walk(parts: list[str | Gap]) -> None:
        for part in parts:
            if isinstance(part, Gap):
                numbers.add(part.number)
                walk(part.parts)

    walk(read_gaps(text))
    return numbers


def without_gaps(text: str) -> str:
    """Return a text with everything filled in."""

    def walk(parts: list[str | Gap]) -> str:
        return "".join(part if isinstance(part, str) else walk(part.split()[0]) for part in parts)

    return walk(read_gaps(text))


def _fill(text: str, number: int, solved: bool, answers: list[str]) -> str:
    """Show one side of the card for a gap. Return nothing if the text does not have it."""
    seen = False

    def walk(parts: list[str | Gap]) -> str:
        nonlocal seen
        shown = []
        for part in parts:
            if isinstance(part, str):
                shown.append(part)
                continue
            inside, hint = part.split()
            if part.number != number:
                shown.append(walk(inside))
                continue
            seen = True
            content = walk(inside)
            answers.append(content)
            shown.append(
                f"<{SOLVED}>{content}</{SOLVED}>" if solved else f"<{GAP}>{hint.strip() or '…'}</{GAP}>"
            )
        return "".join(shown)

    result = walk(read_gaps(text))
    return result if seen else ""


def to_text(html: str) -> str:
    return plain(build(html))


@dataclass(frozen=True)
class Sides:
    front: str
    back: str
    typed: str | None  # What the person should type, if the card asks for that.
    empty: bool  # No field is on the front, so there is no such card.


class Template:
    """One kind of card. ``number`` is its place, or the gap it asks for."""

    def __init__(self, front: str, back: str, number: int) -> None:
        self._front = front
        self._back = back
        self._number = number

    def sides(self, fields: Mapping[str, str], special: Mapping[str, str]) -> Sides:
        """``fields`` hold HTML, ``special`` plain text such as the name of the deck."""
        values = {**{name: escape(text) for name, text in special.items()}, **fields}
        filler = _Filler(values, self._number, solved=False)
        front = filler.run(self._front)
        empty = not filler.used
        back = _Filler(
            {**values, "FrontSide": front.replace(f"<{TYPED}></{TYPED}>", "")}, self._number, solved=True
        )
        return Sides(front, back.run(self._back), filler.typed, empty)


class _Filler:
    def __init__(self, values: Mapping[str, str], number: int, solved: bool) -> None:
        self._values = values
        self._number = number
        self._solved = solved
        self.used = False
        self.typed: str | None = None

    def run(self, template: str) -> str:
        parts: list[str] = []
        size = 0
        hidden: list[tuple[str, bool]] = []  # The open conditions, and whether they hide their content.
        end = 0

        def add(text: str) -> None:
            nonlocal size
            if not any(hide for _, hide in hidden) and size <= MAX_SIDE:
                parts.append(text[: MAX_SIDE - size])
                size += len(text)

        for found in _PLACE.finditer(template):
            add(template[end : found.start()])
            end = found.end()
            what = found[1].strip()
            if what[0:1] in {"#", "^"}:
                name = what[1:].strip()
                hidden.append((name, self._is_there(name) == (what[0] == "^")))
            elif what[0:1] == "/":
                if hidden and hidden[-1][0] == what[1:].strip():
                    hidden.pop()
            elif not any(hide for _, hide in hidden):
                add(self._value(what))
        add(template[end:])
        return "".join(parts)

    def _is_there(self, name: str) -> bool:
        if gap := re.fullmatch(r"c(\d{1,3})", name):  # {{#c1}} means: on the card of this gap.
            return int(gap[1]) == self._number
        text = self._values.get(name, "")
        return bool(_TAG.sub("", text).replace("&nbsp;", " ").strip()) or "<img" in text

    def _value(self, what: str) -> str:
        *filters, name = [part.strip() for part in what.split(":")]
        if name not in self._values:
            return "" if filters and filters[0].startswith("tts") else f"{{{escape(name)}?}}"
        text = self._values[name]
        if name != "FrontSide":
            self.used |= self._is_there(name)
        for filter_name in reversed(filters):
            text = self._filter(filter_name, name, text)
        return text

    def _filter(self, filter_name: str, name: str, text: str) -> str:
        if filter_name in {"cloze", "cloze-only"}:
            answers: list[str] = []
            text = _fill(text, self._number, self._solved, answers)
            self.used = bool(answers)
            self.typed = ", ".join(dict.fromkeys(to_text(answer) for answer in answers))
            return ", ".join(answers) if filter_name == "cloze-only" else text
        if filter_name == "type":
            if self.typed is None:
                self.typed = to_text(text)
            return f"<{TYPED}></{TYPED}>"
        if filter_name == "text":
            return escape(to_text(text))
        if filter_name == "hint" and text.strip():
            return f"<details><summary>{escape(name)}</summary>{text}</details>"
        if filter_name == "furigana":
            return _READING.sub(r"<ruby>\1<rt>\2</rt></ruby>", text)
        if filter_name in {"kana", "kanji"}:
            return _READING.sub(r"\2" if filter_name == "kana" else r"\1", text)
        return "" if filter_name.startswith("tts") else text


def fields_in(template: str) -> set[str]:
    """Return the names of the fields that a template with gaps reads them from."""
    return {found[1].split(":")[-1].strip() for found in _PLACE.finditer(template) if "cloze:" in found[1]}


def clean_answer(text: str) -> str:
    return " ".join(unescape(text).replace("\xa0", " ").split())
