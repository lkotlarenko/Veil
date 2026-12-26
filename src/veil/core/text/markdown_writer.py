# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Writes blocks as Markdown. Colours, alignment and joined cells have no form there, so they are left out."""

from __future__ import annotations

import re
from collections.abc import Callable

from veil.core.text.blocks import Block, Run

_SPECIAL = re.compile(r"([\\`*\[\]<]|(?<!\w)_|_(?!\w)|~~|==)")
_FIRST = re.compile(r"^(\s*)(#{1,6}(?=\s)|[-+](?=\s)|>|(\d{1,9})([.)])(?=\s)|={3,}\s*$|-{3,}\s*$|\|)")
_SIGNS = (("s", "~~"), ("m", "=="), ("b", "**"), ("i", "*"))


def _plain(text: str) -> str:
    return _SPECIAL.sub(r"\\\1", text)


def _begin(line: str) -> str:
    """Keep the start of a line from meaning something."""

    def mask(found: re.Match[str]) -> str:
        return f"{found[1]}{found[3]}\\{found[4]}" if found[3] else f"{found[1]}\\{found[2]}"

    return _FIRST.sub(mask, line)


def _code(text: str) -> str:
    longest = max((len(ticks) for ticks in re.findall(r"`+", text)), default=0)
    fence = "`" * (longest + 1)
    space = " " if longest or text[:1] == " " else ""
    return f"{fence}{space}{text}{space}{fence}"


class MarkdownWriter:
    """``picture`` returns the address for the key of a picture, or an empty text."""

    def __init__(self, picture: Callable[[str], str] = lambda _key: "") -> None:
        self._picture = picture

    def write(self, blocks: list[Block]) -> str:
        return "\n\n".join(self._parts(blocks)) + "\n" if blocks else ""

    def _parts(self, blocks: list[Block]) -> list[str]:
        parts = []
        other = False
        for before, block in zip([None, *blocks], blocks, strict=False):
            # Another sign begins another list. Otherwise, two lists after each other would become one.
            other = not other if before and before["t"] == block["t"] == "list" else False
            if text := self._list(block, other) if block["t"] == "list" else self._block(block):
                parts.append(text)
        return parts

    def _block(self, block: Block) -> str:
        kind = block["t"]
        if kind == "h":
            return f"{'#' * block['n']} {self.runs(block['r']).replace(chr(10), ' ')}" if block["r"] else ""
        if kind == "pre":
            fence = "`" * max(3, 1 + max((len(ticks) for ticks in re.findall(r"`+", block["x"])), default=0))
            return f"{fence}\n{block['x']}\n{fence}"
        if kind in {"quote", "note"}:
            return "\n".join(
                f"> {line}".rstrip() for line in "\n\n".join(self._parts(block["b"])).split("\n")
            )
        if kind == "table":
            return self._table(block)
        if kind == "img":
            address = self._picture(block["src"])
            words = re.sub(r"[\[\]\\\n]", " ", block.get("alt", "")).strip()
            return f"![{words}]({address})" if address else _plain(words)
        if kind in {"hr", "page"}:
            return "---"
        text = self.runs(block["r"])
        return "\n".join(map(_begin, text.split("\n")))

    def _list(self, block: Block, other: bool) -> str:
        lines = []
        for number, item in enumerate(block["items"], block.get("start", 1)):
            sign = f"{number}{')' if other else '.'}" if block["k"] == "ol" else "*" if other else "-"
            mark = "" if block["k"] != "check" else "[x] " if item.get("on") else "[ ] "
            # A list right below its item needs no empty line. That keeps short lists together.
            parts = self._parts(item["b"])
            inside = parts[0] if parts else ""
            for part, before in zip(item["b"][1:], parts[1:], strict=False):
                inside += ("\n" if part["t"] == "list" else "\n\n") + before
            first, *rest = inside.split("\n")
            lines.append(f"{sign} {mark}{first}".rstrip())
            lines += [f"{' ' * (len(sign) + 1)}{line}".rstrip() for line in rest]
        return "\n".join(lines)

    def _table(self, block: Block) -> str:
        rows = [
            [" ".join(self._parts(cell["b"])).replace("\n", " ").replace("|", "\\|") for cell in row]
            for row in block["rows"]
        ]
        wide = max(map(len, rows))
        rows = [row + [""] * (wide - len(row)) for row in rows]
        lines = [f"| {' | '.join(row)} |" for row in rows]
        return "\n".join([lines[0], f"|{' --- |' * wide}", *lines[1:]])

    def runs(self, runs: list[Run]) -> str:
        text = ""
        for run in runs:
            if isinstance(run, str):
                text += _plain(run)
                continue
            if run.get("br"):
                text += "\\\n"
                continue
            if "img" in run:
                address = self._picture(run["img"])
                text += f"![{run.get('alt', '')}]({address})" if address else ""
                continue
            words = run.get("x", "")
            inside = words.strip()
            if not inside:
                text += words
                continue
            new = _code(inside) if run.get("code") else _plain(inside)
            for look, sign in reversed(_SIGNS):
                if run.get(look):
                    new = f"{sign}{new}{sign}"
            if link := run.get("href"):
                new = f"[{new}]({link.replace('(', '%28').replace(')', '%29')})"
            # Signs only count next to a word, so the spaces go outside.
            text += words[: len(words) - len(words.lstrip())] + new + words[len(words.rstrip()) :]
        return text
