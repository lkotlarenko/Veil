# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The history of what went wrong: what gets into it, what never does, and that it stays small."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from tests.helpers import Browser, finish, wait_for
from veil.app import Application
from veil.core.database import Database
from veil.core.diagnostics import faults
from veil.core.diagnostics.crash import KILLED, Crash
from veil.core.diagnostics.faults import Fault, FaultBook, Listener
from veil.core.governor import Governor, Load
from veil.core.job import Job, JobHandler
from veil.core.workers import WorkerCrash, WorkerPool

log = logging.getLogger("veil")


class Clock:
    now = 1_800_000_000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def book(tmp_path: Path, clock: Clock) -> Iterator[FaultBook]:
    database = Database(tmp_path / "faults.db")
    database.migrate({"faults": faults.MIGRATIONS})
    yield FaultBook(database, "9.9.9", clock)
    database.close()


def test_the_same_fault_again_is_one_line(book: FaultBook, clock: Clock) -> None:
    for _ in range(5):
        book.soon("helper")
        book.settle()
        clock.now += 60
    (one,) = book.all()
    assert (one["code"], one["times"], one["severity"]) == ("helper", 5, "warning")
    clock.now += faults.TOGETHER
    book.soon("helper")
    book.soon("timeout", about="cards")
    assert [fault["code"] for fault in book.all()] == ["timeout", "helper", "helper"]


def test_the_history_stays_small_and_keeps_what_matters(book: FaultBook, clock: Clock) -> None:
    book.keep(Fault("stopped", clock.now))
    for number in range(faults.MOST):
        clock.now += faults.TOGETHER + 1
        book.keep(Fault("waiting", clock.now, detail=f"{number}"))
    found = book.all()
    assert len(found) == faults.MOST // 4 + 1 and found[-1]["code"] == "stopped"
    clock.now += faults.KEPT + 1
    book.keep(Fault("helper", clock.now))
    assert [fault["code"] for fault in book.all()] == ["helper"]


def test_a_crash_comes_into_it_once(book: FaultBook) -> None:
    crash = Crash("abc", Clock.now - 50, KILLED, "1.0.0", 5.0, -9, True, "gallery", ["veil.app:1 in run"])
    book.take_crashes([crash])
    book.take_crashes([crash])
    (one,) = book.all()
    assert (one["code"], one["about"], one["version"], one["first"], one["detail"]) == ("killed", "gallery", "1.0.0", crash.at, "safe")  # fmt: skip
    assert "veil.app:1 in run" in book.lines(one["id"])


def test_errors_in_the_log_are_faults_without_their_words(book: FaultBook) -> None:
    listener = Listener(book)
    log.addHandler(listener)
    try:
        log.warning("Only a warning")
        try:
            raise ValueError("/srv/somebody/secret.txt")
        except ValueError:
            log.exception("Could not read %s", "/srv/somebody/secret.txt")
    finally:
        log.removeHandler(listener)
    (one,) = book.all()
    assert one["code"] == "error"
    written = "\n".join(book.lines(one["id"]))
    assert "ValueError" in written and "secret" not in written and "somebody" not in written


def test_whoever_holds_a_lock_can_report_a_fault(book: FaultBook) -> None:
    """Writing happens in another thread. Otherwise, two threads that report something could wait for each other forever."""
    done = threading.Event()

    def report() -> None:
        book.soon("error")
        done.set()

    with book._database.lock:
        thread = threading.Thread(target=report)
        thread.start()
        assert done.wait(5)
    thread.join()
    assert len(book.all()) == 1
    assert book._writer is None, "no thread stays behind"


def test_background_work_that_waits_says_why(monkeypatch: pytest.MonkeyPatch) -> None:
    governor = Governor()
    told: list[str] = []
    governor.on_hold = told.append
    busy = [True]
    monkeypatch.setattr(governor, "look", lambda: Load("graphics" if busy[0] else ""))
    calm = threading.Event()
    governor.when_calm("one", calm.set, lambda: None)
    wait_for(lambda: told)
    governor.forget()
    busy[0] = False
    governor.forget()
    assert calm.wait(5) and told == ["graphics"], "once for each time of waiting"
    governor.close()


def test_a_helper_that_was_stopped_on_purpose_is_no_fault(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    class Broken:
        tasks = 0

        def __init__(self, *about: Any) -> None:
            pass

        def ask(self, *about: Any) -> bytes:
            stops and stops[0]()
            raise WorkerCrash

        def stop(self) -> None:
            pass

        close = stop

    monkeypatch.setattr("veil.core.workers._Worker", Broken)
    pool = WorkerPool(Path("none"), parallel=1, memory=1)
    stops: list[Any] = []

    def on_stop(stop: Any) -> Any:
        stops.append(stop)
        return lambda: None

    with pytest.raises(WorkerCrash):
        pool.ask({}, timeout=1, limit=1, on_stop=on_stop)
    assert not caplog.records
    stops.clear()
    with pytest.raises(WorkerCrash):
        pool.ask({}, timeout=1, limit=1)
    assert [record.fault for record in caplog.records] == ["helper"]  # type: ignore[attr-defined]


# --- In the whole of Veil ---


def test_the_owner_sees_tasks_that_hang_and_errors(browser: Browser, veil: Application) -> None:
    def hang(job: Job, params: dict[str, Any]) -> dict[str, Any]:
        while True:
            job.pause(0.01)

    def fail(job: Job, params: dict[str, Any]) -> dict[str, Any]:
        raise RuntimeError("private words")

    veil.jobs.register("compressor", {"hang": JobHandler(run=hang, timeout=0.1), "fail": JobHandler(run=fail)})  # fmt: skip
    for kind in ("hang", "fail"):
        assert finish(veil.jobs, veil.jobs.submit("compressor", kind, {}, title="My diary").id).state == "failed"  # fmt: skip
    wait_for(lambda: len(veil.faults.all()) >= 2)
    found = browser.get("/api/diagnostics/faults").json["faults"]
    assert {(fault["code"], fault["about"]) for fault in found} >= {("timeout", "Compressor"), ("error", "")}
    assert "diary" not in str(found) and "private" not in str(found)
    number = next(fault["id"] for fault in found if fault["code"] == "timeout")
    report = browser.post("/api/diagnostics/report", {"note": "", "fault": number}).json["report"]
    assert "## This fault" in report and "timeout, in compressor" in report
    assert browser.post("/api/diagnostics/report", {"note": "", "fault": 10**6}).status == 404
    assert browser.post("/api/diagnostics/faults/clear", {}).json["faults"] == []


def test_a_crash_of_the_last_run_is_there_and_stays_away_when_cleared(veil: Application) -> None:
    veil.crashes._add(Crash("one", time.time() - 9, "error", "1.0.0", trace=["veil.app:1 in run"]))
    veil.faults.take_crashes(veil.crashes.all())
    assert [fault["code"] for fault in veil.faults.all()] == ["stopped"]


def test_waiting_for_the_book_while_its_writer_only_starts(
    book: FaultBook, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Veil was closed in the very moment in which a fault was reported, and waited for a thread that did not run yet."""
    reached = threading.Event()

    class Slow(threading.Thread):
        def start(self) -> None:
            reached.set()
            time.sleep(0.2)
            super().start()

    reporter = threading.Thread(target=lambda: book.soon("update"))
    monkeypatch.setattr(threading, "Thread", Slow)
    reporter.start()
    assert reached.wait(5)
    book.settle()
    reporter.join()
    assert [one["code"] for one in book.all()] == ["update"]
