# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What somebody chose about notifications, and how many of them one part of Veil may show."""

from __future__ import annotations

from collections import deque
from collections.abc import Callable

from veil.core.i18n import N
from veil.core.settings import Setting

# What pops up on this computer while a game or a recording needs all of it.
PLANNED, NOTHING, ALL = "planned", "nothing", "all"


SCHEMA = (
    Setting("on", "switch", N("Notifications"), default=False),
    Setting("host", "switch", N("Show them on this computer"), default=True),
    Setting("inside", "switch", N("Show them inside Veil"), default=True),
    Setting(
        "gaming",
        "choice",
        N("While somebody plays or records"),
        default=PLANNED,
        choices=(PLANNED, NOTHING, ALL),
    ),
    Setting("details", "switch", N("Show what it is about"), default=True),
    Setting("quiet", "switch", N("Quiet hours"), default=False),
    Setting("from", "text", N("From"), default="22:00"),
    Setting("to", "text", N("Until"), default="07:00"),
    Setting("disturb", "number", N("Do not disturb"), default=0, maximum=2**40),
)
CHANGES = frozenset({"on", "host", "inside", "gaming", "details", "quiet", "from", "to"})
# What one part of Veil may say in an hour. Everything above becomes one single note that only counts.
HOUR = 3600.0


class Budget:
    """Counts by a clock that nobody can change."""

    def __init__(self, most: int, clock: Callable[[], float]) -> None:
        self._times: deque[float] = deque(maxlen=most)
        self._clock = clock

    def spend(self) -> bool:
        now = self._clock()
        if len(self._times) == self._times.maxlen and now - self._times[0] < HOUR:
            return False
        self._times.append(now)
        return True
