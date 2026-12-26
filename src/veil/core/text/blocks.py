# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The pieces that a formatted text consists of.

A text is a list of blocks, and a block is a small dictionary. Its ``t`` says what it is:

``p`` a paragraph, ``h`` a heading with its level ``n``, ``quote`` and ``note`` with blocks ``b``, ``list`` with ``k``
(``ul``, ``ol`` or ``check``) and ``items``, ``table`` with ``rows`` of cells, ``pre`` with the text ``x``, ``img``,
``hr`` and ``page``, where a new page begins.

Paragraphs and headings have runs ``r``: a text, or a dictionary with the text ``x`` and how it looks. The page builds its
elements from these pieces and from nothing else. So a script cannot hide in a text, wherever the text came from.

Places in a text are counted as browsers do it, in units of UTF-16.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import Any

Block = dict[str, Any]
Run = str | dict[str, Any]
Hit = tuple[int, int, str, str, str]  # From, to, the text before, itself and after.

ALIGN = ("center", "right", "justify")
LISTS = ("ul", "ol", "check")
MARKS = (
    "b",
    "i",
    "u",
    "s",
    "sup",
    "sub",
    "code",
    "sc",
)  # Bold, italic, underlined, struck out, high, low, code, small capitals.
MAX_DEPTH = 12  # Of blocks in blocks.
MAX_BLOCKS = 200_000
AROUND = 60  # Characters that are shown next to what was found.


def units(text: str) -> int:
    """How long a browser says that a text is."""
    return len(text) + sum(1 for char in text if char > "\uffff") if not text.isascii() else len(text)


def inner(block: Block) -> Iterator[list[Block]]:
    """The lists of blocks inside of a block."""
    if "b" in block:
        yield block["b"]
    for item in block.get("items", ()):
        yield item["b"]
    for row in block.get("rows", ()):
        for cell in row:
            yield cell["b"]


def walk(blocks: list[Block]) -> Iterator[Block]:
    """Every block, also those inside of others, in the order in which they are read."""
    for block in blocks:
        yield block
        for more in inner(block):
            yield from walk(more)


def run_text(run: Run) -> str:
    """The text of a run as the browser counts it. What stands above a word counts, too."""
    return run if isinstance(run, str) else f"{run.get('x', '')}{run.get('ruby', '')}"


def joined(runs: list[Run]) -> list[Run]:
    """Put texts next to each other together if they look the same."""
    found: list[Run] = []
    for run in runs:
        last = found[-1] if found else None
        if isinstance(run, str) and isinstance(last, str):
            found[-1] = last + run
        elif isinstance(run, dict) and isinstance(last, dict) and "x" in run and "x" in last and "ruby" not in last and {**run, "x": 0} == {**last, "x": 0}:  # fmt: skip
            found[-1] = {**last, "x": last["x"] + run["x"]}
        else:
            found.append(run)
    return found


def own_text(block: Block) -> str:
    """The text of a block without the blocks inside of it."""
    return str(block["x"]) if block["t"] == "pre" else "".join(map(run_text, block.get("r", ())))


def plain_text(blocks: list[Block]) -> str:
    """The text without any looks, with a line for each paragraph."""
    lines = []
    for block in walk(blocks):
        text = block["x"] if block["t"] == "pre" else "".join(
            "\n" if not isinstance(run, str) and run.get("br") else run if isinstance(run, str) else run.get("x", "") for run in block.get("r", ())
        )  # fmt: skip
        if text.strip():
            lines.append(text)
    return "\n".join(lines)


def length(blocks: list[Block]) -> int:
    return sum(units(own_text(block)) for block in walk(blocks))


def split(blocks: list[Block], most: int, begins: Callable[[Block], bool]) -> Iterator[list[Block]]:
    """Cut a long text into parts of about ``most`` characters, and before every block that ``begins`` one."""
    part: list[Block] = []
    size = 0
    for block in blocks:
        long = sum(units(own_text(item)) for item in walk([block]))
        if part and (begins(block) or size + long > most):
            yield part
            part, size = [], 0
        part.append(block)
        size += long
    if part:
        yield part


def find_in(text: str, words: str, most: int, start: int = 0) -> list[Hit]:
    """Look for ``words``. Return where they begin and end, and the text before, itself and after."""
    # Only a few letters change their length here. Then their places would be wrong, so such a text is compared as it is.
    small = next((form for form in (text.casefold(), text.lower()) if len(form) == len(text)), text)
    wanted = words.casefold()
    found: list[Hit] = []
    place = small.find(wanted) if wanted else -1
    while place >= 0 and len(found) < most:
        end = place + len(wanted)
        first = start + units(text[:place])
        found.append((first, first + units(text[place:end]), text[max(0, place - AROUND) : place], text[place:end], text[end : end + AROUND]))  # fmt: skip
        place = small.find(wanted, end)
    return found


def find(blocks: list[Block], words: str, most: int) -> list[Hit]:
    """Look for ``words`` in one part of a text."""
    found: list[Hit] = []
    at = 0
    for block in walk(blocks):
        text = own_text(block)
        found += find_in(text, words, most - len(found), at)
        at += units(text)
        if len(found) >= most:
            break
    return found
