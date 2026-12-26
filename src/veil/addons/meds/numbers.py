# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""How well a schedule was kept.

What somebody left out on purpose is neither taken nor missed, so it changes neither a rate nor a streak. A dose of today counts as soon as
it has an entry, and never as missed before the day is over.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from datetime import date, timedelta
from typing import Any

from veil.addons.meds.log import LATE, MISSED, SKIPPED, TAKEN, Dose

MONTHS = 12
INSIGHT_DAYS = 90
# Parts of a day, with the hour at which each begins.
PARTS = (("night", 0), ("morning", 5), ("noon", 11), ("evening", 17), ("night", 22))


def rate(counts: Counter[str]) -> int | None:
    """Taken doses in percent. Never 100 if one was missed."""
    taken = counts[TAKEN] + counts[LATE]
    all_ = taken + counts[MISSED]
    if not all_:
        return None
    return min(99, round(100 * taken / all_)) if taken < all_ else 100


def first_day(today: date) -> date:
    """The first day that the numbers look at: a year in whole months."""
    month = today.year * 12 + today.month - MONTHS
    return date(month // 12, month % 12 + 1, 1)


def counted(counts: Counter[str]) -> dict[str, Any]:
    return {"taken": counts[TAKEN], "late": counts[LATE], "skipped": counts[SKIPPED], "missed": counts[MISSED], "rate": rate(counts)}  # fmt: skip


def summary(doses: Iterable[Dose], today: date) -> dict[str, Any]:
    """Work out everything from the doses since ``first_day``. Doses that were taken when needed only have a number."""
    days: dict[date, Counter[str]] = {}
    needed = 0
    for dose in doses:
        if not dose.slot:
            needed += dose.state != SKIPPED
        elif dose.done or dose.state == MISSED:
            days.setdefault(date.fromisoformat(dose.slot[:10]), Counter())[dose.state] += 1
    longest = run = 0
    for day in sorted(days):
        counts = days[day]
        if counts[MISSED]:
            run = 0
        elif counts[TAKEN] + counts[LATE]:
            run += 1
        longest = max(longest, run)
    months = []
    start = first_day(today)
    for index in range(MONTHS):
        month = start.year * 12 + start.month - 1 + index
        key = (month // 12, month % 12 + 1)
        counts = sum((found for day, found in days.items() if (day.year, day.month) == key), Counter())
        months.append({"month": f"{key[0]}-{key[1]:02}", **counted(counts)})
    recent = sum((found for day, found in days.items() if day > today - timedelta(days=30)), Counter())
    return {"streak": run, "longest": longest, "recent": counted(recent), "months": months, "needed": needed}


def _part(slot: str) -> str:
    hour = int(slot[11:13])
    return [name for name, begins in PARTS if begins <= hour][-1]


def insights(doses: Iterable[Dose], today: date) -> dict[str, Any]:
    """When it works well and when it does not, in the last weeks. Only counted, never judged."""
    parts: dict[str, Counter[str]] = {name: Counter() for name in ("morning", "noon", "evening", "night")}
    weekdays = [Counter[str]() for _ in range(7)]
    medicines: dict[int, Counter[str]] = {}
    for dose in doses:
        day = date.fromisoformat(dose.slot[:10]) if dose.slot else None
        if (
            day is None
            or day <= today - timedelta(days=INSIGHT_DAYS)
            or not (dose.done or dose.state == MISSED)
        ):
            continue
        for counts in (parts[_part(dose.slot)], weekdays[day.weekday()], medicines.setdefault(dose.medicine.id, Counter())):  # fmt: skip
            counts[dose.state] += 1
    return {
        "parts": [{"part": name, **counted(counts)} for name, counts in parts.items() if rate(counts) is not None],
        "weekdays": [counted(counts) for counts in weekdays],
        "medicines": [{"id": medicine, **counted(counts)} for medicine, counts in medicines.items() if rate(counts) is not None],
    }  # fmt: skip
