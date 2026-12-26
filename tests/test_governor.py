# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Veil steps back while somebody needs the whole computer. The computer of these tests is made up."""

from __future__ import annotations

import os
import sys
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from tests.helpers import wait_for
from veil.core import governor
from veil.core.condition import own_memory, processor_times
from veil.core.database import Database
from veil.core.events import EventBus
from veil.core.governor import LIMITS, Governor, SystemSenses, plain_name
from veil.core.job import QUEUED, RUNNING, SUCCEEDED, JobHandler
from veil.core.jobs import MIGRATIONS, JobEngine, Lanes
from veil.core.memory import free_memory
from veil.core.process import RunningProcess, passed_environment, run


class Computer:
    """What the governor would see."""

    tells_apart = True

    def __init__(self) -> None:
        self.work, self.graphic, self.free = 5, 0, 8 * 1024**3
        self.screen, self.names = False, {"systemd", "shell"}
        self.now, self.looks, self._used, self._all = 1000.0, 0, 0, 0

    def processor(self) -> tuple[int, int] | None:
        self.looks += 1
        self._used, self._all = self._used + self.work, self._all + 100
        return self._used, self._all

    def load(self) -> float | None:
        return None

    def graphics(self) -> int | None:
        return self.graphic

    def memory(self) -> int | None:
        return self.free

    def full_screen(self) -> bool:
        return self.screen

    def programs(self) -> set[str]:
        return self.names


@pytest.fixture
def computer() -> Computer:
    return Computer()


def govern(computer: Computer, limit: str = "Balanced", names: str = "") -> Governor:
    return Governor(lambda: LIMITS[limit], lambda: names.split(","), computer, lambda: computer.now, lambda seconds: None)  # fmt: skip


@pytest.mark.parametrize(
    ("change", "why"),
    [({}, ""), ({"work": 90}, "processor"), ({"work": 64}, ""), ({"graphic": 95}, "graphics"), ({"free": 100}, "memory"),
     ({"screen": True}, "screen"), ({"names": {"mygame"}}, "program"), ({"names": {"mygame2"}}, "")],
)  # fmt: skip
def test_one_look_shows_whether_somebody_needs_the_computer(
    computer: Computer, change: dict[str, Any], why: str
) -> None:
    for name, value in change.items():
        setattr(computer, name, value)
    assert govern(computer, names=" MyGame.exe , ,").look().why == why


def test_the_owner_decides_when_veil_steps_back(computer: Computer) -> None:
    computer.work = 50
    assert govern(computer, "Early").look().busy and not govern(computer, "Late").look().busy
    computer.work = 100
    never = govern(computer, "Never")
    looks = computer.looks
    assert not never.look().busy and never.is_calm() and computer.looks == looks


def test_one_look_is_enough_for_everybody_who_asks_soon(computer: Computer) -> None:
    govern_it = govern(computer)
    govern_it.look()
    looks = computer.looks
    computer.now += governor.FRESH - 1
    assert not govern_it.look().busy and computer.looks == looks
    computer.now += 2
    computer.work = 99
    assert govern_it.look().busy and computer.looks > looks
    assert govern_it.busy
    computer.now += governor.RECENT + 1
    assert not govern_it.busy, "an old look says nothing"


def test_a_system_that_does_not_answer_holds_nobody_up(computer: Computer, caplog: Any) -> None:
    def broken() -> set[str]:
        raise OSError("nobody knows")

    computer.programs = broken  # type: ignore[method-assign]
    it = govern(computer, names="game")
    assert not it.look().busy and it.is_calm()
    looks = computer.looks
    it.look()
    assert computer.looks == looks, "a failure is not asked for again and again"


def test_helpers_use_fewer_threads_while_the_computer_is_busy(
    computer: Computer, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(os, "cpu_count", lambda: 16)
    assert govern(computer).threads() == 12
    computer.work = 99
    assert govern(computer).threads() == 2
    monkeypatch.setattr(os, "cpu_count", lambda: 1)
    assert govern(computer).threads() == 1


# --- Work ---


@pytest.fixture
def engine(tmp_path: Path, computer: Computer) -> Iterator[JobEngine]:
    database = Database(tmp_path / "veil.db")
    database.migrate({"jobs": MIGRATIONS})
    it = govern(computer)
    engine = JobEngine(database, EventBus(), tmp_path / "jobs", lanes=Lanes(governor=it))
    engine.start()
    yield engine
    engine.close()
    it.close()
    database.close()


def test_background_work_waits_for_a_calm_computer(
    engine: JobEngine, computer: Computer, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(governor, "AGAIN", 0.02)
    engine.register("test", {"tidy": JobHandler(lambda job, params: {})})
    computer.work = 99
    job = engine.submit("test", "tidy", {}, title="Tidy", background=True)
    wait_for(lambda: engine.governor.holds)
    found = engine.get(job.id)
    assert found and found.state == QUEUED and found.snapshot()["patient"] is True
    computer.work, computer.now = 5, computer.now + 1000
    wait_for(lambda: (done := engine.get(job.id)) is not None and done.state == SUCCEEDED)
    wait_for(lambda: not engine.governor.holds)
    assert not [thread for thread in threading.enumerate() if thread.name == "governor"], "nothing goes on looking"  # fmt: skip


def test_what_somebody_asked_for_starts_at_once(engine: JobEngine, computer: Computer) -> None:
    engine.register("test", {"tidy": JobHandler(lambda job, params: {}, parallel=2)})
    computer.work = 99
    waiting = engine.submit("test", "tidy", {}, title="By itself", background=True)
    wait_for(lambda: engine.governor.holds)
    asked = engine.submit("test", "tidy", {}, title="Asked for")
    wait_for(lambda: (done := engine.get(asked.id)) is not None and done.state == SUCCEEDED)
    assert engine.get(waiting.id).state == QUEUED  # type: ignore[union-attr]
    assert engine.hurry(waiting.id) and not engine.hurry(asked.id)
    wait_for(lambda: (done := engine.get(waiting.id)) is not None and done.state == SUCCEEDED)


def test_only_one_task_runs_while_the_computer_is_busy(engine: JobEngine, computer: Computer) -> None:
    go_on = threading.Event()
    engine.register("test", {"long": JobHandler(lambda job, params: {"done": go_on.wait(20)}, parallel=3)})
    computer.work = 99
    assert engine.governor.look().busy
    jobs = [engine.submit("test", "long", {}, title=str(number)) for number in range(3)]
    states = [engine.get(job.id).state for job in jobs]  # type: ignore[union-attr]
    assert states == [RUNNING, QUEUED, QUEUED]
    go_on.set()
    for job in jobs:
        wait_for(lambda job=job: engine.get(job.id).state == SUCCEEDED)  # type: ignore[misc, union-attr]


def test_background_work_never_waits_forever(
    engine: JobEngine, computer: Computer, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("veil.core.jobs.PATIENCE", 0.0)
    engine.register("test", {"tidy": JobHandler(lambda job, params: {})})
    computer.work = 99
    job = engine.submit("test", "tidy", {}, title="Tidy", background=True)
    wait_for(lambda: engine.get(job.id).state == SUCCEEDED)  # type: ignore[union-attr]


# --- The real computer of this test ---


def test_the_system_answers() -> None:
    senses = SystemSenses()
    if sys.platform != "darwin":
        assert (times := senses.processor()) and 0 < times[0] < times[1]
        assert (memory := senses.memory()) and memory == pytest.approx(free_memory(), rel=0.5)
    assert plain_name(Path(sys.executable).name)[:6] in {name[:6] for name in senses.programs()}
    assert senses.full_screen() in {True, False}
    assert (all_times := processor_times()) and 0 < all_times[0] < all_times[1]
    assert (own := own_memory()) and 5 * 1024**2 < own < 8 * 1024**3


def _priority(process: RunningProcess | None) -> Any:
    """The priority of a helper, or of the tests themselves."""
    if sys.platform == "win32":
        import ctypes

        kernel = ctypes.WinDLL("kernel32")
        kernel.GetCurrentProcess.restype = ctypes.c_void_p
        kernel.GetPriorityClass.argtypes = [ctypes.c_void_p]
        handle = int(process._process._handle) if process else kernel.GetCurrentProcess()  # type: ignore[attr-defined]
        return kernel.GetPriorityClass(handle)
    return os.getpriority(os.PRIO_PROCESS, process._process.pid if process else 0)


@pytest.mark.parametrize("polite", [True, False])
def test_heavy_helpers_let_others_go_first(polite: bool) -> None:
    usual = _priority(None)  # A helper inherits it, and the tests may run with a low one themselves.
    process = RunningProcess(
        [sys.executable, "-c", "input()"], None, passed_environment(), talk=True, polite=polite
    )
    try:
        found = _priority(process)
        if sys.platform == "win32":
            assert found == (0x4000 if polite else usual)
        else:
            assert found == (max(10, usual) if polite else usual)
        if sys.platform == "linux" and os.uname().machine == "x86_64":
            import ctypes

            level = ctypes.CDLL(None).syscall(252, 1, process._process.pid)
            assert (level >> 13 == 3) is polite, "the disk is for others first, too"
    finally:
        process.close()


@pytest.mark.parametrize(
    ("load", "why", "percent"),
    [(0.2, "", 20), (0.9, "processor", 90), (4.0, "processor", 100), (None, "", None)],
)
def test_the_load_of_the_last_minute_counts_where_there_are_no_counters(
    computer: Computer, monkeypatch: pytest.MonkeyPatch, load: float | None, why: str, percent: int | None
) -> None:
    monkeypatch.setattr(computer, "processor", lambda: None)
    monkeypatch.setattr(computer, "load", lambda: load)
    look = govern(computer).look()
    assert (look.why, look.processor) == (why, percent if percent is None else pytest.approx(percent))


@pytest.mark.skipif(sys.platform == "win32", reason="Windows sets this for the whole group")
def test_what_a_helper_starts_is_as_polite_as_the_helper() -> None:
    code = "import subprocess,sys,time; time.sleep(.3); subprocess.run([sys.executable, '-c', 'import os; print(os.nice(0))'])"
    result = run(Path(sys.executable), ["-c", code], timeout=30, polite=True, environment={"PATH": os.defpath})  # fmt: skip
    assert int(result.output) >= 10
