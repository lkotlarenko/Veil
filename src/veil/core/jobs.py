# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Runs long work in the background: one durable queue for all addons."""

from __future__ import annotations

import errno
import json
import logging
import secrets
import shutil
import sqlite3
import threading
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from veil.core.database import Database, Migration
from veil.core.errors import Problem
from veil.core.events import EventBus
from veil.core.governor import Governor
from veil.core.i18n import ENGLISH, N, speaking, t
from veil.core.job import (
    CANCELLED,
    CANCELLED_BY_HAND,
    DISK_RESERVE,
    FAILED,
    QUEUED,
    RUNNING,
    SUCCEEDED,
    UNFINISHED,
    Job,
    JobHandler,
    Stopped,
)
from veil.security.files import private_folder

log = logging.getLogger("veil")

MIGRATIONS: tuple[Migration, ...] = (
    ("CREATE TABLE jobs (id TEXT PRIMARY KEY, tool TEXT NOT NULL, kind TEXT NOT NULL, title TEXT NOT NULL,"
     " state TEXT NOT NULL, params TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,"
     " done INTEGER NOT NULL DEFAULT 0, total INTEGER NOT NULL DEFAULT 0, result TEXT NOT NULL DEFAULT '{}',"
     " file TEXT NOT NULL DEFAULT '', size INTEGER NOT NULL DEFAULT 0, error TEXT NOT NULL DEFAULT '',"
     " created REAL NOT NULL, finished REAL, expires REAL)",
     "CREATE INDEX jobs_by_state ON jobs (state, created)"),
    ("ALTER TABLE jobs RENAME COLUMN tool TO addon",),
    ("ALTER TABLE jobs ADD COLUMN background INTEGER NOT NULL DEFAULT 0",),
)  # fmt: skip

MAX_WAITING_JOBS = 32
MAX_RUNNING_JOBS = 6
MAX_FINISHED_JOBS = 64
MAX_PARAMS = 4 * 1024 * 1024
MAX_ATTEMPTS = 2  # A job that crashes Veil must not do so again on every start.
MAX_STORED_BYTES = 16 * 1024**3
STOP_TIMEOUT = 8.0
PATIENCE = 12 * 3600.0  # For so long, work in the background waits for a computer with time.
_TIMEOUT = N("This took too long and was stopped.")
_CLOSING = N("Veil was closed before this was finished. Please start it again.")


class Lanes:
    """How many jobs this computer runs at once, for all people together. Nobody can take all lanes from the others.

    While somebody needs the whole computer, there is only one.
    """

    def __init__(self, most: int = MAX_RUNNING_JOBS, left_over: int = 2, governor: Governor | None = None) -> None:  # fmt: skip
        self._most, self._left_over = most, left_over
        self.governor = governor or Governor(lambda: 0)
        self.governor.working = lambda: sum(self._used.values())
        self._lock = threading.Lock()
        self._used: dict[JobEngine, int] = {}

    def join(self, engine: JobEngine) -> None:
        with self._lock:
            self._used[engine] = 0

    def leave(self, engine: JobEngine) -> None:
        with self._lock:
            self._used.pop(engine, None)

    def take(self, engine: JobEngine) -> bool:
        with self._lock:
            most = 1 if self.governor.busy else self._most
            each = most if len(self._used) == 1 else max(1, most - self._left_over)
            if sum(self._used.values()) >= most or self._used.get(engine, each) >= each:
                return False
            self._used[engine] += 1
            return True

    def give(self, engine: JobEngine) -> None:
        """A job has ended, so somebody else may be waiting for this lane."""
        with self._lock:
            if engine in self._used:
                self._used[engine] -= 1
            others = [other for other in self._used if other is not engine]
        for other in others:
            other.start_waiting()


class JobEngine:
    """Starts jobs in order. Uses one thread per running job and none while idle. Each person has an own one."""

    def __init__(
        self,
        database: Database,
        events: EventBus,
        folder: Path,
        *,
        free_space: Callable[[Path], int] = lambda folder: shutil.disk_usage(folder).free,
        clock: Callable[[], float] = time.time,
        lanes: Lanes | None = None,
    ) -> None:
        self._database = database
        self._lanes = lanes or Lanes()
        self._lanes.join(self)
        self.governor = self._lanes.governor
        self._events = events
        self.folder = private_folder(folder).resolve()
        self._free_space = free_space
        self._clock = clock
        self._handlers: dict[tuple[str, str], JobHandler] = {}
        self._lock = threading.RLock()
        self._running: dict[str, Job] = {}
        self._threads: set[threading.Thread] = set()
        self._timer: threading.Timer | None = None
        self._not_before = 0.0
        self._closed = False
        # Loads an addon that has unfinished work, so that it can register how that is done.
        self.wake: Callable[[str], None] = lambda addon: None
        # The language of the person whose jobs these are.
        self.voice: Callable[[], str] = lambda: ENGLISH
        # Whoever wants to know that a job has run to its end, and for how many seconds. Not for cancelled ones.
        self.on_end: list[Callable[[Job, float], None]] = []

    def register(self, addon: str, handlers: Mapping[str, JobHandler]) -> None:
        for kind, handler in handlers.items():
            self._handlers[addon, kind] = handler

    def unregister(self, addon: str) -> None:
        """The addon rests. Without unfinished work, nobody needs to know how it works."""
        with self._lock:
            for key in [key for key in self._handlers if key[0] == addon]:
                del self._handlers[key]

    def is_busy(self, addon: str = "") -> bool:
        """Whether something waits or runs, of one addon or of all."""
        return bool(self._database.read(
            "SELECT 1 FROM jobs WHERE state IN (?, ?) AND ? IN ('', addon) LIMIT 1", *UNFINISHED, addon
        ))  # fmt: skip

    def next_time(self) -> float | None:
        """When the first finished file expires."""
        first = self._database.read("SELECT MIN(expires) AS first FROM jobs")[0]["first"]
        return None if first is None else float(first)

    def withdraw(self, addon: str) -> None:
        """End the work of an addon that is switched off. Finished files stay until they expire."""
        with self._lock:
            for key in [key for key in self._handlers if key[0] == addon]:
                del self._handlers[key]
            for job in self._jobs("addon = ? AND state = ?", addon, QUEUED):
                self._finish(job, CANCELLED, CANCELLED_BY_HAND)
            running = [job for job in self._running.values() if job.addon == addon]
            threads = [thread for thread in self._threads if thread.name in {job.id for job in running}]
        for job in running:
            job.stop(CANCELLED_BY_HAND)
        deadline = time.monotonic() + STOP_TIMEOUT
        for thread in threads:
            thread.join(max(0.0, deadline - time.monotonic()))

    def forget(self, addon: str) -> None:
        """Delete all finished jobs of an addon with their files."""
        with self._lock:
            for job in self._jobs("addon = ?", addon):
                if job.id not in self._running:
                    self._remove(job)

    # --- Requests ---

    def submit(self, addon: str, kind: str, params: dict[str, Any], *, title: str, total: int = 0,
               background: bool = False) -> Job:  # fmt: skip
        """Add work to the queue. With ``background``, nobody waits for it: it only starts while the computer has time."""
        handler = self._handlers.get((addon, kind))
        if handler is None:
            raise Problem("This addon is switched off.", status=409)
        text = json.dumps(params, separators=(",", ":"))
        if len(text) > MAX_PARAMS:
            raise Problem("This is too much for one job. Choose fewer items.")
        with self._lock:
            if self._closed:
                raise Problem("Veil is closing.", status=503)
            self._remove_expired()
            waiting = self._database.read("SELECT COUNT(*) AS n FROM jobs WHERE state = ?", QUEUED)[0]["n"]
            if waiting >= MAX_WAITING_JOBS:
                raise Problem("Too many jobs are waiting. Wait for one to finish or cancel it.", status=429)
            self._check_space(handler)
            job = Job(
                id=secrets.token_hex(16), addon=addon, kind=kind, title=title[:200], folder=self.folder,
                handler=handler, engine=self, total=total, created=self._clock(),
                background=background,
            )  # fmt: skip
            job.folder = self.folder / job.id
            self._database.write(
                "INSERT INTO jobs (id, addon, kind, title, state, params, total, created, background)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                job.id, addon, kind, job.title, QUEUED, text, total, job.created, background,
            )  # fmt: skip
        self.announce(job)
        self.start_waiting()
        return self.get(job.id) or job

    def get(self, job_id: str) -> Job | None:
        with self._lock:
            if job := self._running.get(job_id):
                return job
            self._remove_expired()
            jobs = self._jobs("id = ?", job_id)
            return jobs[0] if jobs else None

    def active(self) -> int:
        """How many jobs wait or run."""
        return sum(job.state in {QUEUED, RUNNING} for job in self.all())

    def all(self) -> list[Job]:
        """Return all jobs, newest first."""
        with self._lock:
            self._remove_expired()
            return [self._running.get(job.id, job) for job in self._jobs("1 ORDER BY created DESC")]

    def cancel(self, job_id: str) -> bool:
        """Stop an unfinished job, or delete a finished one with its file."""
        with self._lock:
            running = self._running.get(job_id)
            if running is None:
                found = self._jobs("id = ?", job_id)
                if not found:
                    return False
                if found[0].state == QUEUED:
                    self._finish(found[0], CANCELLED, CANCELLED_BY_HAND)
                else:
                    self._remove(found[0])
                return True
        running.stop(CANCELLED_BY_HAND)
        return True

    def hurry(self, job_id: str) -> bool:
        """Somebody does not want to wait until the computer has time."""
        with self._lock:
            job = next(iter(self._jobs("id = ? AND state = ? AND background", job_id, QUEUED)), None)
            if job is None:
                return False
            self._database.write("UPDATE jobs SET background = 0 WHERE id = ?", job_id)
            job.background = False
        self.announce(job)
        self.start_waiting()
        return True

    def is_patient(self, job: Job) -> bool:
        """Whether a job that could start waits until the computer has time."""
        return job.background and self._clock() - job.created < PATIENCE and self.governor.holds

    def _tell_patient(self) -> None:
        for job in self._jobs("state = ? AND background", QUEUED):
            self.announce(job)

    def announce(self, job: Job) -> None:
        self._events.publish("job", job.snapshot())

    # --- Start and end of Veil ---

    def start(self, *, wait: bool = False) -> None:
        """Continue after a restart or a crash. With ``wait``, what is left from before waits for the next normal start."""
        if wait:
            self._not_before = self._clock()
        for row in self._database.read("SELECT DISTINCT addon FROM jobs WHERE state IN (?, ?)", *UNFINISHED):
            self.wake(row["addon"])
        with self._lock:
            for job in self._jobs("state = ?", RUNNING):
                row = self._database.read("SELECT attempts FROM jobs WHERE id = ?", job.id)[0]
                goes_on = job.handler.resume and row["attempts"] < MAX_ATTEMPTS
                if not (goes_on and job.handler.keeps):
                    shutil.rmtree(job.folder, ignore_errors=True)
                if goes_on:
                    self._database.write("UPDATE jobs SET state = ?, size = 0 WHERE id = ?", QUEUED, job.id)
                else:
                    self._finish(job, FAILED, _CLOSING)
            known = {
                row["id"] for row in self._database.read("SELECT id FROM jobs WHERE state = ?", SUCCEEDED)
            } | {job.id for job in self._jobs("state = ?", QUEUED) if job.handler.keeps}
            for folder in self.folder.iterdir():
                if folder.name not in known and folder.is_dir() and not folder.is_symlink():
                    shutil.rmtree(folder, ignore_errors=True)
            self._remove_expired()
            self._schedule_clean_up()
        self.start_waiting()

    def close(self) -> None:
        with self._lock:
            self._closed = True
            if self._timer is not None:
                self._timer.cancel()
            jobs, threads = list(self._running.values()), list(self._threads)
        for job in jobs:
            job.stop(_CLOSING)
        deadline = time.monotonic() + STOP_TIMEOUT
        for thread in threads:
            thread.join(max(0.0, deadline - time.monotonic()))
        self.governor.forget_waiting(self)
        self._lanes.leave(self)

    # --- Work. Methods below that change jobs need the lock. ---

    def _jobs(self, where: str, *values: Any) -> list[Job]:
        rows = self._database.read(f"SELECT * FROM jobs WHERE {where}", *values)  # noqa: S608 - fixed texts
        # A job of an addon that no longer exists can only be deleted.
        unknown = JobHandler(run=lambda job, params: {})
        return [
            Job.from_row(row, self, self._handlers.get((row["addon"], row["kind"]), unknown)) for row in rows
        ]

    def has_space(self, needed: int) -> bool:
        return self._free_space(self.folder) >= DISK_RESERVE + needed

    def _check_space(self, handler: JobHandler) -> None:
        stored = self._database.read(
            "SELECT COALESCE(SUM(size), 0) AS n FROM jobs WHERE state = ?", SUCCEEDED
        )
        if stored[0]["n"] + sum(job.size for job in self._running.values()) > MAX_STORED_BYTES:
            raise Problem("Finished downloads use too much space. Delete some of them first.")
        if not self.has_space(handler.needs_space):
            raise Problem("There is not enough free disk space.")

    def start_waiting(self) -> None:
        """Start whatever may run now."""
        with self._lock:
            if self._closed:
                return
            full = False
            for job in self._jobs("state = ? AND created >= ? ORDER BY created", QUEUED, self._not_before):
                if (job.addon, job.kind) not in self._handlers:
                    self._finish(job, FAILED, t("This feature is no longer part of Veil."))
                    continue
                if job.background and not self.governor.is_calm() and self._clock() - job.created < PATIENCE:
                    self.governor.when_calm(self, self.start_waiting, self._tell_patient)
                    continue
                same = sum(
                    (other.addon, other.kind) == (job.addon, job.kind) for other in self._running.values()
                )
                if same >= job.handler.parallel or (full and not job.handler.aside):
                    continue
                if not job.handler.aside and not self._lanes.take(self):
                    full = True
                    continue
                job.state = RUNNING
                self._running[job.id] = job
                self._database.write(
                    "UPDATE jobs SET state = ?, attempts = attempts + 1 WHERE id = ?", RUNNING, job.id
                )
                thread = threading.Thread(target=self._run, args=(job,), daemon=True, name=job.id)
                self._threads.add(thread)
                thread.start()

    def _look(self, job: Job) -> None:
        """Let the page say why a task takes longer than usual."""
        if self.governor.look().busy and job.state == RUNNING:
            self.announce(job)

    def _run(self, job: Job) -> None:
        with speaking(self.voice()):
            self._run_in_language(job)

    def _run_in_language(self, job: Job) -> None:
        state, error = SUCCEEDED, ""
        began = time.monotonic()
        timer = threading.Timer(job.handler.timeout, job.stop, (_TIMEOUT,))
        timer.daemon = True
        timer.start()
        self.announce(job)
        threading.Thread(target=self._look, args=(job,), daemon=True, name="look").start()
        try:
            params = json.loads(
                self._database.read("SELECT params FROM jobs WHERE id = ?", job.id)[0]["params"]
            )
            private_folder(job.folder)
            result = job.handler.run(job, params)
            job.check()
            with job._lock:
                job.result = result
            if job.file and not (job.folder / job.file).is_file():
                raise FileNotFoundError("The job announced a file that does not exist.")
        except Stopped as exc:
            state, error = CANCELLED if str(exc) == CANCELLED_BY_HAND else FAILED, str(exc)
        except Problem as exc:
            state, error = FAILED, str(exc)
        except Exception as exc:
            if job.stopping:  # Stopping often causes other errors, such as a closed connection.
                state, error = CANCELLED if job._stop == CANCELLED_BY_HAND else FAILED, job._stop
            elif isinstance(exc, OSError) and exc.errno == errno.ENOSPC:
                state, error = FAILED, t("There is not enough free disk space.")
            else:
                log.exception("A job failed")
                state, error = FAILED, t("Something went wrong. Please try again.")
        finally:
            timer.cancel()
        if state == FAILED and job._stop == _TIMEOUT:
            log.warning(
                "A task took too long and was stopped", extra={"fault": "timeout", "about": job.addon}
            )
        try:
            with self._lock:
                if state == FAILED and error == _CLOSING and job.handler.resume:
                    # Closing Veil is no failure: the next start continues, without counting this attempt.
                    if not job.handler.keeps:
                        shutil.rmtree(job.folder, ignore_errors=True)
                    self._database.write(
                        "UPDATE jobs SET state = ?, attempts = attempts - 1 WHERE id = ?", QUEUED, job.id
                    )
                else:
                    self._finish(job, state, error)
                self._running.pop(job.id, None)
        except sqlite3.ProgrammingError:
            if not self._closed:
                raise
            return  # Veil did not wait any longer. The next start finds a job that was interrupted.
        finally:
            with self._lock:
                self._threads.discard(threading.current_thread())
        if not job.handler.aside:
            self._lanes.give(self)
        self.start_waiting()
        if job.state in {SUCCEEDED, FAILED} and error != _CLOSING:
            for tell in self.on_end:
                try:
                    tell(job, time.monotonic() - began)
                except Exception:
                    log.exception("The end of a job could not be told")

    def _finish(self, job: Job, state: str, error: str) -> None:
        if state != SUCCEEDED:
            shutil.rmtree(job.folder, ignore_errors=True)
        with job._lock:
            job.state, job.error, job.current, job.part = state, error, "", 0.0
            if state != SUCCEEDED:
                job.file = ""
            if not job.file:
                job.size = 0  # What the job wrote elsewhere does not fill the job folder.
            job.finished = self._clock()
            job.expires = job.finished + job.handler.keep
        # The parameters may contain private details and are no longer needed.
        self._database.write(
            "UPDATE jobs SET state = ?, params = '{}', done = ?, total = ?, result = ?, file = ?, size = ?,"
            " error = ?, finished = ?, expires = ? WHERE id = ?",
            state, job.done, job.total, json.dumps(job.result), job.file, job.size, error, job.finished,
            job.expires, job.id,
        )  # fmt: skip
        self._remove_expired()
        self._schedule_clean_up()
        self.announce(job)

    def _remove(self, job: Job) -> None:
        shutil.rmtree(job.folder, ignore_errors=True)
        # Windows cannot delete a file that is being sent. Then try again later.
        if not job.folder.exists():
            self._database.write("DELETE FROM jobs WHERE id = ?", job.id)
            self._events.publish("job-removed", {"id": job.id})

    def _remove_expired(self) -> None:
        for job in self._jobs("expires IS NOT NULL AND expires <= ?", self._clock()):
            self._remove(job)
        # Failed jobs have no file, so they are the first to go.
        for job in self._jobs(
            "finished IS NOT NULL ORDER BY state = ? DESC, finished DESC LIMIT -1 OFFSET ?",
            SUCCEEDED, MAX_FINISHED_JOBS,
        ):  # fmt: skip
            self._remove(job)

    def _schedule_clean_up(self) -> None:
        """Set one timer while there are finished jobs. Without jobs nothing runs."""
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None
        first = self.next_time()
        if first is not None and not self._closed:
            # Look at least once a day: a computer may sleep in between.
            wait = min(86400.0, max(60.0, first - self._clock() + 1))
            self._timer = threading.Timer(wait, self._clean_up)
            self._timer.daemon = True
            self._timer.start()

    def _clean_up(self) -> None:
        with self._lock:
            if not self._closed:
                self._remove_expired()
                self._schedule_clean_up()
