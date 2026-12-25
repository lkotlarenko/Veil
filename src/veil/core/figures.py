# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What an addon can tell about itself in numbers, for the statistics of one person.

Nothing here is collected. The addon works it out from what it keeps anyway, at the moment somebody looks.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from veil.core.glances import shorten

MAX_NUMBERS, MAX_POINTS, MAX_PARTS = 6, 60, 12
MAX_LABEL, MAX_SAID = 60, 80


@dataclass(frozen=True)
class Number:
    """One result, such as "Days in a row" and "12"."""

    label: str
    value: str


@dataclass(frozen=True)
class Point:
    """One column. ``name`` says when, such as 2026-03-09 or 2026-03. Without a value there is nothing to say about it."""

    name: str
    value: float | None


@dataclass(frozen=True)
class Columns:
    """Something over time. With ``most``, the columns are measured by it, such as 100 for percent."""

    title: str
    points: Sequence[Point]
    unit: str = ""
    most: float | None = None


@dataclass(frozen=True)
class Part:
    """How much of something is done, from 0 to 1."""

    label: str
    part: float
    value: str


@dataclass(frozen=True)
class Media:
    """Files in folders of the user that an addon shows. They are not Veil's, so they only count next to its own room."""

    files: int
    size: int


@dataclass(frozen=True)
class Figures:
    numbers: Sequence[Number] = ()
    columns: Columns | None = None
    parts: Sequence[Part] = ()
    media: Media | None = None

    @property
    def tells(self) -> bool:
        """Whether there is more to show than files."""
        return bool(self.numbers or self.columns or self.parts)

    def public(self) -> dict[str, Any]:
        columns = self.columns
        return {
            "numbers": [
                {"label": shorten(number.label, MAX_LABEL), "value": shorten(number.value, MAX_SAID)}
                for number in self.numbers[:MAX_NUMBERS]
            ],
            "columns": columns and {
                "title": shorten(columns.title, MAX_LABEL), "unit": columns.unit, "most": columns.most,
                "points": [{"name": point.name, "value": point.value} for point in columns.points[-MAX_POINTS:]],
            },
            "parts": [
                {"label": shorten(part.label, MAX_LABEL), "part": max(0.0, min(1.0, part.part)), "value": shorten(part.value, MAX_SAID)}
                for part in self.parts[:MAX_PARTS]
            ],
        }  # fmt: skip
