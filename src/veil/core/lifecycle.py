# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""When something in Veil goes to rest, and when it has to wake up by itself.

An addon is cold until somebody uses it. Then it is warm. If nobody needs it for a while, it rests: it lets go of its memory and its
helpers, and the next use wakes it again. The same goes for the whole space of a person who is not there.

Nothing here looks around regularly. One thread sleeps until the exact moment at which the next thing may rest or has to wake up. If
there is no such moment, there is no thread.
"""

from __future__ import annotations

import ctypes
import gc
import logging
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from veil.core.condition import own_memory
from veil.core.sleeper import Sleeper, make_sleeper

log = logging.getLogger("veil")

COLD, WARM, RESTING = "cold", "warm", "resting"
# How long something waits for its next use, in seconds, before it is known how it is used.
PATIENCE = {"Soon": 180.0, "Balanced": 600.0, "Late": 1800.0, "Never": 0.0}
USUAL = "Balanced"
PAUSE = 60.0  # Anything shorter is still the same visit.
MOST = 4.0  # Somebody who comes back within so many times the usual patience is worth waiting for.
MAX_STRAIN = 4
LONGEST = 4 * 3600.0
RETRY = 600.0  # If something could not do what it woke up for.
STOP_TIMEOUT = 5.0


@dataclass
class Rhythm:
    """How somebody uses one part of Veil, and how long it is worth to keep it warm.

    ``gap`` is the usual pause between two uses. ``strain`` grows whenever something is needed again right after it went to rest, and
    each step doubles the patience. So Veil never spends its time with putting the same thing away and getting it back.
    """

    gap: float = 0.0
    strain: int = 0
    wakes: int = 0

    def used_after(self, pause: float) -> None:
        if pause >= PAUSE:
            self.gap = pause if not self.gap else 0.7 * self.gap + 0.3 * pause

    def patience(self, usual: float) -> float:
        """How long to wait after the last use. ``usual`` is what the owner chose."""
        wait = usual
        if self.gap:
            back_soon = 1.5 * self.gap
            # Waiting for somebody who comes back much later only costs memory.
            wait = max(usual, back_soon) if back_soon <= MOST * usual else usual / 2
        return min(LONGEST, wait * 2.0**self.strain)

    def woken_after(self, rest: float, usual: float) -> None:
        """It was needed again after it rested for so long."""
        wait = self.patience(usual)
        if rest < wait:
            self.strain = min(MAX_STRAIN, self.strain + 1)
        elif rest > MOST * wait:
            self.strain = max(0, self.strain - 1)


class Group(Protocol):
    """Things that rest and wake up. All times are those of the clock on the wall. ``usual`` is the patience in seconds, or 0 for no rest."""

    def next_time(self, usual: float) -> float | None:
        """When something may rest or has to wake up. It has to be quick."""

    def work(self, usual: float, *, everything: bool = False) -> int:
        """Do what is due. Return how many things went to rest. With ``everything``, whatever nobody uses at the moment is due."""

    def relax(self) -> None:
        """Let go of memory that is only kept to be quicker next time."""


def _find_trim() -> Callable[[int], int] | None:
    """The C library of most Linux systems keeps freed memory until somebody asks for it."""
    if sys.platform != "linux":
        return None
    try:
        library = ctypes.CDLL(None)
        library.gnu_get_libc_version  # noqa: B018 - only there in this C library
        trim = library.malloc_trim
    except (OSError, AttributeError):
        return None
    trim.argtypes, trim.restype = [ctypes.c_size_t], ctypes.c_int
    return trim


class Lifecycle:
    """All methods may be called by any thread, also while the lock of a database is held."""

    def __init__(self, usual: Callable[[], float] = lambda: PATIENCE[USUAL], *, clock: Callable[[], float] = time.time,
                 sleeper: Callable[[], Sleeper] = make_sleeper) -> None:  # fmt: skip
        self._usual = usual
        self._clock = clock
        self._make_sleeper = sleeper
        self._trim = _find_trim()
        self._lock = threading.Lock()  # Nothing else is called while it is held.
        self._groups: tuple[Group, ...] = ()
        self._thread: threading.Thread | None = None
        self._sleeper: Sleeper | None = None
        self._planned: float | None = None
        self._again = False
        self._started = self._closed = False
        # The memory of Veil before and after something went to rest for the last time, in bytes.
        self.freed: tuple[int, int] | None = None

    @property
    def usual(self) -> float:
        return self._usual()

    def join(self, group: Group) -> None:
        with self._lock:
            self._groups = (*self._groups, group)
        self.look()

    def leave(self, group: Group) -> None:
        with self._lock:
            self._groups = tuple(other for other in self._groups if other is not group)

    @property
    def waits(self) -> bool:
        """Whether there is a thread."""
        thread = self._thread
        return thread is not None and thread.is_alive()

    def look(self, at: float | None = None) -> None:
        """Something changed. With ``at``, only a moment that is earlier than the planned one matters."""
        with self._lock:
            if not self._started or self._closed:
                return
            if self._thread is not None:
                if at is not None and self._planned is not None and self._planned <= at:
                    return
                self._again = True
                if self._sleeper is not None:
                    self._sleeper.wake()
                return
            self._again = True
            self._thread = threading.Thread(target=self._run, daemon=True, name="lifecycle")
            self._thread.start()

    def start(self) -> None:
        with self._lock:
            self._started = True
        # Without anything to wait for, there is no need for a thread that finds that out.
        if self._next() is not None:
            self.look()

    def _next(self) -> float | None:
        usual = self.usual
        times = [at for group in self._groups if (at := group.next_time(usual)) is not None]
        return min(times, default=None)

    def _run(self) -> None:
        sleeper = self._make_sleeper()
        with self._lock:
            self._sleeper = sleeper
        try:
            while True:
                with self._lock:
                    self._again, self._planned = False, None
                at = self._work()
                with self._lock:
                    if self._closed or (at is None and not self._again):
                        self._thread = self._sleeper = self._planned = None
                        return
                    if self._again or at is None:
                        continue
                    self._planned = at
                sleeper.until(at)
        except Exception:
            log.exception("Nothing goes to rest any more")
            with self._lock:
                self._thread = self._sleeper = self._planned = None
        finally:
            sleeper.close()

    def _work(self) -> float | None:
        began = self._clock()
        self.rest()
        if self._closed:
            return None
        at = self._next()
        # Whatever was due before and still is could not be done just now, so there is no hurry. What became due meanwhile
        # was not tried yet.
        return at if at is None or at > began else self._clock() + PAUSE

    def rest(self, *, everything: bool = False) -> int:
        """Do what is due. With ``everything``, all that nobody uses right now goes to rest at once. Return how much did."""
        usual, before, rested = self.usual, own_memory(), 0
        for group in self._groups:
            if self._closed:
                return rested
            try:
                rested += group.work(usual, everything=everything)
            except Exception:
                log.exception("Something could not go to rest or wake up")
        if rested:
            self.relax()
            if before is not None and (after := own_memory()) is not None:
                self.freed = before, after
        return rested

    def relax(self) -> None:
        """Give memory back to the computer, after something let go of it."""
        for group in self._groups:
            group.relax()
        gc.collect()
        if self._trim is not None:
            self._trim(0)

    def close(self) -> None:
        with self._lock:
            self._closed = True
            thread = self._thread
            if self._sleeper is not None:
                self._sleeper.wake()
        if thread is not None and thread is not threading.current_thread():
            thread.join(STOP_TIMEOUT)
