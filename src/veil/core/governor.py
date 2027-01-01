# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Lets Veil step back while somebody needs the whole computer, such as for a game or a recording.

Nothing here watches the computer. It looks once when work is about to start, or when a message is about to pop up. Only
while work waits for a calmer moment, it looks again every few minutes. What it sees is never written down.
"""

from __future__ import annotations

import logging
import os
import sys
import threading
import time
from collections.abc import Callable, Hashable, Sequence
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Protocol

from veil.core.memory import free_memory

log = logging.getLogger("veil")

# How much of the processor others have to use until Veil steps back. 0: it never does.
LIMITS = {"Early": 40, "Balanced": 65, "Late": 85, "Never": 0}
USUAL = "Balanced"
GRAPHICS = 60  # Percent. A game can leave most of the processor alone.
LITTLE_MEMORY = 768 * 1024**2
GLANCE = 0.25  # Seconds between two looks at the counters of the processor.
FRESH = 20.0  # For so long, one look counts for everybody who asks.
RECENT = 60.0
AGAIN = 300.0
MAX_NAMES = 10
MAX_THREADS = 16
_GRAPHICS = "/sys/class/drm"


@dataclass(frozen=True)
class Load:
    """What one look has shown. ``why`` is empty while the computer has time."""

    why: str = ""  # "processor", "graphics", "memory", "screen" or "program".
    processor: float | None = (
        None  # Percent, without the work of Veil's helpers where the system can tell them apart.
    )

    @property
    def busy(self) -> bool:
        return bool(self.why)


class Senses(Protocol):
    """What the governor asks the system. Every answer may be None or empty: then this says nothing."""

    tells_apart: (
        bool  # Whether the counters leave out programs with low priority, which includes Veil's helpers.
    )

    def processor(self) -> tuple[int, int] | None:
        """Return the time that programs of normal priority have used, and all time. Both only ever grow."""

    def load(self) -> float | None:
        """Return the load of the last minute as a part of all processors, for systems without such counters."""

    def graphics(self) -> int | None: ...

    def memory(self) -> int | None: ...

    def full_screen(self) -> bool: ...

    def programs(self) -> set[str]:
        """Return the names of all running programs in small letters."""


def plain_name(name: str) -> str:
    """Linux only keeps the first 15 letters."""
    return name.strip().lower().removesuffix(".exe")[:15].strip()


class SystemSenses:
    tells_apart = sys.platform == "linux"

    def processor(self) -> tuple[int, int] | None:
        if sys.platform == "win32":
            from veil.core import windows

            return windows.processor_times()
        if sys.platform == "linux":
            try:
                with Path("/proc/stat").open("rb") as file:
                    user, nice, system, idle, waiting, *more = map(int, file.readline().split()[1:9])
            except (OSError, ValueError):
                return None
            used = user + system + sum(more)
            return used, used + nice + idle + waiting
        return None

    def load(self) -> float | None:
        return quick_load() if sys.platform == "darwin" else None

    def graphics(self) -> int | None:
        if sys.platform != "linux":
            return None
        found = []
        try:
            for file in Path(_GRAPHICS).glob("card[0-9]/device/gpu_busy_percent"):
                found.append(int(file.read_text("ascii")))
        except (OSError, ValueError):
            pass
        return max(found, default=None)

    def memory(self) -> int | None:
        return None if sys.platform == "darwin" else free_memory()

    def full_screen(self) -> bool:
        if sys.platform == "win32":
            from veil.core import windows

            return windows.is_full_screen()
        return False

    def programs(self) -> set[str]:
        if sys.platform == "win32":
            from veil.core import windows

            return {plain_name(name) for name in windows.program_names()}
        if sys.platform == "linux":
            found = set()
            for entry in Path("/proc").iterdir():
                if entry.name.isdecimal():
                    try:
                        found.add(plain_name((entry / "comm").read_text("utf-8", "replace")))
                    except OSError:
                        continue  # It has just ended.
            return found
        from veil.core.process import ProcessError, run

        try:
            shown = run(Path("/bin/ps"), ["-axco", "comm="], timeout=5).output
        except ProcessError:
            return set()
        return {plain_name(name) for name in shown.decode("utf-8", "replace").splitlines()}


def quick_load() -> float | None:
    """The load of macOS over the last minute, as a part of all processors. It costs nothing to ask."""
    if sys.platform == "win32":
        return None
    try:
        return os.getloadavg()[0] / (os.cpu_count() or 1)
    except OSError:
        return None


class Governor:
    """One for the whole computer. All methods may be called by any thread, but ``look`` can take a quarter of a second."""

    def __init__(self, limit: Callable[[], int] = lambda: LIMITS[USUAL], names: Callable[[], Sequence[str]] = tuple,
                 senses: Senses | None = None, now: Callable[[], float] = time.monotonic,
                 pause: Callable[[float], None] = time.sleep) -> None:  # fmt: skip
        self._limit, self._names, self._now, self._pause = limit, names, now, pause
        self._senses: Senses = senses or SystemSenses()
        self._looking = threading.Lock()
        self._lock = threading.Lock()
        self._last: tuple[float, Load] | None = None
        self._waiting: dict[Hashable, tuple[Callable[[], None], Callable[[], None]]] = {}
        self._thread: threading.Thread | None = None
        self._ended = False
        self._again = threading.Event()
        # Whether waiting work has to wait longer, because the last look has shown no time for it.
        self.holds = False
        # How many jobs of Veil run at the moment.
        self.working: Callable[[], int] = lambda: 0
        # Whoever wants to know that background work has to wait now, and why.
        self.on_hold: Callable[[str], None] = lambda why: None

    # --- Looking ---

    def look(self) -> Load:
        """Look at the computer now, unless somebody has just done so."""
        with self._looking:
            if self._last and self._now() - self._last[0] < FRESH:
                return self._last[1]
            try:
                load = self._look()
            except Exception:  # Then nobody is held up, and nobody asks again and again.
                log.exception("The load of the computer is unknown")
                load = Load()
            self._last = self._now(), load
            return load

    def _look(self) -> Load:
        limit = self._limit()
        if not limit:
            return Load()
        senses = self._senses
        processor = self._processor()
        names = {plain_name(name) for name in self._names()} - {""}
        if senses.full_screen():
            return Load("screen", processor)
        if names and names & senses.programs():
            return Load("program", processor)
        if (senses.graphics() or 0) >= GRAPHICS:
            return Load("graphics", processor)
        if processor is not None and processor >= limit:
            return Load("processor", processor)
        memory = senses.memory()
        if memory is not None and memory < LITTLE_MEMORY:
            return Load("memory", processor)
        return Load("", processor)

    def _processor(self) -> float | None:
        if not self._senses.tells_apart and self.working() > 1:
            return None  # This would be the work of Veil itself.
        before = self._senses.processor()
        if before is None:
            load = self._senses.load()
            return None if load is None else min(100.0, load * 100)
        self._pause(GLANCE)
        after = self._senses.processor()
        if after is None or after[1] <= before[1]:
            return None
        return 100 * (after[0] - before[0]) / (after[1] - before[1])

    def forget(self) -> None:
        """The settings have changed, so the last look says nothing any more."""
        with self._looking:
            self._last = None
        self._again.set()

    @property
    def last(self) -> Load | None:
        """What the last look has shown, if that was only a moment ago."""
        last = self._last
        return last[1] if last and self._now() - last[0] < RECENT else None

    @property
    def busy(self) -> bool:
        last = self.last
        return last is not None and last.busy

    def threads(self) -> int:
        """How many threads one helper may use. Some of the processor always stays free."""
        cores = os.cpu_count() or 2
        if self.look().busy:
            return max(1, min(2, cores // 4))
        return max(1, min(MAX_THREADS, cores - max(1, cores // 4)))

    # --- Waiting ---

    def is_calm(self) -> bool:
        """Whether a look of this moment has shown that there is time. It never looks itself."""
        if not self._limit():
            return True
        last = self._last
        return last is not None and self._now() - last[0] < FRESH and not last[1].busy

    def when_calm(self, key: Hashable, tell: Callable[[], None], wait: Callable[[], None]) -> None:
        """Call ``tell`` from another thread as soon as the computer has time, and ``wait`` if it has none at first."""
        with self._lock:
            if self._ended:
                return
            self._waiting[key] = tell, wait
            if self._thread is None:
                self._thread = threading.Thread(target=self._wait, daemon=True, name="governor")
                self._thread.start()

    def forget_waiting(self, key: Hashable) -> None:
        with self._lock:
            self._waiting.pop(key, None)

    def _wait(self) -> None:
        while True:
            load = self.look()
            calm = not load.busy
            with self._lock:
                if not self._waiting or self._ended:
                    self._thread, self.holds = None, False
                    return
                if calm:
                    actions = [tell for tell, _ in self._waiting.values()]
                    self._waiting.clear()
                else:
                    actions = [] if self.holds else [wait for _, wait in self._waiting.values()]
                    if not self.holds:
                        actions.append(partial(self.on_hold, load.why))
                self.holds = not calm
            for action in actions:
                try:
                    action()
                except Exception:
                    log.exception("Waiting work could not start")
            if not calm:
                self._again.wait(AGAIN)
                self._again.clear()

    def close(self) -> None:
        with self._lock:
            self._waiting.clear()
            self._ended = True
        self._again.set()
        if (thread := self._thread) is not None:
            thread.join(2.0)
