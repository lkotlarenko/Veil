# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Puts words into rows: what fits, what is cut, and which way it is read."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

import pypdfium2 as pdfium

from veil.addons.docs.letters import COMPLEX, Colour, Face, colour
from veil.core.text.blocks import Block

BLACK, GRAY, LIGHT, LINK = colour("1c1f1e"), colour("8a918f"), colour("f2f2f2"), colour("0a6157")
CELL = 5.0
Draw = Callable[[pdfium.PdfPage, float], None]  # With the upper edge, counted from below.


@dataclass
class Strip:
    """``gap`` is the room above, which falls away at the top of a page."""

    height: float
    draw: list[Draw] = field(default_factory=list)
    gap: float = 0.0
    keep: bool = False  # Not the last thing on a page.
    breaks: bool = False
    through: list[Callable[[pdfium.PdfPage, float, float], None]] = field(
        default_factory=list
    )  # Also over the gap.
    cells: list[list[Strip]] | None = None  # A row of a table, which can go on on the next page.
    first: bool = True


@dataclass(frozen=True)
class Look:
    size: float
    face: Face
    ink: Colour = BLACK
    paint: Colour | None = None
    rise: float = 0.0
    under: bool = False
    through: bool = False
    address: str = ""


@dataclass
class Word:
    """What stays together in a line. A word can change its look in the middle."""

    parts: list[tuple[str, Look, float]]
    space: bool = False

    @property
    def width(self) -> float:
        return sum(width for _, _, width in self.parts)


def long_word(block: Block) -> float:
    """About how many letters a block needs next to each other."""
    if "r" in block:
        return 3.0 + sum(len(run) if isinstance(run, str) else len(run.get("x", "")) for run in block["r"])
    return 40.0 if block["t"] in {"img", "table", "pre", "list"} else 10.0


def joined_strips(words: list[Word], more: float) -> list[tuple[str, Look, float]]:
    """Put texts with the same look together. In a line of full width, each space gets its share of the rest."""
    parts: list[tuple[str, Look, float]] = []
    for word in words:
        for text, look, width in word.parts:
            wide = width + (more if word.space else 0)
            same = parts and parts[-1][1] == look and not more
            # Letters of other directions stay on their own, so that they can be put into the right order.
            if same and (bool(COMPLEX.search(parts[-1][0])) == bool(COMPLEX.search(text)) or word.space):
                parts[-1] = parts[-1][0] + text, look, parts[-1][2] + wide
            else:
                parts.append((text, look, wide))
    return parts


def turned_around(parts: list[tuple[str, Look, float]]) -> list[tuple[str, Look, float]]:
    """The order for a text that is read from the right. Spaces go to the other side of their words."""
    found: list[tuple[str, Look, float]] = []
    for text, look, width in reversed(parts):
        words = text.rstrip()
        if words and len(words) < len(text):
            space = width * (len(text) - len(words)) / len(text)
            found += [(" ", look, space), (words, look, width - space)]
        else:
            found.append((text, look, width))
    return found


def row_of(cells: list[list[Strip]], least: float) -> Strip:
    """Put the strips of cells next to each other into one."""

    def draw(page: pdfium.PdfPage, top: float) -> None:
        for cell in cells:
            low = top - CELL
            for at, strip in enumerate(cell):
                gap = strip.gap if at else 0.0
                low -= gap
                for line in strip.through:
                    line(page, low + (0 if strip.first else gap), low - strip.height)
                for item in strip.draw:
                    item(page, low)
                low -= strip.height

    height = max([least, *(sum(strip.height + (strip.gap if at else 0) for at, strip in enumerate(cell)) for cell in cells)])  # fmt: skip
    return Strip(height + 2 * CELL, [draw], cells=cells)


def cut_down(strip: Strip, room: float) -> tuple[Strip | None, Strip]:
    """Divide a row of a table that is higher than the page. The first part fits into the room."""
    cells = strip.cells or []
    upper: list[list[Strip]] = []
    lower: list[list[Strip]] = []
    for cell in cells:
        used, count = 2 * CELL, 0
        for at, item in enumerate(cell):
            used += item.height + (item.gap if at else 0)
            if used > room:
                break
            count += 1
        upper.append(cell[:count])
        lower.append(cell[count:])
    if not any(upper) or not any(lower):
        return None, strip
    parts = row_of(upper, 0), row_of(lower, 0)
    for part in parts:
        part.through, part.keep = strip.through, False
    return parts
