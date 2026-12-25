# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Times of the day, in the time zone of this computer."""

from __future__ import annotations

import re
from datetime import datetime, timedelta

from veil.core.errors import Problem

_TIME = re.compile(r"([01]\d|2[0-3]):([0-5]\d)")


def read_time(value: str) -> tuple[int, int] | None:
    """Read a time such as 19:30. Anything else is none."""
    match = _TIME.fullmatch(value)
    return (int(match[1]), int(match[2])) if match else None


def check_time(value: str) -> None:
    """For a setting that is a time of the day."""
    if read_time(value) is None:
        raise Problem("Enter a time such as 19:00.")


def next_time(after: float, at: tuple[int, int]) -> float:
    """Return when the clock on the wall shows ``at`` the next time.

    A day with a change of the clock may be longer or shorter. A time that such a day leaves out comes an hour later, and
    one that it has twice counts once.
    """
    day = datetime.fromtimestamp(after)
    for days in range(3):
        wall = (day + timedelta(days=days)).replace(hour=at[0], minute=at[1], second=0, microsecond=0, fold=0)
        if (found := wall.timestamp()) > after:
            return found
    raise ValueError("No such time.")  # Three days are always enough.
