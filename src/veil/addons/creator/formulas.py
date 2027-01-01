# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Says whether a formula such as ``weight / (height * height)`` can be worked out.

Only ``builder.js`` in the finished addon works them out, with the same few signs and functions. Nobody ever runs a formula as code.
"""

from __future__ import annotations

import re
from collections.abc import Collection

from veil.core.errors import Problem
from veil.core.i18n import t

MAX_DEEP = 20
# How many values each function takes.
FUNCTIONS = {"round": (1, 2), "min": (2, 9), "max": (2, 9), "abs": (1, 1), "days": (2, 2), "letters": (1, 1)}
PAGE_FUNCTIONS = {**FUNCTIONS, "words": (1, 1)}  # A database cannot count words.
_SIGN = re.compile(r"\s*(?:(\d{1,15}(?:\.\d{1,10})?)|([a-z][a-z0-9_]*)|([-+*/(),]))")


class _Reader:
    def __init__(self, text: str, names: Collection[str], page: bool) -> None:
        self._names = {*names, "today"}
        self._functions = PAGE_FUNCTIONS if page else FUNCTIONS
        self._signs: list[tuple[str, str]] = []
        at, text = 0, text.rstrip()
        while at < len(text):
            found = _SIGN.match(text, at)
            if found is None:
                raise Problem(t("“{sign}” has no place in a formula.", sign=text[at:].strip()[:1]))
            kind = ("number", "name", "sign")[(found.lastindex or 1) - 1]
            self._signs.append((kind, found[found.lastindex or 1]))
            at = found.end()
        self._signs.append(("end", ""))

    def _take(self) -> tuple[str, str]:
        found = self._signs.pop(0)
        if not self._signs:
            self._signs.append(("end", ""))
        return found

    def _expect(self, sign: str) -> None:
        if self._take()[1] != sign:
            raise Problem(t("The formula is not complete."))

    def read(self) -> None:
        self._sum(0)
        if self._signs[0][0] != "end":
            raise Problem(t("The formula is not complete."))

    def _sum(self, deep: int) -> None:
        if deep > MAX_DEEP:
            raise Problem(t("The formula has too many brackets."))
        while True:
            while self._signs[0][1] == "-":
                self._take()
            self._one(deep)
            if self._signs[0][1] not in {"+", "-", "*", "/"}:
                return
            self._take()

    def _one(self, deep: int) -> None:
        kind, text = self._take()
        if kind == "number":
            return
        if text == "(":
            self._sum(deep + 1)
            self._expect(")")
        elif kind == "name" and self._signs[0][1] == "(":
            if text not in self._functions:
                raise Problem(t("There is no function “{name}”.", name=text))
            self._take()
            count = 1
            self._sum(deep + 1)
            while self._signs[0][1] == ",":
                self._take()
                self._sum(deep + 1)
                count += 1
            self._expect(")")
            least, most = self._functions[text]
            if not least <= count <= most:
                raise Problem(t("“{name}” needs another number of values.", name=text))
        elif kind == "name":
            if text not in self._names:
                raise Problem(t("There is no field “{name}” for the formula.", name=text))
        else:
            raise Problem(t("The formula is not complete."))


def check_formula(text: str, names: Collection[str], *, page: bool = False) -> str:
    """What is wrong with a formula, or nothing. ``page`` is for one that uses the fields of a page."""
    try:
        _Reader(text, names, page).read()
    except Problem as exc:
        return str(exc)
    return ""
