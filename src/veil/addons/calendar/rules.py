# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""How something repeats: every few days, weeks, months or years, with everything that people really use.

A rule can go on forever, so nobody ever gets all of it. ``between`` jumps to the first period that matters instead of counting from
the beginning, and a rule with a number of repeats gets its last day once, when it is saved. So looking at a month costs the same
for every rule, whoever wrote it.
"""

from __future__ import annotations

import calendar
import re
from collections.abc import Iterator
from datetime import date, datetime, time, timedelta
from typing import Any

from veil.core.errors import Problem
from veil.core.i18n import N, number_text, t

FREQUENCIES = ("daily", "weekly", "monthly", "yearly")
MAX_INTERVAL = 1000
MAX_COUNT = 5000
MAX_EMPTY = 500  # Months or years in a row without a single day, such as every February 30.
MAX_EFFORT = 2_000_000  # Periods that are looked at to find all ends of one file.
LAST_YEAR = 2200
DAYS = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")
_DAY = re.compile(r"([+-]?\d{1,2})?(MO|TU|WE|TH|FR|SA|SU)")
_KNOWN = {"FREQ", "INTERVAL", "COUNT", "UNTIL", "BYDAY", "BYMONTHDAY", "BYMONTH", "BYSETPOS", "WKST"}
_WRONG = N("Veil could not read how this repeats.")


class Unknown(ValueError):
    """A rule that Veil does not know."""


class Effort:
    """Counts what a file costs. Many small rules that never end can be as expensive as a single large one."""

    def __init__(self, left: int = MAX_EFFORT) -> None:
        self.left = left

    def spend(self) -> None:
        self.left -= 1
        if self.left < 0:
            raise Unknown("too much")


def _numbers(value: object, least: int, most: int) -> list[int]:
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > 100 or any(type(item) is not int or not least <= abs(item) <= most for item in value):  # fmt: skip
        raise Problem(_WRONG)
    return sorted(set(value))


def check_rule(given: object) -> dict[str, Any] | None:
    """Return a rule in the form in which it is stored. ``until`` is the last day, and ``days`` are pairs of a place in the month and a day."""
    if given is None:
        return None
    if not isinstance(given, dict) or given.get("freq") not in FREQUENCIES:
        raise Problem(_WRONG)
    interval, count, until = given.get("interval", 1), given.get("count", 0), given.get("until", "")
    if type(interval) is not int or not 1 <= interval <= MAX_INTERVAL:
        raise Problem(t("It can repeat every 1 to {most}.", most=MAX_INTERVAL))
    if type(count) is not int or not 0 <= count <= MAX_COUNT:
        raise Problem(t("It can repeat up to {most} times.", most=number_text(MAX_COUNT)))
    try:
        until = date.fromisoformat(until).isoformat() if until else ""
    except (TypeError, ValueError):
        raise Problem("Choose a last day.") from None
    days = given.get("days") or []
    if not isinstance(days, list) or len(days) > 100 or not all(
        isinstance(pair, list | tuple) and len(pair) == 2 and all(type(item) is int for item in pair) and 1 <= pair[1] <= 7 and abs(pair[0]) <= 53
        for pair in days
    ):  # fmt: skip
        raise Problem(_WRONG)
    months = _numbers(given.get("months"), 1, 12)
    if any(month < 0 for month in months):
        raise Problem(_WRONG)
    start = given.get("week_start", 1)
    return {
        "freq": given["freq"], "interval": interval, "count": count, "until": until, "days": sorted({(pair[0], pair[1]) for pair in days}),
        "month_days": _numbers(given.get("month_days"), 1, 31), "months": months, "positions": _numbers(given.get("positions"), 1, 366),
        "week_start": start if type(start) is int and 1 <= start <= 7 else 1,
    }  # fmt: skip


def read_rule(text: str, day_of: Any) -> dict[str, Any]:
    """Read RRULE. ``day_of`` turns the end into the last day at the place of the event."""
    parts = dict(item.split("=", 1) for item in text.upper().split(";") if "=" in item)
    if set(parts) - _KNOWN or parts.get("FREQ", "").lower() not in FREQUENCIES:
        raise Unknown(text[:50])

    def numbers(name: str) -> list[int]:
        return [int(item) for item in parts[name].split(",")] if parts.get(name) else []

    try:
        days = []
        for item in parts["BYDAY"].split(",") if parts.get("BYDAY") else []:
            if not (match := _DAY.fullmatch(item)):
                raise Unknown(item[:10])
            days.append((int(match[1] or 0), DAYS.index(match[2]) + 1))
        return check_rule({
            "freq": parts["FREQ"].lower(), "interval": min(MAX_INTERVAL, int(parts.get("INTERVAL", 1))), "count": min(MAX_COUNT, int(parts.get("COUNT", 0))),
            "until": day_of(parts["UNTIL"]) if parts.get("UNTIL") else "", "days": days, "month_days": numbers("BYMONTHDAY"), "months": numbers("BYMONTH"),
            "positions": numbers("BYSETPOS"), "week_start": DAYS.index(parts.get("WKST", "MO")) + 1,
        }) or {}  # fmt: skip
    except (ValueError, Problem) as exc:
        raise Unknown(text[:50]) from exc


def write_rule(rule: dict[str, Any], until: str) -> str:
    """``until`` is the end in the form that the event needs."""
    parts = [f"FREQ={rule['freq'].upper()}"]
    if rule["interval"] > 1:
        parts.append(f"INTERVAL={rule['interval']}")
    if rule["count"]:
        parts.append(f"COUNT={rule['count']}")
    elif until:
        parts.append(f"UNTIL={until}")
    for name, key in (("BYMONTH", "months"), ("BYMONTHDAY", "month_days")):
        if rule[key]:
            parts.append(f"{name}={','.join(map(str, rule[key]))}")
    if rule["days"]:
        parts.append("BYDAY=" + ",".join(f"{place or ''}{DAYS[day - 1]}" for place, day in rule["days"]))
    if rule["positions"]:
        parts.append(f"BYSETPOS={','.join(map(str, rule['positions']))}")
    if rule["week_start"] != 1:
        parts.append(f"WKST={DAYS[rule['week_start'] - 1]}")
    return ";".join(parts)


# --- The days of one period ---


def _in_month(year: int, month: int, rule: dict[str, Any], usual: int) -> set[date]:
    last = calendar.monthrange(year, month)[1]
    found: set[int] | None = None
    if rule["month_days"]:
        found = {day if day > 0 else last + 1 + day for day in rule["month_days"]}
    if rule["days"]:
        weekday = date(year, month, 1).isoweekday()
        fits: set[int] = set()
        for place, day in rule["days"]:
            every = list(range(1 + (day - weekday) % 7, last + 1, 7))
            if not place:
                fits.update(every)
            elif abs(place) <= len(every):
                fits.add(every[place - 1 if place > 0 else place])
        found = fits if found is None else found & fits
    if found is None:
        found = {usual}
    return {date(year, month, day) for day in found if 1 <= day <= last}


def _in_year(year: int, rule: dict[str, Any], start: date) -> set[date]:
    if rule["days"] and not rule["months"] and not rule["month_days"]:
        first, last = date(year, 1, 1), date(year, 12, 31)
        found: set[date] = set()
        for place, day in rule["days"]:
            begin = first + timedelta(days=(day - first.isoweekday()) % 7)
            every = [begin + timedelta(days=7 * week) for week in range((last - begin).days // 7 + 1)]
            if not place:
                found.update(every)
            elif abs(place) <= len(every):
                found.add(every[place - 1 if place > 0 else place])
        return found
    months = rule["months"] or (range(1, 13) if rule["month_days"] else [start.month])
    return {day for month in months for day in _in_month(year, month, rule, start.day)}


def _period(rule: dict[str, Any], start: date, index: int) -> list[date] | None:
    """The days of the period with this number, or nothing beyond the last year that Veil looks at."""
    step = index * rule["interval"]
    if rule["freq"] == "daily":
        day = start + timedelta(days=step)
        month_last = calendar.monthrange(day.year, day.month)[1]
        fits = (
            (not rule["months"] or day.month in rule["months"])
            and (not rule["month_days"] or {day.day, day.day - month_last - 1} & set(rule["month_days"]))
            and (not rule["days"] or day.isoweekday() in {weekday for _, weekday in rule["days"]})
        )
        found = {day} if fits else set()
    elif rule["freq"] == "weekly":
        monday = start - timedelta(days=(start.isoweekday() - rule["week_start"]) % 7) + timedelta(weeks=step)
        days = {weekday for _, weekday in rule["days"]} or {start.isoweekday()}
        found = {day for offset in range(7) if (day := monday + timedelta(days=offset)).isoweekday() in days}
        found = {day for day in found if not rule["months"] or day.month in rule["months"]}
    elif rule["freq"] == "monthly":
        month = start.year * 12 + start.month - 1 + step
        if month // 12 > LAST_YEAR:
            return None
        year, month = month // 12, month % 12 + 1
        found = _in_month(year, month, rule, start.day) if not rule["months"] or month in rule["months"] else set()  # fmt: skip
    else:
        if start.year + step > LAST_YEAR:
            return None
        found = _in_year(start.year + step, rule, start)
    listed = sorted(found)
    if rule["positions"]:
        size = len(listed)
        chosen = {place - 1 if place > 0 else size + place for place in rule["positions"]}
        listed = [day for index_, day in enumerate(listed) if index_ in chosen]
    return listed


def _index(rule: dict[str, Any], start: date, day: date) -> int:
    """The number of a period that is not later than the one with this day."""
    length = {
        "daily": (day - start).days, "weekly": (day - start).days // 7,
        "monthly": (day.year - start.year) * 12 + day.month - start.month, "yearly": day.year - start.year,
    }[rule["freq"]]  # fmt: skip
    return max(0, length // rule["interval"] - 1)


def between(rule: dict[str, Any], start: datetime, first: date, last: date, effort: Effort | None = None) -> Iterator[datetime]:  # fmt: skip
    """Every repeat whose day is between two days, both included. The start always belongs to it."""
    begin, clock = start.date(), start.time()
    last = min(last, date(LAST_YEAR, 12, 31))
    if rule["until"]:
        last = min(last, date.fromisoformat(rule["until"]))
    if first <= begin <= last:
        yield start
    if first > last:
        return
    short = {"daily": 1, "weekly": 7}.get(rule["freq"], 0) * rule[
        "interval"
    ]  # Days, for periods that end with the last day.
    index, empty = _index(rule, begin, max(first, begin)), 0
    while empty < MAX_EMPTY and not (short and begin + timedelta(days=max(0, index - 1) * short) > last):
        if effort:
            effort.spend()
        days = _period(rule, begin, index)
        if days is None:
            return
        index, empty = index + 1, 0 if days or short else empty + 1
        for day in days:
            if day > last:
                return
            if day > begin and day >= first:
                yield datetime.combine(day, clock)


def with_end(
    rule: dict[str, Any] | None, start: datetime, effort: Effort | None = None
) -> dict[str, Any] | None:
    """Give a rule with a number of repeats its last day. The number stays, because other programs want to see it."""
    if not rule or not rule["count"]:
        return rule
    last = start
    for number, at in enumerate(between({**rule, "until": ""}, start, start.date(), date(LAST_YEAR, 12, 31), effort), 1):  # fmt: skip
        last = at
        if number >= rule["count"]:
            break
    return {**rule, "until": last.date().isoformat()}


def midnight(day: date) -> datetime:
    return datetime.combine(day, time())
