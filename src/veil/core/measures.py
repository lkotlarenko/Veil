# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""One number for each day that a part of Veil can tell, such as the doses that were taken in percent.

An addon lists its ``Measure``s and answers which values the days between two dates have. The statistics draw them, and another addon can
show them beside its own if it declared that. Neither knows the other. Nothing is kept or asked in advance: the numbers are worked out
when somebody looks.
"""

from __future__ import annotations

import logging
import math
import re
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from veil.core.errors import Problem

log = logging.getLogger("veil")

EVER = date(1900, 1, 1)  # From here on, for "all time".
MAX_DAYS = 366 * 301
DAY, WEEK, MONTH, YEAR = "day", "week", "month", "year"
_ID = re.compile(r"[a-z][a-z0-9-]{0,30}")
_PLACE = re.compile(r"([\w-][\w.~-]*(/[\w-][\w.~-]*)*)?", re.ASCII)


class MeasureError(TypeError):
    """A part of Veil describes its numbers in a wrong way. This is a programming mistake."""


@dataclass(frozen=True)
class Measure:
    """A number of each day.

    Several days are added up, or with ``mean`` their average counts, such as for percent. ``most`` is the largest possible value.
    A ``private`` one only appears in the statistics, and no other addon gets it. ``path`` opens the place where it comes from.
    A ``counted`` one is for what leaves no trace in the addon: it says ``context.count(id)`` when something happens, and Veil adds
    that up for each day, as long as the person wants to be counted.

    Pages show the units "min" and "B" as a length of time and a size, and the code of a currency as an amount.
    """

    id: str
    label: str
    unit: str = ""
    most: float | None = None
    mean: bool = False
    digits: int = 0
    private: bool = False
    path: str = ""
    counted: bool = False


@dataclass(frozen=True)
class MeasureSource:
    """``values`` gets the id of a measure, the first and the last day. Days without anything are left out."""

    id: str
    name: str
    icon: str
    measures: tuple[Measure, ...]
    values: Callable[[str, date, date], Mapping[date, float]]
    sensitive: bool = False  # About health or money, so addons by other people never see it.


def check_measures(measures: Sequence[Measure]) -> None:
    if len({measure.id for measure in measures}) != len(measures):
        raise MeasureError("Two measures have the same id.")
    for measure in measures:
        if not _ID.fullmatch(measure.id) or not measure.label or not _PLACE.fullmatch(measure.path):
            raise MeasureError(f"The measure {measure.id!r} is not declared correctly.")
        if measure.counted and (measure.mean or not measure.private):
            raise MeasureError(f"The measure {measure.id!r} is counted, so it has to be private and a sum.")


def by_day(rows: Iterable[Any], name: str = "n") -> dict[date, float]:
    """The rows of a database with a ``day`` such as 2026-03-09, and a number. Days that nobody could have meant are left out."""
    return {
        date.fromisoformat(row["day"]): row[name]
        for row in rows
        if row["day"] and row[name] is not None and len(row["day"]) == 10
    }


def begin_of(day: date, step: str) -> date:
    """The first day of the week, month or year that a day belongs to. Weeks begin on Monday."""
    if step == WEEK:
        return day - timedelta(days=day.weekday())
    if step == MONTH:
        return day.replace(day=1)
    return day.replace(month=1, day=1) if step == YEAR else day


def after(day: date, step: str) -> date:
    """The first day of the next step."""
    if step == MONTH:
        return (day.replace(day=1) + timedelta(days=32)).replace(day=1)
    if step == YEAR:
        return day.replace(year=day.year + 1, month=1, day=1)
    return day + timedelta(days=7 if step == WEEK else 1)


def step_for(first: date, last: date) -> str:
    """How wide the columns of a chart are, so that there are never too many of them."""
    days = (last - first).days + 1
    return DAY if days <= 31 else WEEK if days <= 100 else MONTH if days <= 366 * 5 else YEAR


def grouped(values: Mapping[date, float], first: date, last: date, step: str, *, mean: bool) -> list[tuple[date, float | None]]:  # fmt: skip
    """All steps between two days. One without any day has no average, and a sum of nothing."""
    sums: dict[date, list[float]] = {}
    for day, value in values.items():
        sums.setdefault(begin_of(day, step), []).append(value)
    found: list[tuple[date, float | None]] = []
    at = begin_of(first, step)
    while at <= last:
        had = sums.get(at)
        found.append((at, (sum(had) / len(had) if mean else sum(had)) if had else None if mean else 0.0))
        at = after(at, step)
    return found


class Measures:
    """Knows who can tell numbers. Addons that are switched off have none."""

    def __init__(self) -> None:
        self._sources: dict[str, MeasureSource] = {}
        self.count: Callable[[str, str, int], None] = lambda _source, _measure, _times: (
            None
        )  # The statistics set this.

    def take(self, source: MeasureSource) -> None:
        check_measures(source.measures)
        self._sources = {**self._sources, source.id: source}

    def arrange(self, addon_ids: Collection[str]) -> None:
        """Keep only these addons, in this order."""
        self._sources = {name: self._sources[name] for name in addon_ids if name in self._sources}

    def of(self, source_id: str) -> tuple[Measure, ...]:
        source = self._sources.get(source_id)
        return source.measures if source else ()

    def offered(self, asking: str, *, stranger: bool = False) -> list[dict[str, Any]]:
        """What the addon ``asking`` may show beside its own numbers."""
        return [
            {"source": source.id, "measure": measure.id, "name": source.name, "icon": source.icon, "label": measure.label, "unit": measure.unit,
             "most": measure.most, "digits": measure.digits, "mean": measure.mean, "href": f"{source.id}/{measure.path}".rstrip("/")}
            for source in self._sources.values() if source.id != asking and not (stranger and source.sensitive) for measure in source.measures if not measure.private
        ]  # fmt: skip

    def for_addon(self, asking: str, source_id: str, measure_id: str, first: date, last: date, *, stranger: bool = False) -> Mapping[date, float] | None:  # fmt: skip
        """The values for another addon. Nothing if there is no such measure, or if it is private."""
        measure = next((one for one in self.of(source_id) if one.id == measure_id), None)
        if (
            source_id == asking
            or measure is None
            or measure.private
            or (stranger and self._sources[source_id].sensitive)
        ):
            return None
        return self.read(source_id, measure_id, first, last)

    def read(self, source_id: str, measure_id: str, first: date, last: date) -> Mapping[date, float] | None:
        """The values of the days, or nothing if a part of Veil could not answer. That stops nobody else."""
        if not 0 <= (last - first).days < MAX_DAYS:
            raise Problem("Choose a shorter time.")
        source = self._sources.get(source_id)
        if source is None or measure_id not in {measure.id for measure in source.measures}:
            return None
        try:
            found = source.values(measure_id, first, last)
            return {day: float(found[day]) for day in sorted(found) if first <= day <= last and math.isfinite(found[day])}  # fmt: skip
        except Exception as exc:
            # The text of the error could contain something private.
            log.warning("%s could not tell its numbers: %s", source_id, type(exc).__name__)
            return None


class OtherMeasures:
    """What an addon gets of all the others, to read only. A ``stranger`` gets nothing about health or money."""

    def __init__(self, measures: Measures, asking: str, *, stranger: bool = False) -> None:
        self._stranger = stranger
        self._measures = measures
        self._asking = asking

    def offered(self) -> list[dict[str, Any]]:
        return self._measures.offered(self._asking, stranger=self._stranger)

    def read(self, source_id: str, measure_id: str, first: date, last: date) -> Mapping[date, float] | None:
        return self._measures.for_addon(
            self._asking, source_id, measure_id, first, last, stranger=self._stranger
        )
