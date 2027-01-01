# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Small summaries that addons can put on the homepage."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from veil.core.i18n import said

MAX_VALUE, MAX_TEXT = 80, 160
# Signs that join emoji stay. Surrogates cannot be stored.
_ODD = re.compile("[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069\ud800-\udfff]")


@dataclass(frozen=True)
class Widget:
    """A summary that an addon offers. People choose in the settings whether they want to see it."""

    id: str
    name: str


@dataclass(frozen=True)
class Glance:
    """What a widget shows now. ``value`` is large, such as a number. ``path`` is the place in the addon to go to.

    ``part`` from 0 to 1 is drawn as a bar. ``picture`` is a path of the addon that answers with a small picture, and
    ``moving`` one that moves. With ``again``, people can ask for another one.
    """

    value: str
    text: str = ""
    path: str = ""
    part: float | None = None
    picture: str = ""
    moving: str = ""
    again: bool = False

    def public(self) -> dict[str, Any]:
        return {
            "value": shorten(self.value, MAX_VALUE), "text": shorten(self.text, MAX_TEXT), "path": self.path,
            "part": None if self.part is None else max(0.0, min(1.0, self.part)),
            "picture": self.picture, "moving": self.moving, "again": self.again,
        }  # fmt: skip


def size_text(size: int) -> str:
    """A size for people, such as 1.4 GB."""
    amount, unit = float(size), "B"
    for larger in ("KB", "MB", "GB", "TB"):
        if amount < 1000:
            break
        amount, unit = amount / 1000, larger
    return (
        f"{amount:.1f} {unit}"
        if amount < 10 and unit not in {"B", "KB"} and amount % 1 >= 0.05
        else f"{amount:.0f} {unit}"
    )


def one_line(text: str) -> str:
    """Without line breaks, and without signs that control a program or turn the text around."""
    return " ".join(_ODD.sub("", " ".join(text.split())).split())


def shorten(text: str, most: int) -> str:
    """One line that is not too long."""
    text = one_line(said(text))
    return text if len(text) <= most else f"{text[: most - 1].rstrip()}…"
