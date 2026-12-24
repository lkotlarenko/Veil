# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""When nothing may pop up: quiet hours, and "do not disturb". Nothing here runs by itself. Somebody asks when there is something to say."""

from __future__ import annotations

from datetime import datetime

from veil.core.errors import Problem
from veil.core.times import next_time, read_time

MORNING = (8, 0)
_NIGHT_ENDS = 4  # Before this hour, "tomorrow morning" means the coming morning.
OFF, ALWAYS = 0, 1  # Instead of a moment.
CHOICES = ("off", "hour", "tomorrow", "always")
_LONGEST = 36 * 3600.0


def in_hours(now: float, start: str, end: str) -> bool:
    """Tell whether the clock on the wall shows a time between the two. The end may be on the next day."""
    first, last = read_time(start), read_time(end)
    if first is None or last is None or first == last:
        return False
    wall = datetime.fromtimestamp(now)
    clock = (wall.hour, wall.minute)
    return first <= clock < last if first < last else clock >= first or clock < last


def next_morning(now: float) -> float:
    wall = datetime.fromtimestamp(now)
    if wall.hour >= _NIGHT_ENDS:
        now = next_time(now, (0, 0))
    return next_time(now, MORNING)


def disturb_until(choice: str, now: float) -> int:
    """Turn a choice of the owner into a moment."""
    if choice not in CHOICES:
        raise Problem("Choose how long nothing should disturb you.")
    if choice == "hour":
        return int(now + 3600)
    if choice == "tomorrow":
        return int(next_morning(now))
    return ALWAYS if choice == "always" else OFF


def is_undisturbed(until: int, now: float) -> bool:
    """A moment that is further away than anybody can choose comes from a clock that was wrong."""
    return until == ALWAYS or now < until <= now + _LONGEST
