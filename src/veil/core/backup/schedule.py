# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""When the next automatic backup is due. There is one timer, and none at all if the owner did not ask for backups."""

from __future__ import annotations

import calendar
import re
import threading
from collections.abc import Callable
from datetime import datetime, timedelta

OFTEN = {"off": 0, "daily": 1, "three_days": 3, "weekly": 7, "monthly": 30}
# After a failure. Then Veil waits for the next regular time.
PAUSES = (15 * 60.0, 3600.0, 4 * 3600.0, 12 * 3600.0)
SOON = 60.0  # A backup that was missed starts so long after Veil does.
# A timer does not count the time in which the computer sleeps. So it never waits for longer in one go.
LONGEST = 6 * 3600.0
_TIME = re.compile(r"([01]\d|2[0-3]):([0-5]\d)")


def is_time(value: str) -> bool:
    return not value or bool(_TIME.fullmatch(value))


def following(before: float, often: str, at: str) -> float:
    """Return the regular time after ``before``, in the time zone of this computer."""
    day = datetime.fromtimestamp(before)
    if often == "monthly":
        year, month = divmod(day.year * 12 + day.month, 12)
        then = day.replace(
            year=year, month=month + 1, day=min(day.day, calendar.monthrange(year, month + 1)[1])
        )
    else:
        then = day + timedelta(days=OFTEN[often])
    if match := _TIME.fullmatch(at):
        then = then.replace(hour=int(match[1]), minute=int(match[2]), second=0, microsecond=0)
        # The first one after somebody chose a time is today, if that is still to come.
    return then.timestamp()


class Alarm:
    """Calls ``ring`` at a time. ``look`` helps after the computer slept."""

    def __init__(self, ring: Callable[[], None], clock: Callable[[], float]) -> None:
        self._ring = ring
        self._clock = clock
        self._lock = threading.Lock()
        self._timer: threading.Timer | None = None
        self._closed = False
        self.at: float | None = None

    def set(self, at: float | None) -> None:
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None
            self.at = None if self._closed else at
            if self.at is not None:
                wait = min(max(0.0, self.at - self._clock()), LONGEST)
                self._timer = threading.Timer(wait, self.look, (True,))
                self._timer.daemon = True
                self._timer.start()

    def look(self, again: bool = False) -> None:
        """Ring if it is time. Costs next to nothing, so every page that opens may ask."""
        at = self.at
        if at is None:
            return
        if self._clock() < at:
            if again:
                self.set(at)
            return
        with self._lock:
            if self.at != at:
                return  # Another thread was faster.
            self.at = None
        self._ring()

    @property
    def waits(self) -> bool:
        return self._timer is not None and self._timer.is_alive()

    def close(self) -> None:
        with self._lock:
            self._closed = True
        self.set(None)
