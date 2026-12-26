# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Reads the few things in a style sheet that carry meaning: italics, bold, alignment and what is hidden.

Everything else is left out. Names, addresses and values of a sheet never go anywhere else.
"""

from __future__ import annotations

import re

MAX_SHEET = 1024**2
MAX_RULES = 10_000
MAX_VALUE = 200
_COMMENT = re.compile(r"/\*.*?(?:\*/|\Z)", re.S)
_SIMPLE = re.compile(r"([a-zA-Z][a-zA-Z0-9]*)?(?:\.([\w-]+))?")
_SPACE = " \t\n\r\f"

Look = dict[str, object]


def declared(text: str) -> Look:
    """What the inside of a rule, or the attribute ``style``, says about the look of a text."""
    look: Look = {}
    for declaration in text[:20_000].split(";"):
        name, _, value = declaration.partition(":")
        name, value = (
            name.strip().lower(),
            value.strip().lower().removesuffix("!important").strip()[:MAX_VALUE],
        )
        if not value:
            continue
        if name == "font-style":
            look["i"] = value in {"italic", "oblique"}
        elif name == "font-weight":
            look["b"] = value in {"bold", "bolder"} or (value.isdigit() and int(value) >= 600)
        elif name in {"text-decoration", "text-decoration-line"}:
            look["u"], look["s"] = "underline" in value, "line-through" in value
        elif name == "vertical-align" and value in {"super", "sub", "baseline"}:
            look["sup"], look["sub"] = value == "super", value == "sub"
        elif name in {"font-variant", "font-variant-caps"}:
            look["sc"] = "small-caps" in value
        elif name == "text-align" and value in {"center", "right", "justify", "left", "start", "end"}:
            look["al"] = (
                value if value in {"center", "right", "justify"} else "right" if value == "end" else ""
            )
        elif name == "display":
            look["hidden"] = value == "none"
        elif name in {"page-break-before", "break-before"}:
            look["page"] = value in {"always", "page", "left", "right"}
        elif name == "color":
            look["colour"] = value
        elif name in {"background-color", "background"}:
            look["mark"] = value
    return look


class Sheet:
    """The rules for names and classes. Rules for places, such as “p in a table”, are left out."""

    def __init__(self) -> None:
        self._rules: dict[tuple[str, str], Look] = {}

    def read(self, text: str) -> None:
        text = _COMMENT.sub(" ", text[:MAX_SHEET])
        at = 0
        while len(self._rules) < MAX_RULES:
            begin = text.find("{", at)
            if begin < 0:
                return
            head = text[at:begin].rpartition(";")[2].strip(_SPACE)
            if head.startswith("@"):  # Rules for printing and fonts. They have braces inside.
                at = self._after(text, begin)
                continue
            end = text.find("}", begin)
            if end < 0:
                return
            at = end + 1
            if look := declared(text[begin + 1 : end]):
                for selector in head[:5000].split(","):
                    match = _SIMPLE.fullmatch(selector.strip(_SPACE))
                    if match and match[0]:
                        key = (match[1] or "").lower(), match[2] or ""
                        self._rules[key] = {**self._rules.get(key, {}), **look}

    @staticmethod
    def _after(text: str, begin: int) -> int:
        depth, at = 0, begin
        while True:
            opened, closed = text.find("{", at), text.find("}", at)
            if closed < 0:
                return len(text)
            if 0 <= opened < closed:
                depth, at = depth + 1, opened + 1
            else:
                depth, at = depth - 1, closed + 1
                if depth <= 0:
                    return at

    def look(self, tag: str, classes: str) -> Look:
        """How an element looks. Its classes count more than its name."""
        found = dict(self._rules.get((tag, ""), {}))
        names = classes.split()[:20]
        for name in names:
            found.update(self._rules.get(("", name), {}))
        for name in names:
            found.update(self._rules.get((tag, name), {}))
        return found
