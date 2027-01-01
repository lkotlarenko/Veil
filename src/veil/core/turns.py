# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Work that needs so much of a computer that only one of its kind runs at once."""

from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager

from veil.core.job import Job


class Turns:
    def __init__(self) -> None:
        self._change = threading.Condition()
        self._busy = False

    def take_now(self) -> bool:
        """Take the turn only if nobody has it. Then ``give`` has to follow."""
        with self._change:
            if self._busy:
                return False
            self._busy = True
            return True

    def give(self) -> None:
        with self._change:
            self._busy = False
            self._change.notify_all()

    @contextmanager
    def take(self, job: Job, waiting: str) -> Iterator[None]:
        """Wait until nobody else needs the processors for this. It costs nothing while it waits."""

        def wake() -> None:
            with self._change:
                self._change.notify_all()

        withdraw = job.on_stop(wake)
        try:
            with self._change:
                if self._busy:
                    job.progress(current=waiting)
                self._change.wait_for(lambda: not self._busy or job.stopping)
                job.check()
                self._busy = True
        finally:
            withdraw()
        try:
            yield
        finally:
            self.give()
