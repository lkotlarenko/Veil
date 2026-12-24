# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Wakes up once when a calendar elsewhere should be updated.

There is one thread that sleeps until that moment, and no thread at all if nobody wants automatic updates.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable

from veil.core.sleeper import Sleeper, make_sleeper

log = logging.getLogger("veil")


class Timer:
    """``due`` starts whatever has to happen now, and ``next_time`` tells when to wake up again."""

    def __init__(self, next_time: Callable[[], float | None], due: Callable[[], None], clock: Callable[[], float] = time.time,
                 sleeper: Callable[[], Sleeper] = make_sleeper) -> None:  # fmt: skip
        self._next_time = next_time
        self._due = due
        self._clock = clock
        self._make = sleeper
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._sleeper: Sleeper | None = None
        self._closed = False

    def look_again(self) -> None:
        """Call this after every change of what is wanted."""
        with self._lock:
            if self._closed:
                return
            if self._sleeper is not None:
                self._sleeper.wake()
            elif self._next_time() is not None:
                self._sleeper = self._make()
                self._thread = threading.Thread(target=self._run, args=(self._sleeper,), name="calendar-updates", daemon=True)  # fmt: skip
                self._thread.start()

    def _run(self, sleeper: Sleeper) -> None:
        while True:
            with self._lock:
                at = None if self._closed else self._next_time()
                if at is None:
                    self._sleeper = self._thread = None
                    sleeper.close()
                    return
            if at > self._clock():
                sleeper.until(at)
                continue
            try:
                self._due()
            except Exception as exc:
                log.warning("Updating calendars did not start: %s", type(exc).__name__)
                sleeper.until(self._clock() + 60.0)

    def close(self) -> None:
        with self._lock:
            self._closed = True
            thread = self._thread
            if self._sleeper is not None:
                self._sleeper.wake()
        if thread is not None and thread is not threading.current_thread():
            thread.join(5)
