# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""When a medicine is to be taken. Nothing here knows about storage or about the present time.

All times are those of the clock on the wall, without a time zone. "Every 8 hours" therefore shifts by an hour once in spring
and once in autumn, together with the clock.
"""

from __future__ import annotations

import math
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any

from veil.core.errors import Problem
from veil.core.i18n import N, t
from veil.core.times import read_time

MAX_TIMES = 24  # In a day.
MAX_AMOUNT = 1000.0
MAX_HOURS = 72
MAX_CYCLE = 366
_WRONG = N("Veil could not read this schedule.")


@dataclass(frozen=True)
class Slot:
    """A moment at which something is to be taken."""

    at: datetime
    amount: float


def amount_of(value: object) -> float:
    """How many pieces, such as half a tablet."""
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        raise Problem("Enter how much to take as a number.")
    if not 0 < value <= MAX_AMOUNT:
        raise Problem(t("Enter an amount between 0 and {most}.", most=format(MAX_AMOUNT, ",.0f")))
    return max(0.01, round(float(value), 2))


def day_of(value: object, *, empty: bool = False) -> str:
    if empty and value in {"", None}:
        return ""
    try:
        if isinstance(value, str) and len(value) == 10:
            day = date.fromisoformat(value)
            if 1900 <= day.year <= 2200:
                return day.isoformat()
    except ValueError:
        pass
    raise Problem("Choose a day.")


def _number(value: object, least: int, most: int, what: str) -> int:
    if type(value) is not int or not least <= value <= most:
        raise Problem(t("{what} has to be between {least} and {most}.", what=what, least=least, most=most))
    return value


def _clock(value: object) -> str:
    if not isinstance(value, str) or read_time(value) is None:
        raise Problem("Choose a time such as 8:00.")
    return value


def _days(given: object) -> dict[str, Any]:
    if not isinstance(given, dict):
        raise Problem(_WRONG)
    if given.get("kind") == "all":
        return {"kind": "all"}
    if given.get("kind") == "week":
        chosen = given.get("on")
        if (
            not isinstance(chosen, list)
            or not chosen
            or any(type(day) is not int or not 1 <= day <= 7 for day in chosen)
        ):
            raise Problem("Choose at least one day of the week.")
        return {"kind": "week", "on": sorted(set(chosen))}
    if given.get("kind") == "cycle":
        return {
            "kind": "cycle",
            "on": _number(given.get("on"), 1, MAX_CYCLE, t("The number of days with this medicine")),
            "off": _number(given.get("off"), 1, MAX_CYCLE, t("The number of days without it")),
        }
    if given.get("kind") == "every":
        return {"kind": "every", "days": _number(given.get("days"), 2, MAX_CYCLE, t("The number of days"))}
    raise Problem(_WRONG)


def check_plan(given: object) -> dict[str, Any]:
    """Return a schedule in the form in which it is stored."""
    if not isinstance(given, dict):
        raise Problem(_WRONG)
    kind = given.get("kind")
    if kind == "needed":
        return {
            "kind": "needed", "amount": amount_of(given.get("amount", 1)),
            "gap": _number(given.get("gap", 0), 0, MAX_HOURS, t("The time between two doses in hours")),
            "most": _number(given.get("most", 0), 0, 100, t("The number of doses in a day")),
        }  # fmt: skip
    first, last = day_of(given.get("from")), day_of(given.get("until"), empty=True)
    if last and last < first:
        raise Problem("The last day is before the first one.")
    if kind == "hours":
        return {
            "kind": "hours", "every": _number(given.get("every"), 1, MAX_HOURS, t("The number of hours")),
            "at": _clock(given.get("at")), "amount": amount_of(given.get("amount", 1)), "from": first, "until": last,
        }  # fmt: skip
    if kind != "times":
        raise Problem(_WRONG)
    times = given.get("times")
    if not isinstance(times, list) or not times or not all(isinstance(item, dict) for item in times):
        raise Problem("Add at least one time.")
    if len(times) > MAX_TIMES:
        raise Problem(t("A day can have up to {most} times.", most=MAX_TIMES))
    found = {_clock(item.get("at")): amount_of(item.get("amount", 1)) for item in times}
    if len(found) != len(times):
        raise Problem("The same time is there twice.")
    return {
        "kind": "times", "times": [{"at": at, "amount": found[at]} for at in sorted(found)],
        "days": _days(given.get("days", {"kind": "all"})), "from": first, "until": last,
    }  # fmt: skip


def _is_day(days: dict[str, Any], day: date, first: date) -> bool:
    if days["kind"] == "week":
        return day.isoweekday() in days["on"]
    if days["kind"] == "cycle":
        return bool((day - first).days % (days["on"] + days["off"]) < days["on"])
    if days["kind"] == "every":
        return bool((day - first).days % days["days"] == 0)
    return True


def slots(plan: dict[str, Any], start: datetime, end: datetime) -> Iterator[Slot]:
    """Everything from ``start`` until before ``end``, in order. A medicine that is taken when needed has none."""
    if plan["kind"] == "needed":
        return
    first = date.fromisoformat(plan["from"])
    if plan["until"]:
        end = min(end, datetime.combine(date.fromisoformat(plan["until"]), time()) + timedelta(days=1))
    start = max(start, datetime.combine(first, time()))
    if start >= end:
        return
    if plan["kind"] == "hours":
        step = timedelta(hours=plan["every"])
        at = datetime.combine(first, time.fromisoformat(plan["at"]))
        if at < start:
            at += step * -((at - start) // step)
        while at < end:
            yield Slot(at, plan["amount"])
            at += step
        return
    times = [(time.fromisoformat(item["at"]), item["amount"]) for item in plan["times"]]
    day = start.date()
    while day <= end.date():
        if _is_day(plan["days"], day, first):
            for clock, amount in times:
                at = datetime.combine(day, clock)
                if start <= at < end:
                    yield Slot(at, amount)
        day += timedelta(days=1)


def next_slot(plan: dict[str, Any], after: datetime) -> Slot | None:
    """The first one later than ``after``. The longest pause is a cycle, so nobody has to look further than that."""
    start = after + timedelta(minutes=1)
    begins = datetime.combine(date.fromisoformat(plan["from"]), time()) if plan["kind"] != "needed" else start
    start = max(start, begins)
    return next(slots(plan, start, start + timedelta(days=MAX_CYCLE + 8)), None)
