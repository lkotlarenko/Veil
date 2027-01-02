# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from tests.helpers import finish, wait_for
from veil.core import jobs
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.events import EventBus
from veil.core.job import (
    CANCELLED,
    DISK_RESERVE,
    FAILED,
    QUEUED,
    RUNNING,
    SPACE_CHECK_INTERVAL,
    SUCCEEDED,
    Job,
    JobHandler,
)
from veil.core.jobs import MAX_WAITING_JOBS, JobEngine

Run = Callable[[Job, dict[str, Any]], dict[str, Any]]


class Clock:
    now = 1000.0

    def __call__(self) -> float:
        return self.now


class Setup:
    """An engine that can be restarted on the same files."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.clock = Clock()
        self.free = 100 * DISK_RESERVE
        self.engines: list[tuple[JobEngine, Database]] = []

    def start(self, run: Run, *, wait: bool = False, **options: Any) -> JobEngine:
        database = Database(self.folder / "veil.db")
        database.migrate({"jobs": jobs.MIGRATIONS})
        engine = JobEngine(
            database, EventBus(), self.folder / "jobs", free_space=lambda path: self.free, clock=self.clock
        )
        engine.register("test", {"work": JobHandler(run=run, **options)})
        engine.start(wait=wait)
        self.engines.append((engine, database))
        return engine

    def crash(self) -> None:
        """Forget the engine as if the computer had lost power."""
        engine, database = self.engines.pop()
        # After a real crash no thread is left to write down how its job ended.
        engine._finish = lambda *args, **kwargs: None  # type: ignore[method-assign]
        engine._closed = True
        threads = list(engine._threads)
        for job in list(engine._running.values()):
            job.stop("crash")
        for thread in threads:
            thread.join(10)
        database.close()

    def close(self) -> None:
        for engine, database in self.engines:
            engine.close()
            database.close()


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[Setup]:
    value = Setup(tmp_path)
    yield value
    value.close()


def write_file(job: Job, params: dict[str, Any]) -> dict[str, Any]:
    (job.folder / "result.txt").write_text(params["text"])
    job.check(len(params["text"]))
    job.file = "result.txt"
    return {"length": len(params["text"])}


def wait_until_stopped(job: Job, params: dict[str, Any]) -> dict[str, Any]:
    while True:
        job.pause(30)


def submit(engine: JobEngine, **params: Any) -> Job:
    return engine.submit("test", "work", params, title="Test")


def test_a_result_is_kept_until_it_expires(setup: Setup) -> None:
    engine = setup.start(write_file, keep=100.0)
    job = finish(engine, submit(engine, text="hello").id)
    assert (job.state, job.result, job.size) == (SUCCEEDED, {"length": 5}, 5)
    assert (job.folder / job.file).read_text() == "hello"
    assert "hello" not in str(engine._database.read("SELECT params FROM jobs")[0]["params"])
    setup.clock.now += 99
    assert engine.get(job.id) is not None
    setup.clock.now += 2
    assert engine.get(job.id) is None
    assert not job.folder.exists()


def test_a_finished_job_survives_a_restart(setup: Setup) -> None:
    engine = setup.start(write_file)
    job = finish(engine, submit(engine, text="hello").id)
    setup.close()
    setup.engines.clear()
    again = setup.start(write_file).get(job.id)
    assert again is not None
    assert (again.folder / again.file).read_text() == "hello"


@pytest.mark.parametrize(("error", "message"), [
    (Problem("The site is offline."), "The site is offline."),
    (RuntimeError("password=hunter2 at /home/someone"), "Something went wrong. Please try again."),
])  # fmt: skip
def test_errors_are_explained_without_internals(
    setup: Setup, error: Exception, message: str, capsys: pytest.CaptureFixture[str]
) -> None:
    def fail(job: Job, params: dict[str, Any]) -> dict[str, Any]:
        (job.folder / "part").write_text("x")
        raise error

    engine = setup.start(fail)
    job = finish(engine, submit(engine).id)
    assert (job.state, job.error) == (FAILED, message)
    assert not job.folder.exists(), "a failed job must leave no files behind"


def test_only_some_jobs_run_at_once_and_the_queue_is_limited(setup: Setup) -> None:
    release = threading.Event()
    order: list[int] = []

    def work(job: Job, params: dict[str, Any]) -> dict[str, Any]:
        order.append(params["n"])
        job.on_stop(release.set)
        release.wait(30)
        return {}

    engine = setup.start(work, parallel=2)
    started = [submit(engine, n=n).id for n in range(MAX_WAITING_JOBS + 2)]
    states = [job.state for job in engine.all()]
    assert (states.count(RUNNING), states.count(QUEUED)) == (2, MAX_WAITING_JOBS)
    with pytest.raises(Problem, match="Too many"):
        submit(engine, n=99)
    assert engine.cancel(started[-1])
    waiting = engine.get(started[-1])
    assert waiting is not None and waiting.state == CANCELLED
    release.set()
    wait_for(lambda: all(job.state in {SUCCEEDED, CANCELLED} for job in engine.all()))
    assert sorted(order) == list(range(MAX_WAITING_JOBS + 1))


def test_cancelling_interrupts_a_waiting_job_at_once(setup: Setup) -> None:
    engine = setup.start(wait_until_stopped)
    job = submit(engine)
    wait_for(job.folder.exists)
    started = time.monotonic()
    assert engine.cancel(job.id)
    ended = finish(engine, job.id)
    assert (ended.state, ended.error) == (CANCELLED, "Cancelled.")
    assert time.monotonic() - started < 5
    assert engine.cancel(job.id), "a finished job is deleted"
    assert engine.get(job.id) is None
    assert not engine.cancel(job.id)


def test_a_job_that_takes_too_long_is_stopped(setup: Setup) -> None:
    engine = setup.start(wait_until_stopped, timeout=0.1)
    job = finish(engine, submit(engine).id)
    assert job.state == FAILED
    assert "too long" in job.error


def test_a_full_disk_is_noticed_before_and_during_a_job(setup: Setup) -> None:
    def fill(job: Job, params: dict[str, Any]) -> dict[str, Any]:
        setup.free = 0
        while True:
            job.check(SPACE_CHECK_INTERVAL)

    engine = setup.start(fill, needs_space=1000)
    setup.free = DISK_RESERVE + 999
    with pytest.raises(Problem, match="disk space"):
        submit(engine)
    setup.free = DISK_RESERVE + 1000
    assert "disk space" in finish(engine, submit(engine).id).error


def test_a_result_has_a_maximum_size(setup: Setup) -> None:
    def endless(job: Job, params: dict[str, Any]) -> dict[str, Any]:
        while True:
            job.check(400)

    engine = setup.start(endless, max_bytes=1000)
    assert "larger than" in finish(engine, submit(engine).id).error


def test_after_a_crash_jobs_start_again_or_are_explained(setup: Setup) -> None:
    for resume, state in ((True, SUCCEEDED), (False, FAILED)):
        engine = setup.start(wait_until_stopped)
        job = submit(engine, text="again")
        wait_for(job.folder.exists)
        (job.folder / "half").write_text("x")
        setup.crash()
        engine = setup.start(write_file, resume=resume)
        ended = finish(engine, job.id)
        assert ended.state == state
        assert not (ended.folder / "half").exists()
        if not resume:
            assert "start it again" in ended.error
        setup.close()
        setup.engines.clear()


@pytest.mark.parametrize("crash", [True, False], ids=["crash", "closed"])
def test_a_job_can_go_on_with_what_it_has_made(setup: Setup, crash: bool) -> None:
    def go_on(job: Job, params: dict[str, Any]) -> dict[str, Any]:
        return {"found": (job.folder / "half").read_text()}

    job = submit(setup.start(wait_until_stopped, resume=True, keeps=True))
    wait_for(job.folder.exists)
    (job.folder / "half").write_text("made before")
    if crash:
        setup.crash()
    else:
        setup.close()
        setup.engines.clear()
    ended = finish(setup.start(go_on, resume=True, keeps=True), job.id)
    assert ended.state == SUCCEEDED and ended.result == {"found": "made before"}


def test_a_job_that_crashes_veil_is_not_tried_forever(setup: Setup) -> None:
    engine = setup.start(wait_until_stopped, resume=True)
    job = submit(engine)
    for _ in range(jobs.MAX_ATTEMPTS):
        wait_for(lambda: setup.engines[-1][0]._running)
        setup.crash()
        engine = setup.start(wait_until_stopped, resume=True)
    assert finish(engine, job.id).state == FAILED


def test_work_that_ends_after_closing_changes_nothing(setup: Setup, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(jobs, "STOP_TIMEOUT", 0.05)
    began, stay = threading.Event(), threading.Event()

    def stubborn(job: Job, params: dict[str, Any]) -> dict[str, Any]:
        began.set()
        stay.wait(10)  # A program that needs a long time to end.
        return {}

    engine = setup.start(stubborn)
    job = engine.submit("test", "work", {}, title="Work")
    assert began.wait(5)
    threads = list(engine._threads)
    engine.close()
    setup.engines.pop()[1].close()
    stay.set()
    for thread in threads:  # An error in it would fail this test.
        thread.join(5)
    again = setup.start(lambda job, params: {}, wait=True).get(job.id)
    assert again is not None and again.state == FAILED and "closed" in again.error


def test_closing_veil_is_quick_and_continues_later(setup: Setup) -> None:
    engine = setup.start(wait_until_stopped, resume=True)
    job = submit(engine, text="later")
    for _ in range(jobs.MAX_ATTEMPTS + 2):
        wait_for(lambda: setup.engines[-1][0]._running)
        started = time.monotonic()
        setup.close()
        assert time.monotonic() - started < 5
        setup.engines.clear()
        engine = setup.start(wait_until_stopped, resume=True)
    setup.close()
    setup.engines.clear()
    assert finish(setup.start(write_file), job.id).state == SUCCEEDED


def test_files_of_unknown_jobs_are_deleted_at_start(setup: Setup) -> None:
    (setup.folder / "jobs" / "unknown").mkdir(parents=True)
    setup.start(write_file)
    assert list((setup.folder / "jobs").iterdir()) == []


def test_progress_is_published_but_not_too_often(setup: Setup) -> None:
    def work(job: Job, params: dict[str, Any]) -> dict[str, Any]:
        for number in range(1000):
            job.progress(done=number, total=1000)
        return {}

    engine = setup.start(work)
    job = finish(engine, submit(engine).id)
    events = [event.data for event in engine._events._recent if event.data["id"] == job.id]
    assert events[0]["state"] == QUEUED and events[-1]["state"] == SUCCEEDED
    assert len(events) < 20


def test_idle_engines_have_no_threads(setup: Setup) -> None:
    engine = setup.start(write_file)
    assert engine._timer is None
    finish(engine, submit(engine, text="x").id)
    wait_for(lambda: not engine._threads)


def test_in_safe_mode_only_new_tasks_run(setup: Setup) -> None:
    """What is left from before may be what broke Veil. It is not lost, and goes on with the next normal start."""
    engine = setup.start(wait_until_stopped, resume=True)
    old = submit(engine, text="old")
    wait_for(lambda: engine._running)
    setup.close()
    setup.engines.clear()
    setup.clock.now += 60
    engine = setup.start(write_file, resume=True, wait=True)
    assert finish(engine, submit(engine, text="new").id).state == SUCCEEDED
    left = engine.get(old.id)
    assert left is not None and left.state == QUEUED
    setup.close()
    setup.engines.clear()
    assert finish(setup.start(write_file, resume=True), old.id).state == SUCCEEDED
