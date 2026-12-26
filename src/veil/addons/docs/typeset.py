# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Sets a document into pages: lines, lists, tables and pictures. Only the locked-in helper uses this.

Everything becomes a row of strips, one below the other. A strip has a height and knows how to draw itself, so that
a new page can begin between any two of them.
"""

from __future__ import annotations

import io
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from typing import Any

import pypdfium2 as pdfium
from PIL import Image

from veil.addons.docs.formats.common import Document, Picture, grid
from veil.addons.docs.formats.docx_writer import HEADINGS
from veil.addons.docs.letters import COMPLEX, RIGHT, STRONG, Colour, Face, Pen, colour, ellipse
from veil.core.media.picture_worker import Refused
from veil.core.text.blocks import Block, Run
from veil.core.text.colours import INKS, PAINTS

MAX_PAGES = 3000
BLACK, GRAY, LIGHT, LINK = colour("1c1f1e"), colour("8a918f"), colour("f2f2f2"), colour("0a6157")
LEADING = 1.35
_STEP = 20.0  # Points that a list or quote moves to the right.
_CELL = 5.0
# Chinese, Japanese and Korean can begin a new line after nearly every sign.
_FREE = r"\u2e80-\u2fdf\u3040-\u30ff\u3100-\u9fff\uac00-\ud7af\uf900-\ufaff\uff00-\uffef"
_CHUNKS = re.compile(rf"\s+|[{_FREE}][、。，．」』）！？ー]*|[^\s{_FREE}\-/]*[\-/]+|[^\s{_FREE}\-/]+")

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


class Typesetter:
    def __init__(
        self, document: Document, pictures: Mapping[str, Picture], result: pdfium.PdfDocument
    ) -> None:
        self._look = document.look
        self._blocks = document.blocks
        self._pictures = pictures
        self._result = result
        self._pen = Pen(result)
        self._size = float(self._look.size)
        self._wide, self._high = self._look.page
        self._edge = self._look.edge
        self._room = self._high - 2 * self._edge

    def run(self) -> set[str]:
        """Write the pages. Return the letters that this computer cannot show."""
        try:
            strips = self._stack(self._blocks, self._edge, self._wide - 2 * self._edge)
            self._pages(strips)
            return self._pen.missing
        finally:
            self._pen.close()

    # --- Pages ---

    def _pages(self, strips: list[Strip]) -> None:
        page = self._result.new_page(self._wide, self._high)
        number, top, fresh = 1, self._high - self._edge, True
        waiting = list(reversed(strips))

        def turn() -> None:
            nonlocal page, number, top, fresh
            self._end(page, number)
            if number >= MAX_PAGES:
                raise Refused("crowded")
            page = self._result.new_page(self._wide, self._high)
            number, top, fresh = number + 1, self._high - self._edge, True

        while waiting:
            strip = waiting.pop()
            if strip.breaks:
                turn()
                continue
            left = top - self._edge
            gap = 0.0 if fresh else strip.gap
            need = strip.height + gap
            at = len(waiting) - 1
            follows = strip
            while follows.keep and at >= 0 and need < self._room and not waiting[at].breaks:
                follows = waiting[at]
                need += follows.gap + (
                    min(follows.height, 3 * self._size) if follows.cells else follows.height
                )
                at -= 1
            worth = fresh or (strip.height > self._room * 0.6 and left - gap > self._room * 0.15)
            if need > left + 0.01 and strip.cells and worth and (not fresh or strip.height > left):
                upper, lower = _cut(strip, left - gap)
                if upper is not None:
                    waiting += [lower, upper]
                    continue
            if need > left + 0.01 and not fresh:
                waiting.append(strip)
                turn()
                continue
            top -= gap
            for line in strip.through:
                line(page, top + (0 if strip.first else gap), top - strip.height)
            for draw in strip.draw:
                draw(page, top)
            top -= strip.height
            fresh = False
        self._end(page, number)

    def _end(self, page: pdfium.PdfPage, number: int) -> None:
        if self._look.numbers:
            words, size = str(number), self._size * 0.85
            wide = self._pen.width(words, Face(self._look.face), size)
            self._pen.text(page, words, (self._wide - wide) / 2, self._edge / 2 - size / 3, size, Face(self._look.face), GRAY)  # fmt: skip
        page.gen_content()
        page.close()

    # --- Blocks ---

    def _stack(self, blocks: Iterable[Block], x: float, wide: float, tight: bool = False) -> list[Strip]:
        wide = max(wide, 3 * self._size)
        strips: list[Strip] = []
        for block in blocks:
            made = self._block(block, x, wide)
            if made and strips and not made[0].breaks:
                made[0].gap = max(made[0].gap, self._size * (0.25 if tight else 0.6))
            strips += made
        return strips

    def _block(self, block: Block, x: float, wide: float) -> list[Strip]:
        kind = block["t"]
        if kind == "p":
            return self._lines(
                block["r"], Look(self._size, Face(self._look.face)), x, wide, block.get("al", "")
            )
        if kind == "h":
            size = self._size * HEADINGS[block["n"] - 1]
            lines = self._lines(
                block["r"], Look(size, Face(self._look.face, bold=True)), x, wide, block.get("al", "")
            )
            for line in lines:
                line.keep = True
            lines[0].gap = size * 0.7
            return lines
        if kind == "pre":
            return self._code(block["x"], x, wide)
        if kind in {"quote", "note"}:
            inside = self._stack(block["b"], x + _STEP, wide - _STEP)
            for at, strip in enumerate(inside):
                strip.first = strip.first and not at
                strip.through.append(lambda page, top, low: self._pen.box(page, x + 4, low, 2.5, top - low, colour("bbbbbb")))  # fmt: skip
            return inside
        if kind == "list":
            return self._list(block, x, wide)
        if kind == "table":
            return self._table(block, x, wide)
        if kind == "img":
            return self._picture(block, x, wide)
        if kind == "page":
            return [Strip(0, breaks=True)]
        return [Strip(self._size, [lambda page, top: self._pen.box(page, x, top - self._size / 2, wide, 0.75, GRAY)])]  # fmt: skip

    def _code(self, text: str, x: float, wide: float) -> list[Strip]:
        look = Look(self._size * 0.88, Face("mono"))
        found: list[Strip] = []
        for line in text.expandtabs(4).split("\n"):
            # Spaces at the beginning of a line count here.
            words = line.lstrip(" ")
            deep = min(self._pen.width(" " * (len(line) - len(words)), look.face, look.size), wide / 2)
            found += self._lines([words], look, x + 6 + deep, wide - 12 - deep, "")
        for at, strip in enumerate(found):
            strip.first = not at
            strip.gap = 0
            strip.draw.insert(0, lambda page, top, high=strip.height: self._pen.box(page, x, top - high - 0.3, wide, high + 0.6, LIGHT))  # type: ignore[misc]  # fmt: skip
        return found

    def _list(self, block: Block, x: float, wide: float) -> list[Strip]:
        found: list[Strip] = []
        numbers = block["k"] == "ol"
        first = block.get("start", 1)
        look = Look(self._size, Face(self._look.face))
        step = max(_STEP, self._pen.width(f"{first + len(block['items'])}.", look.face, look.size) + 6) if numbers else _STEP  # fmt: skip
        for number, item in enumerate(block["items"], first):
            inside = self._stack(item["b"] or [{"t": "p", "r": []}], x + step, wide - step, True)
            if not inside:
                continue
            if found and not inside[0].breaks:
                inside[0].gap = max(inside[0].gap, self._size * 0.25)
            sign = next((strip for strip in inside if not strip.breaks), None)
            if sign is not None:
                sign.draw.append(self._sign(block["k"], number, bool(item.get("on")), x + step, look))
            found += inside
        return found

    def _sign(self, kind: str, number: int, on: bool, x: float, look: Look) -> Draw:
        size = self._size

        def draw(page: pdfium.PdfPage, top: float) -> None:
            base = top - _base(size)
            if kind == "ol":
                words = f"{number}."
                self._pen.text(
                    page, words, x - 6 - self._pen.width(words, look.face, size), base, size, look.face, BLACK
                )
            elif kind == "ul":
                self._pen.shape(page, ellipse(x - 12, base + size * 0.18, size * 0.34, size * 0.34), BLACK)
            else:
                side, left = size * 0.8, x - 7 - size * 0.8
                self._pen.box(page, left, base - size * 0.06, side, side, None, BLACK, 0.8)
                if on:
                    low = base - size * 0.06
                    self._pen.shape(page, [(left + side * 0.2, low + side * 0.5), (left + side * 0.42, low + side * 0.25), (left + side * 0.8, low + side * 0.75)], None, BLACK, 1.2, False)  # fmt: skip

        return draw

    def _picture(self, block: Block, x: float, wide: float) -> list[Strip]:
        picture = self._pictures.get(block["src"])
        if picture is None:
            return self._lines([block["alt"]], Look(self._size, Face(self._look.face, italic=True)), x, wide, "") if block.get("alt") else []  # fmt: skip
        across, high = picture.placed(block, wide, self._room)
        left = x + (wide - across) * {"center": 0.5, "right": 1.0}.get(block.get("al", ""), 0.0)

        def draw(page: pdfium.PdfPage, top: float) -> None:
            content: Image.Image | bytes = picture.data
            if picture.kind != "jpg":
                with Image.open(io.BytesIO(picture.data), formats=["PNG", "GIF"]) as image:
                    see_through = "A" in image.mode or "transparency" in image.info
                    content = image.convert("RGBA" if see_through else "RGB")
            self._pen.picture(page, content, left, top - high, across, high)

        return [Strip(high, [draw])]

    def _table(self, block: Block, x: float, wide: float) -> list[Strip]:
        rows, columns = grid(block["rows"])
        lengths = [1.0] * columns
        for row in rows:  # Columns with more in them get more room.
            for column, cell, span in row:
                if cell is not None:
                    long = min(60.0, max((_long(inside) for inside in cell["b"]), default=1.0)) / span
                    lengths[column : column + span] = [
                        max(old, long) for old in lengths[column : column + span]
                    ]
        least = min(wide / columns, 5 * self._size)
        rest, total = wide - least * columns, sum(lengths)
        widths = [least + rest * length / total for length in lengths]
        lefts = [x + sum(widths[:column]) for column in range(columns + 1)]
        found: list[Strip] = []
        for at, row in enumerate(rows):
            cells: list[list[Strip]] = []
            lines: list[tuple[float, float, bool, bool, bool]] = []
            for column, cell, span in row:
                left, right = lefts[column], lefts[min(columns, column + span)]
                goes_on = at + 1 < len(rows) and any(place == column and other is None for place, other, _ in rows[at + 1])  # fmt: skip
                lines.append((left, right, bool(cell and cell.get("h")), cell is None, goes_on))
                cells.append(
                    self._stack(cell["b"], left + _CELL, right - left - 2 * _CELL, True) if cell else []
                )
            strip = _row(cells, self._size * LEADING)
            strip.gap = 0
            strip.keep = any(line[2] for line in lines)
            strip.through.append(self._borders(lines))
            found.append(strip)
        return found

    def _borders(
        self, lines: list[tuple[float, float, bool, bool, bool]]
    ) -> Callable[[pdfium.PdfPage, float, float], None]:
        def draw(page: pdfium.PdfPage, top: float, low: float) -> None:
            for left, right, head, begun, goes_on in lines:
                if head:
                    self._pen.box(page, left, low, right - left, top - low, LIGHT)
                corners = [(left, low), (left, top), (right, top), (right, low), (left, low)]
                for at, wanted in enumerate((True, not begun, True, not goes_on)):
                    if wanted:
                        self._pen.shape(page, corners[at : at + 2], None, GRAY, 0.6, False)

        return draw

    # --- Lines ---

    def _words(self, runs: list[Run], usual: Look) -> list[Word | None]:
        """Split runs where a line can end. ``None`` is a new line that somebody wanted."""
        found: list[Word | None] = []
        open_end = False  # The next text belongs to the word before.
        for run in runs:
            if isinstance(run, dict) and run.get("br"):
                found.append(None)
                open_end = False
                continue
            if isinstance(run, dict) and "x" not in run:
                continue
            words, look = (run, usual) if isinstance(run, str) else (run["x"], self._dressed(run, usual))
            for chunk in _CHUNKS.findall(words.replace("\t", "    ")):
                parts = [(chunk, look, self._pen.width(chunk, look.face, look.size))]
                if isinstance(run, dict) and run.get("sc"):
                    parts = self._small_capitals(chunk, look)
                last = found[-1] if found else None
                space = chunk.isspace()
                if (
                    open_end
                    and not space
                    and last is not None
                    and not last.space
                    and not re.match(f"[{_FREE}]", chunk)
                ):
                    last.parts += parts
                else:
                    found.append(Word(parts, space))
                open_end = not space and not re.search(rf"[{_FREE}\-/]$", chunk)
        return found

    def _small_capitals(self, text: str, look: Look) -> list[tuple[str, Look, float]]:
        small = replace(look, size=look.size * 0.8)
        parts = []
        for piece in re.findall(r"[^\W\d_A-Z]+|[\W\d_A-Z]+", text):
            lower = piece != piece.upper()
            here = small if lower else look
            words = piece.upper() if lower else piece
            parts.append((words, here, self._pen.width(words, here.face, here.size)))
        return parts

    @staticmethod
    def _dressed(run: dict[str, Any], usual: Look) -> Look:
        face = Face("mono" if run.get("code") else usual.face.kind, usual.face.bold or bool(run.get("b")), usual.face.italic or bool(run.get("i")))  # fmt: skip
        size = usual.size * (0.92 if run.get("code") else 1)
        rise = 0.0
        if run.get("sup") or run.get("sub"):
            rise = size * (0.36 if run.get("sup") else -0.14)
            size *= 0.66
        address = run.get("href", "")
        ink = colour(INKS[run["c"]]) if run.get("c") in INKS else LINK if address else usual.ink
        paint = colour(PAINTS[run["m"]]) if run.get("m") in PAINTS else None
        return Look(size, face, ink, paint, rise, bool(run.get("u") or address), bool(run.get("s")), address)

    def _lines(self, runs: list[Run], usual: Look, x: float, wide: float, align: str) -> list[Strip]:
        text = "".join(run if isinstance(run, str) else run.get("x", "") for run in runs)
        first = STRONG.search(text)
        backwards = bool(first and RIGHT.match(first[0]))
        lines: list[tuple[list[Word], bool]] = []
        line: list[Word] = []
        used = 0.0
        for word in self._words(runs, usual):
            if word is None:
                lines.append((line, True))
                line, used = [], 0.0
                continue
            if word.space:
                if line:
                    line.append(word)
                    used += word.width
                continue
            for part in self._fitting(word, wide):
                if line and used + part.width > wide + 0.01:
                    lines.append((line, False))
                    line, used = [], 0.0
                line.append(part)
                used += part.width
        lines.append((line, True))
        return [self._line(words, usual, x, wide, align, last, backwards) for words, last in lines]

    def _fitting(self, word: Word, wide: float) -> list[Word]:
        """Cut a word that is longer than a line, such as an address."""
        if word.width <= wide:
            return [word]
        found: list[Word] = []
        now: list[tuple[str, Look, float]] = []
        used = 0.0
        for text, look, _ in word.parts:
            begin = 0
            for at in range(len(text)):
                width = self._pen.width(text[begin : at + 1], look.face, look.size)
                if used + width > wide and (now or at > begin):
                    if at > begin:
                        now.append(
                            (text[begin:at], look, self._pen.width(text[begin:at], look.face, look.size))
                        )
                    found.append(Word(now))
                    now, used, begin = [], 0.0, at
            rest = text[begin:]
            now.append((rest, look, self._pen.width(rest, look.face, look.size)))
            used += now[-1][2]
        return [*found, Word(now)]

    def _line(self, words: list[Word], usual: Look, x: float, wide: float, align: str, last: bool, backwards: bool) -> Strip:  # fmt: skip
        while words and words[-1].space:
            words.pop()
        size = max([usual.size, *(look.size for word in words for _, look, _ in word.parts if not look.rise)])
        strip = Strip(size * LEADING)
        if not words:
            return strip
        used = sum(word.width for word in words)
        spaces = sum(word.space for word in words)
        more = (wide - used) / spaces if align == "justify" and not last and spaces and used < wide else 0.0
        side = align or ("right" if backwards else "")
        left = x if more else x + max(0.0, wide - used) * {"center": 0.5, "right": 1.0}.get(side, 0.0)
        parts = _merged(words, more)
        if backwards:
            parts = _backwards(parts)

        def draw(page: pdfium.PdfPage, top: float) -> None:
            base = top - _base(size)
            at = left
            for text, look, width in parts:
                if look.paint:
                    self._pen.box(page, at, base - look.size * 0.25, width, look.size * 1.2, look.paint)
                self._pen.text(page, text, at, base + look.rise, look.size, look.face, look.ink)
                thick = max(0.5, look.size * 0.06)
                if look.under and text.strip():
                    self._pen.box(page, at, base - look.size * 0.14, width, thick, look.ink)
                if look.through and text.strip():
                    self._pen.box(page, at, base + look.rise + look.size * 0.26, width, thick, look.ink)
                if look.address and text.strip():
                    self._pen.link(page, look.address, at, base - look.size * 0.25, width, look.size * 1.2)
                at += width

        strip.draw.append(draw)
        return strip


def _base(size: float) -> float:
    """How far below the upper edge of a line its letters stand."""
    return size * 1.02


def _long(block: Block) -> float:
    """About how many letters a block needs next to each other."""
    if "r" in block:
        return 3.0 + sum(len(run) if isinstance(run, str) else len(run.get("x", "")) for run in block["r"])
    return 40.0 if block["t"] in {"img", "table", "pre", "list"} else 10.0


def _merged(words: list[Word], more: float) -> list[tuple[str, Look, float]]:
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


def _backwards(parts: list[tuple[str, Look, float]]) -> list[tuple[str, Look, float]]:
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


def _row(cells: list[list[Strip]], least: float) -> Strip:
    """Put the strips of cells next to each other into one."""

    def draw(page: pdfium.PdfPage, top: float) -> None:
        for cell in cells:
            low = top - _CELL
            for at, strip in enumerate(cell):
                gap = strip.gap if at else 0.0
                low -= gap
                for line in strip.through:
                    line(page, low + (0 if strip.first else gap), low - strip.height)
                for item in strip.draw:
                    item(page, low)
                low -= strip.height

    height = max([least, *(sum(strip.height + (strip.gap if at else 0) for at, strip in enumerate(cell)) for cell in cells)])  # fmt: skip
    return Strip(height + 2 * _CELL, [draw], cells=cells)


def _cut(strip: Strip, room: float) -> tuple[Strip | None, Strip]:
    """Divide a row of a table that is higher than the page. The first part fits into the room."""
    cells = strip.cells or []
    upper: list[list[Strip]] = []
    lower: list[list[Strip]] = []
    for cell in cells:
        used, count = 2 * _CELL, 0
        for at, item in enumerate(cell):
            used += item.height + (item.gap if at else 0)
            if used > room:
                break
            count += 1
        upper.append(cell[:count])
        lower.append(cell[count:])
    if not any(upper) or not any(lower):
        return None, strip
    parts = _row(upper, 0), _row(lower, 0)
    for part in parts:
        part.through, part.keep = strip.through, False
    return parts
