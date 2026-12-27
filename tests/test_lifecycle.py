# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""When something rests and when it wakes up. The clock of these tests only moves when they say so."""

from __future__ import annotations

import threading
from collections.abc import Iterator

import pytest

from tests.helpers import wait_for
from veil.core.lifecycle import LONGEST, MAX_STRAIN, PAUSE, Lifecycle, Rhythm

USUAL = 600.0


# --- How long something stays warm ---


def test_whoever_comes_back_soon_is_waited_for() -> None:
    rhythm = Rhythm()
    assert rhythm.patience(USUAL) == USUAL
    for _ in range(8):
        rhythm.used_after(900)
    assert rhythm.patience(USUAL) == pytest.approx(1350), "somebody who comes every quarter of an hour"
    assert rhythm.patience(180) == 90, "but not if the owner wants to save memory"


def test_whoever_comes_rarely_is_not_waited_for() -> None:
    rhythm = Rhythm()
    rhythm.used_after(86400)
    assert rhythm.patience(USUAL) == USUAL / 2


def test_one_visit_is_not_a_rhythm() -> None:
    rhythm = Rhythm()
    for _ in range(100):
        rhythm.used_after(PAUSE - 1)
    assert rhythm.gap == 0


def test_what_is_needed_right_after_it_went_to_rest_stays_longer() -> None:
    """Otherwise Veil would put the same thing away and get it back all day."""
    rhythm = Rhythm()
    waits = []
    for _ in range(8):
        waits.append(rhythm.patience(USUAL))
        rhythm.woken_after(5, USUAL)
    assert waits[:4] == [600, 1200, 2400, 4800] and rhythm.strain == MAX_STRAIN
    assert max(waits) <= LONGEST
    rhythm.woken_after(waits[-1] * 5, USUAL)
    assert rhythm.strain == MAX_STRAIN - 1, "a long rest shows that it was right"


# --- The thread ---


class Bed:
    """Sleeps until somebody wakes it, and remembers for how long it wanted to."""

    def __init__(self) -> None:
        self.wanted: list[float] = []
        self.sleeps = False
        self._woken = threading.Event()

    def until(self, at: float) -> None:
        self.wanted.append(at)
        self.sleeps = True
        assert self._woken.wait(20)
        self.sleeps = False
        self._woken.clear()

    def wake(self) -> None:
        self._woken.set()

    def close(self) -> None:
        pass


class Thing:
    """Something that wants to rest at a moment."""

    def __init__(self, at: float | None = None) -> None:
        self.at = at
        self.rested = self.relaxed = self.asked = 0
        self.fails = False

    def next_time(self, usual: float) -> float | None:
        self.asked += 1
        return self.at

    def work(self, usual: float, *, everything: bool = False) -> int:
        if self.fails:
            raise RuntimeError("broken on purpose")
        if self.at is None or (self.at > World.now and not everything):
            return 0
        self.at = None
        self.rested += 1
        return 1

    def relax(self) -> None:
        self.relaxed += 1


class World:
    now = 0.0


@pytest.fixture
def bed(monkeypatch: pytest.MonkeyPatch) -> Bed:
    monkeypatch.setattr(World, "now", 1000.0)
    return Bed()


@pytest.fixture
def life(bed: Bed) -> Iterator[Lifecycle]:
    life = Lifecycle(lambda: USUAL, clock=lambda: World.now, sleeper=lambda: bed)
    yield life
    life.close()


def test_without_anything_to_wait_for_there_is_no_thread(life: Lifecycle) -> None:
    life.join(Thing())
    life.start()
    assert not life.waits


def test_it_sleeps_once_until_the_exact_moment(life: Lifecycle, bed: Bed) -> None:
    first, second = Thing(1500.0), Thing(1300.0)
    life.join(first)
    life.join(second)
    life.start()
    wait_for(lambda: bed.sleeps)
    assert bed.wanted == [1300.0]
    life.look(1400.0)  # Later than what is planned, so nothing has to wake up for it.
    assert bed.wanted == [1300.0] and bed.sleeps
    World.now = 1300.0
    bed.wake()
    wait_for(lambda: bed.wanted == [1300.0, 1500.0])
    assert (first.rested, second.rested, first.relaxed) == (0, 1, 1)
    World.now = 1500.0
    bed.wake()
    wait_for(lambda: not life.waits)
    assert first.rested == 1, "and then there is nothing left that could wake up"


def test_an_earlier_moment_wakes_it(life: Lifecycle, bed: Bed) -> None:
    thing = Thing(5000.0)
    life.join(thing)
    life.start()
    wait_for(lambda: bed.sleeps)
    thing.at = 2000.0
    life.look(2000.0)
    wait_for(lambda: bed.wanted == [5000.0, 2000.0])


def test_what_cannot_rest_is_not_asked_all_the_time(life: Lifecycle, bed: Bed) -> None:
    broken, fine = Thing(1000.0), Thing(1000.0)
    broken.fails = True
    life.join(broken)
    life.join(fine)
    life.start()
    wait_for(lambda: bed.sleeps)
    assert fine.rested == 1 and bed.wanted == [1000.0 + PAUSE]


def test_a_moment_that_comes_while_it_looks_around_is_not_missed(life: Lifecycle, bed: Bed) -> None:
    """The clock of Windows only moves in steps, so this happens there more often. It once cost a whole minute."""

    class Late(Thing):
        def work(self, usual: float, *, everything: bool = False) -> int:
            done = super().work(usual, everything=everything)
            World.now = max(World.now, 1300.0)  # It was not due yet, and is now.
            return done

    late = Late(1300.0)
    life.join(late)
    life.start()
    wait_for(lambda: bed.sleeps)
    assert bed.wanted == [1300.0]
    bed.wake()
    wait_for(lambda: late.rested == 1)


def test_everything_can_rest_at_once(life: Lifecycle) -> None:
    late, never = Thing(9000.0), Thing()
    life.join(late)
    life.join(never)
    assert life.rest() == 0 and life.freed is None
    assert life.rest(everything=True) == 1 and late.rested == 1
    assert life.freed is not None and min(life.freed) > 0
