# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What an addon can tell about itself in numbers, for the statistics of one person.

Nothing here is collected. The addon works it out from what it keeps anyway, at the moment somebody looks.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from veil.core.glances import shorten

MAX_NUMBERS, MAX_POINTS, MAX_PARTS, MAX_RANKINGS = 6, 60, 12, 6
MAX_LABEL, MAX_SAID = 60, 80


@dataclass(frozen=True)
class Number:
    """One result, such as "Streak in days" and "12"."""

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
            "numbers": _numbers(self.numbers),
            "columns": columns and {
                "title": shorten(columns.title, MAX_LABEL), "unit": columns.unit, "most": columns.most,
                "points": [{"name": point.name, "value": point.value} for point in columns.points[-MAX_POINTS:]],
            },
            "parts": _parts(self.parts),
        }  # fmt: skip


@dataclass(frozen=True)
class Ranking:
    """A list of bars with a heading, such as the genres somebody heard most."""

    title: str
    parts: Sequence[Part]


@dataclass(frozen=True)
class Details:
    """What an addon tells about some days, besides its measures.

    ``totals`` replaces what the days of a measure make together, where an average of days would not be right. ``units`` replaces the
    unit of a measure, such as for the currency somebody uses. ``note`` explains what is missing.
    """

    numbers: Sequence[Number] = ()
    rankings: Sequence[Ranking] = ()
    totals: Mapping[str, float | None] = field(default_factory=dict)
    units: Mapping[str, str] = field(default_factory=dict)
    note: str = ""

    def public(self) -> dict[str, Any]:
        rankings = [ranking for ranking in self.rankings if ranking.parts][:MAX_RANKINGS]
        return {
            "numbers": _numbers(self.numbers), "note": self.note,
            "rankings": [{"title": shorten(ranking.title, MAX_LABEL), "parts": _parts(ranking.parts)} for ranking in rankings],
        }  # fmt: skip


def shares(rows: Sequence[tuple[str, float, str]]) -> list[Part]:
    """Bars that are measured by the longest of them. Each row has a name, a value and what it says."""
    most = max((value for _name, value, _text in rows), default=0)
    return [Part(name, value / most, text) for name, value, text in rows if value > 0]


def _numbers(numbers: Sequence[Number]) -> list[dict[str, str]]:
    return [
        {"label": shorten(number.label, MAX_LABEL), "value": shorten(number.value, MAX_SAID)}
        for number in numbers[:MAX_NUMBERS]
    ]


def _parts(parts: Sequence[Part]) -> list[dict[str, Any]]:
    return [
        {"label": shorten(part.label, MAX_LABEL), "part": max(0.0, min(1.0, part.part)), "value": shorten(part.value, MAX_SAID)}
        for part in parts[:MAX_PARTS]
    ]  # fmt: skip
