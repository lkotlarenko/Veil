# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Waiting for a moment without looking at the clock in between.

The usual ways of Python to wait do not count the time in which a computer sleeps. A reminder would come too late by that time.
Linux and Windows can wake a thread at a time of the clock instead, also right after a sleep or after somebody changed the clock.
"""

from __future__ import annotations

import os
import sys
import threading
import time
from collections.abc import Callable
from typing import Protocol

# Only where the system has nothing better: how long to wait in one go, so that a sleep of the computer is noticed.
NAP = 15 * 60.0


class Sleeper(Protocol):
    def until(self, at: float) -> None:
        """Wait until a time of the clock, until ``wake`` or until something changes the clock. It may also return for no reason."""

    def wake(self) -> None:
        """End the present or the next ``until``. Any thread may call this."""

    def close(self) -> None: ...


class PlainSleeper:
    """Works everywhere, but has to look again after a while."""

    def __init__(self, clock: Callable[[], float] = time.time) -> None:
        self._clock = clock
        self._woken = threading.Event()

    def until(self, at: float) -> None:
        self._woken.wait(min(NAP, max(0.0, at - self._clock())))
        self._woken.clear()

    def wake(self) -> None:
        self._woken.set()

    def close(self) -> None:
        pass


if sys.platform == "linux":
    import ctypes
    import select

    _REALTIME = 0
    _NONBLOCK, _CLOEXEC = os.O_NONBLOCK, os.O_CLOEXEC
    _ABSOLUTE, _CANCEL_ON_SET = 1, 2
    _LATEST = 2**40

    class _Times(ctypes.Structure):
        """Both times of ``itimerspec``: the pause for repeating, which stays zero, and the moment."""

        _fields_ = tuple((name, ctypes.c_long) for name in ("pause", "pause_rest", "seconds", "rest"))

    class SystemSleeper:
        """A timer of Linux on the clock of the wall."""

        def __init__(self) -> None:
            self._system = ctypes.CDLL(None, use_errno=True)
            self._timer = self._system.timerfd_create(_REALTIME, _NONBLOCK | _CLOEXEC)
            if self._timer < 0:
                raise OSError(ctypes.get_errno(), "There is no timer.")
            self._woken = os.eventfd(0, os.EFD_NONBLOCK | os.EFD_CLOEXEC)
            self._lock = threading.Lock()

        def until(self, at: float) -> None:
            seconds, rest = divmod(max(0.001, min(at, _LATEST)), 1)
            times = _Times(0, 0, int(seconds), int(rest * 1e9))
            if self._system.timerfd_settime(
                self._timer, _ABSOLUTE | _CANCEL_ON_SET, ctypes.byref(times), None
            ):
                raise OSError(ctypes.get_errno(), "The timer cannot be set.")
            waiting = select.poll()
            waiting.register(self._timer, select.POLLIN)
            waiting.register(self._woken, select.POLLIN)
            waiting.poll()
            for file in (self._timer, self._woken):
                try:
                    os.read(file, 8)
                except OSError:
                    pass  # It was the other one, or the clock was changed.

        def wake(self) -> None:
            with self._lock:
                if self._woken >= 0:
                    os.eventfd_write(self._woken, 1)

        def close(self) -> None:
            with self._lock:
                os.close(self._timer)
                os.close(self._woken)
                self._timer = self._woken = -1


elif sys.platform == "win32":
    from veil.core.windows import ClockTimer as SystemSleeper
else:
    SystemSleeper = PlainSleeper


def make_sleeper() -> Sleeper:
    try:
        return SystemSleeper()
    except (OSError, AttributeError):
        return PlainSleeper()
