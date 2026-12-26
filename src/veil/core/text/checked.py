# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Takes over a text that a browser sends. The result only has the pieces that blocks.py describes, and nothing else."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from veil.core.amounts import is_number
from veil.core.errors import Problem
from veil.core.text.blocks import ALIGN, LISTS, MARKS, MAX_DEPTH, Block, Run, joined
from veil.core.text.colours import INKS, PAINTS

MAX_RUN = 200_000
MAX_ADDRESS = 2000
_ADDRESS = re.compile(r"(?:https?://|mailto:)[^\s<>\"'\\\x00-\x1f]+", re.IGNORECASE)
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff\ud800-\udfff]")


def web_link(address: str) -> str:
    """An address outside, or nothing. A text never leads to scripts or files."""
    address = address.strip()
    return address if len(address) <= MAX_ADDRESS and _ADDRESS.fullmatch(address) else ""


def clean_text(value: object, most: int = MAX_RUN) -> str:
    return _CONTROL.sub("", value)[:most] if isinstance(value, str) else ""


class Checker:
    """``picture`` says whether a picture belongs to the text. ``blocks`` and ``letters`` are the most that it may have."""

    def __init__(self, picture: Callable[[str], bool], blocks: int, letters: int) -> None:
        self._picture = picture
        self._blocks = blocks
        self._letters = letters

    def check(self, blocks: object) -> list[Block]:
        return self._list(blocks, 0)

    def _list(self, blocks: object, depth: int) -> list[Block]:
        if not isinstance(blocks, list) or depth > MAX_DEPTH:
            return []
        return [block for item in blocks if (block := self._block(item, depth))]

    def _count(self, letters: int = 0) -> None:
        self._blocks -= 1
        self._letters -= letters
        if self._blocks < 0 or self._letters < 0:
            raise Problem("This text is too long for one document. Split it into two.", status=413)

    def _block(self, given: object, depth: int) -> Block | None:
        if not isinstance(given, dict):
            return None
        kind = str(given.get("t"))
        block: Block = {"t": kind}
        if kind in {"p", "h"}:
            block["r"] = self._runs(given.get("r"))
            if kind == "h":
                block["n"] = _whole(given.get("n"), 1, 6) or 1
        elif kind == "pre":
            block["x"] = clean_text(given.get("x"))
            self._count(len(block["x"]))
        elif kind in {"quote", "note"}:
            block["b"] = self._list(given.get("b"), depth + 1)
        elif kind == "list":
            block["k"] = given.get("k") if given.get("k") in LISTS else "ul"
            items = given.get("items")
            block["items"] = [
                {"b": self._list(item.get("b"), depth + 1), **({"on": 1} if item.get("on") else {})}
                for item in (items if isinstance(items, list) else ())
                if isinstance(item, dict)
            ]
            if block["k"] == "ol" and (start := _whole(given.get("start"), 2, 99_999)):
                block["start"] = start
            if not block["items"]:
                return None
        elif kind == "table":
            block["rows"] = self._rows(given.get("rows"), depth)
            if not block["rows"]:
                return None
        elif kind == "img":
            key = given.get("src")
            if not isinstance(key, str) or not self._picture(key):
                return None
            block["src"] = key
            if words := clean_text(given.get("alt"), 500).strip():
                block["alt"] = words
            for name, most in (
                ("w", 100_000),
                ("h", 100_000),
                ("p", 100),
            ):  # Points, and a part of the line in percent.
                if value := _whole(given.get(name), 1, most):
                    block[name] = value
        elif kind not in {"hr", "page"}:
            return None
        self._count()
        if given.get("al") in ALIGN and kind in {"p", "h", "img"}:
            block["al"] = given["al"]
        return block

    def _rows(self, rows: object, depth: int) -> list[list[Block]]:
        found = []
        for row in rows if isinstance(rows, list) else ():
            cells = []
            for cell in row[:100] if isinstance(row, list) else ():
                if not isinstance(cell, dict):
                    continue
                new: Block = {"b": self._list(cell.get("b"), depth + 1)}
                if cell.get("h"):
                    new["h"] = 1
                for name in ("cs", "rs"):
                    if span := _whole(cell.get(name), 2, 100):
                        new[name] = span
                self._count()
                cells.append(new)
            if cells:
                found.append(cells)
        return found

    def _runs(self, runs: object) -> list[Run]:
        found: list[Run] = []
        for run in runs if isinstance(runs, list) else ():
            if isinstance(run, str):
                run = {"x": run}
            if not isinstance(run, dict):
                continue
            if run.get("br"):
                found.append({"br": 1})
                continue
            words = clean_text(run.get("x"))
            if not words:
                continue
            self._count(len(words))
            self._blocks += 1
            look: dict[str, Any] = {name: 1 for name in MARKS if run.get(name)}
            if (ink := str(run.get("c"))) in INKS:
                look["c"] = ink
            if (paint := str(run.get("m"))) in PAINTS:
                look["m"] = paint
            if isinstance(run.get("href"), str) and (address := web_link(run["href"])):
                look["href"] = address
            found.append({"x": words, **look} if look else words)
        return joined(found)


def _whole(value: object, least: int, most: int) -> int:
    """A whole number between two others, or 0."""
    if not is_number(value) or not least <= value <= most:
        return 0
    return round(value)
