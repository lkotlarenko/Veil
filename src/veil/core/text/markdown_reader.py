# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Turns Markdown into blocks. HTML inside of it is shown as text and never read as markup."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from veil.core.text.blocks import MAX_BLOCKS, MAX_DEPTH, Block, Run, joined

# None of these patterns looks at the same signs again and again, whatever a text looks like.
_HEADING = re.compile(r" {0,3}(#{1,6})([ \t].*)?")
_FENCE = re.compile(r" {0,3}(`{3,}|~{3,})[^`]*")
_RULE = re.compile(r" {0,3}(?:(?:\*[ \t]*){3,}|(?:-[ \t]*){3,}|(?:_[ \t]*){3,})")
_ITEM = re.compile(r"( {0,8})([-*+]|\d{1,9}[.)])(?:[ \t]+(.*)|[ \t]*)")
_CHECK = re.compile(r"\[([ xX])\][ \t]+(.*)")
_QUOTE = re.compile(r" {0,3}> ?(.*)")
_ROW = re.compile(r"\|?:?-+:?(?:\|:?-+:?)*\|?")
_UNDER = re.compile(r" {0,3}(=+|-+)[ \t]*")
_MARK = re.compile(
    r"\\(?P<plain>[!-/:-@\[-`{-~])"
    # Other rows of ticks than the ones around it may stand in a code.
    r"|(?P<fence>(?<!`)`{1,3}(?!`))(?P<code>(?:[^`]|(?<!`)(?!(?P=fence)(?!`))`{1,20}(?!`)){1,5000}?)(?P=fence)(?!`)"
    r"|(?P<picture>!?)\[(?P<label>[^\[\]]{0,1000})\]\((?P<address><[^<>]{0,2000}>|[^\s()]{0,2000})(?:[ \t]+(?:\"[^\"]{0,500}\"|'[^']{0,500}'))?\)"
    r"|<(?P<auto>https?://[^\s<>]{1,2000})>"
    r"|(?P<sign>\*\*\*|\*\*|\*|___|__|_|~~|==)",
    re.S,
)
_SIGNS: dict[str, tuple[str, ...]] = {"***": ("b", "i"), "___": ("b", "i"), "**": ("b",), "__": ("b",), "*": ("i",), "_": ("i",), "~~": ("s",), "==": ("m",)}  # fmt: skip


class MarkdownReader:
    def __init__(
        self, link: Callable[[str], str], picture: Callable[[str], str] = lambda _address: ""
    ) -> None:
        self._link = link
        self._picture = picture
        self._count = 0

    def read(self, text: str) -> list[Block]:
        return self._blocks(
            text.replace("\r\n", "\n").replace("\r", "\n").replace("\0", "").expandtabs(4).split("\n"), 0
        )

    def _blocks(self, lines: list[str], depth: int) -> list[Block]:
        blocks: list[Block] = []
        words: list[str] = []
        at = 0

        def end() -> None:
            if words:
                blocks.append({"t": "p", "r": self.runs("\n".join(words))})
                self._count += 1
                words.clear()

        while at < len(lines) and self._count < MAX_BLOCKS:
            line = lines[at]
            at += 1
            if not line.strip():
                end()
            elif fence := _FENCE.fullmatch(line):
                end()
                inside = []
                while at < len(lines) and not re.fullmatch(
                    rf" {{0,3}}{re.escape(fence[1][0])}{{{len(fence[1])},}}[ \t]*", lines[at]
                ):
                    inside.append(lines[at])
                    at += 1
                at += 1
                blocks.append({"t": "pre", "x": "\n".join(inside)})
            elif heading := _HEADING.fullmatch(line):
                end()
                words_of = (heading[2] or "").strip(" \t")
                without = words_of.rstrip("#")
                blocks.append(
                    {
                        "t": "h",
                        "n": len(heading[1]),
                        "r": self.runs(without.strip(" \t") if without[-1:] in {"", " ", "\t"} else words_of),
                    }
                )
            elif words and (under := _UNDER.fullmatch(line)):
                text = "\n".join(words)
                words.clear()
                blocks.append({"t": "h", "n": 1 if under[1][0] == "=" else 2, "r": self.runs(text)})
            elif _RULE.fullmatch(line):
                end()
                blocks.append({"t": "hr"})
            elif _QUOTE.fullmatch(line) and depth < MAX_DEPTH:
                end()
                inside = [line]
                while (
                    at < len(lines)
                    and lines[at].strip()
                    and (_QUOTE.fullmatch(lines[at]) or not _starts(lines[at]))
                ):
                    inside.append(lines[at])
                    at += 1
                blocks.append(
                    {
                        "t": "quote",
                        "b": self._blocks(
                            [quote[1] if (quote := _QUOTE.fullmatch(row)) else row for row in inside],
                            depth + 1,
                        ),
                    }
                )
            elif (item := _ITEM.fullmatch(line)) and depth < MAX_DEPTH and not (words and not item[3]):
                end()
                block, at = self._list(lines, at - 1, depth, item)
                blocks.append(block)
            elif (
                "|" in line
                and not words
                and at < len(lines)
                and "|" in lines[at]
                and _ROW.fullmatch(lines[at].replace(" ", "").replace("\t", ""))
            ):
                block, at = self._table(lines, at - 1)
                blocks.append(block)
            else:
                words.append(line.strip(" ") if not line.endswith("  ") else line.strip(" ") + "  ")
            self._count += 1
        end()
        return [block for block in blocks if block["t"] not in {"p", "h"} or block["r"]]

    def _list(self, lines: list[str], at: int, depth: int, first: re.Match[str]) -> tuple[Block, int]:
        numbers = first[2][-1] in ".)"
        block: Block = {"t": "list", "k": "ol" if numbers else "ul", "items": []}
        if numbers and int(first[2][:-1]) > 1:
            block["start"] = int(first[2][:-1])
        while at < len(lines):
            item = _ITEM.fullmatch(lines[at])
            if (
                item is None
                or item[2][-1] != first[2][-1]  # Another sign begins another list.
                or len(item[1]) > len(first[1]) + 1
                or _RULE.fullmatch(lines[at])
            ):
                break
            inside = [item[3] or ""]
            deep = len(item[1]) + len(item[2]) + 1
            at += 1
            while at < len(lines):
                line = lines[at]
                indent = len(line) - len(line.lstrip(" "))
                if not line.strip():
                    following = next((row for row in lines[at + 1 : at + 3] if row.strip()), "")
                    if len(following) - len(following.lstrip(" ")) < deep:
                        break
                    inside.append("")
                elif indent >= min(deep, len(item[1]) + 2):
                    inside.append(line[min(indent, deep) :])
                elif _starts(line) or not inside[-1]:
                    break
                else:
                    inside.append(line.strip(" "))
                at += 1
            entry: dict[str, Any] = {}
            if check := _CHECK.fullmatch(inside[0]):
                block["k"] = "check"
                inside[0] = check[2]
                if check[1] in "xX":
                    entry["on"] = 1
            entry["b"] = self._blocks(inside, depth + 1)
            block["items"].append(entry)
            while (
                at < len(lines)
                and not lines[at].strip()
                and at + 1 < len(lines)
                and _ITEM.fullmatch(lines[at + 1])
            ):
                at += 1
        return block, at

    def _table(self, lines: list[str], at: int) -> tuple[Block, int]:
        rows = []
        head = at
        while at < len(lines) and "|" in lines[at]:
            if at != head + 1:
                cells = re.split(r"(?<!\\)\|", lines[at].strip().removeprefix("|").removesuffix("|"))[:100]
                rows.append(
                    [
                        {
                            "b": [{"t": "p", "r": runs}]
                            if (runs := self.runs(cell.strip().replace("\\|", "|")))
                            else [],
                            **({"h": 1} if at == head else {}),
                        }
                        for cell in cells
                    ]
                )
            at += 1
        return {"t": "table", "rows": rows}, at

    def runs(self, text: str, looks: tuple[str, ...] = (), href: str = "") -> list[Run]:
        """Read what stands in a line."""
        found: list[Run] = []
        opened = self._pairs(text)
        now = list(looks)
        at = 0

        def add(words: str, **more: Any) -> None:
            for number, line in enumerate(re.split(r"  \n|\\\n", words)):
                if number:
                    found.append({"br": 1})
                line = line.replace("\n", " ")
                if not line:
                    continue
                look: dict[str, Any] = (
                    {name: "yellow" if name == "m" else 1 for name in now}
                    | ({"href": href} if href else {})
                    | more
                )
                found.append({"x": line, **look} if look else line)

        for mark in _MARK.finditer(text):
            if mark.start() < at:
                continue
            if mark["sign"] and mark.start() not in opened:
                continue
            add(text[at : mark.start()])
            at = mark.end()
            if mark["plain"]:
                add(mark["plain"])
            elif mark["fence"]:
                add(mark["code"].strip() or mark["code"], code=1)
            elif mark["auto"]:
                target = self._link(mark["auto"])
                add(mark["auto"], **({"href": target} if target else {}))
            elif mark["sign"]:
                for look in _SIGNS[mark["sign"]]:
                    if opened[mark.start()]:
                        now.append(look)
                    elif look in now:
                        now.remove(look)
            else:
                address = mark["address"].removeprefix("<").removesuffix(">")
                if mark["picture"]:
                    if key := self._picture(address):
                        found.append({"img": key, **({"alt": mark["label"]} if mark["label"] else {})})
                    else:
                        add(mark["label"])
                elif not href:
                    found += self.runs(mark["label"], tuple(now), self._link(address))
        add(text[at:])
        return joined(found)

    @staticmethod
    def _pairs(text: str) -> dict[int, bool]:
        """Find the signs that belong together. The value says whether one opens."""
        waiting: dict[str, int] = {}
        pairs: dict[int, bool] = {}
        for mark in _MARK.finditer(text):
            sign = mark["sign"]
            if not sign:
                continue
            before, after = text[mark.start() - 1 : mark.start()], text[mark.end() : mark.end() + 1]
            closes = bool(before.strip()) and not (sign[0] == "_" and after.isalnum())
            opens = bool(after.strip()) and not (sign[0] == "_" and before.isalnum())
            if closes and sign in waiting:
                pairs[waiting.pop(sign)], pairs[mark.start()] = True, False
            elif opens:
                waiting[sign] = mark.start()
        return pairs


def _starts(line: str) -> bool:
    """Whether a line begins something new, even without an empty line before it."""
    return bool(
        _ITEM.fullmatch(line)
        or _HEADING.fullmatch(line)
        or _FENCE.fullmatch(line)
        or _RULE.fullmatch(line)
        or _QUOTE.fullmatch(line)
    )
