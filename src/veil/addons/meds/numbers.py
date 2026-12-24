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
