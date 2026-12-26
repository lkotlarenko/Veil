# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Times of the day, in the time zone of this computer."""

from __future__ import annotations

import re
from collections.abc import Collection
from datetime import datetime, timedelta

from veil.core.errors import Problem

# On which days a reminder comes. The names are the choices of a setting, and Monday is 0.
EVERY_DAY = "Every day"
DAYS: dict[str, frozenset[int]] = {
    EVERY_DAY: frozenset(range(7)), "Monday to Friday": frozenset(range(5)), "Saturday and Sunday": frozenset({5, 6}),
    "Monday, Wednesday and Friday": frozenset({0, 2, 4}), "Tuesday, Thursday and Saturday": frozenset({1, 3, 5}),
    "Only on Sunday": frozenset({6}),
}  # fmt: skip
_TIME = re.compile(r"([01]\d|2[0-3]):([0-5]\d)")


def read_time(value: str) -> tuple[int, int] | None:
    """Read a time such as 19:30. Anything else is none."""
    match = _TIME.fullmatch(value)
    return (int(match[1]), int(match[2])) if match else None


def check_time(value: str) -> None:
    """For a setting that is a time of the day."""
    if read_time(value) is None:
        raise Problem("Enter a time such as 19:00.")


def next_time(after: float, at: tuple[int, int], on: Collection[int] = DAYS[EVERY_DAY]) -> float:
    """Return when the clock on the wall shows ``at`` the next time on one of these days of the week.

    A day with a change of the clock may be longer or shorter. A time that such a day leaves out comes an hour later, and
    one that it has twice counts once.
    """
    day = datetime.fromtimestamp(after)
    for days in range(9):
        wall = (day + timedelta(days=days)).replace(hour=at[0], minute=at[1], second=0, microsecond=0, fold=0)
        if wall.weekday() in on and (found := wall.timestamp()) > after:
            return found
    raise ValueError("No such time.")  # A week and a day are always enough.
