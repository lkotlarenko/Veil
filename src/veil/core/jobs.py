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
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from veil.core.database import Database, Migration
from veil.core.errors import Problem
from veil.core.events import EventBus
from veil.core.governor import Governor
from veil.core.i18n import ENGLISH, N, speaking, t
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

QUEUED, RUNNING, SUCCEEDED, FAILED, CANCELLED = "queued", "running", "succeeded", "failed", "cancelled"
UNFINISHED = (QUEUED, RUNNING)
MAX_WAITING_JOBS = 32
MAX_RUNNING_JOBS = 6
MAX_FINISHED_JOBS = 64
MAX_PARAMS = 4 * 1024 * 1024
MAX_ATTEMPTS = 2  # A job that crashes Veil must not do so again on every start.
MAX_STORED_BYTES = 16 * 1024**3
DISK_RESERVE = 1024**3
SPACE_CHECK_INTERVAL = 32 * 1024**2
EVENT_INTERVAL = 0.25
STOP_TIMEOUT = 8.0
PATIENCE = 12 * 3600.0  # For so long, work in the background waits for a computer with time.
_CANCELLED, _TIMEOUT = N("Cancelled."), N("This took too long and was stopped.")
_CLOSING = N("Veil was closed before this was finished. Please start it again.")


class Stopped(Exception):
    """The whole job has to end now."""


@dataclass(frozen=True)
class JobHandler:
    """How an addon runs one kind of job.

    ``run`` gets the job and its parameters and returns details for the page. It
    must call ``job.check`` regularly. A job with ``resume`` starts again after
    Veil was closed. Other jobs are reported as interrupted.
    """

    run: Callable[[Job, dict[str, Any]], dict[str, Any]]
    parallel: int = 1
    timeout: float = 3600.0
    keep: float = 6 * 3600.0
    needs_space: int = 0
    max_bytes: int = 8 * 1024**3
    resume: bool = False


@dataclass
class Job:
    """One piece of work. The handler uses the methods, everyone else the snapshot."""

    id: str
    addon: str
    kind: str
    title: str
    folder: Path
    handler: JobHandler = field(repr=False)
    engine: JobEngine = field(repr=False)
    state: str = QUEUED
    done: int = 0
    total: int = 0
    part: float = 0.0  # How much of the current item is done, from 0 to 1.
    current: str = ""
    result: dict[str, Any] = field(default_factory=dict)
    file: str = ""
    size: int = 0
    error: str = ""
    background: bool = False  # Nobody waits for it, so it only starts while the computer has time.
    told: bool = False  # Whoever runs the job tells people about its end himself.
    created: float = 0.0
    finished: float | None = None
    expires: float | None = None
    _stop: str = ""
    _stopping: threading.Event = field(default_factory=threading.Event, repr=False)
    _stoppers: dict[int, Callable[[], None]] = field(default_factory=dict, repr=False)
    _lock: threading.RLock = field(default_factory=threading.RLock, repr=False)
    _next_event: float = 0.0

    @classmethod
    def from_row(cls, row: sqlite3.Row, engine: JobEngine, handler: JobHandler) -> Job:
        return cls(
            id=row["id"], addon=row["addon"], kind=row["kind"], title=row["title"], state=row["state"],
            folder=engine.folder / row["id"], handler=handler, engine=engine, done=row["done"],
            total=row["total"], result=json.loads(row["result"]), file=row["file"], size=row["size"],
            error=row["error"], created=row["created"], finished=row["finished"], expires=row["expires"],
            background=bool(row["background"]),
        )  # fmt: skip

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "id": self.id, "addon": self.addon, "kind": self.kind, "title": t(self.title),
                "state": self.state, "done": self.done, "total": self.total, "part": round(self.part, 3), "current": t(self.current),
                "result": self.result, "file": self.file, "size": self.size, "error": t(self.error),
                "created": int(self.created), "expires": int(self.expires) if self.expires else None,
                "patient": self.state == QUEUED and self.engine.is_patient(self),
                "slower": self.state == RUNNING and self.engine.governor.busy,
            }  # fmt: skip

    # --- For handlers ---

    @property
    def stopping(self) -> bool:
        return self._stopping.is_set()

    def threads(self) -> str:
        """How many threads one helper may use, as an option for programs. Fewer while somebody needs the computer."""
        return str(self.engine.governor.threads())

    @property
    def cancelled(self) -> bool:
        """Whether somebody stopped it on purpose."""
        return self._stop == _CANCELLED

    def pause(self, seconds: float) -> None:
        """Wait, but end at once if the job has to stop."""
        self._stopping.wait(seconds)
        self.check()

    def check(self, written: int = 0) -> None:
        """Count written bytes, and raise Stopped if the job must end."""
        if self._stopping.is_set():
            raise Stopped(self._stop)
        if not written:
            return
        with self._lock:
            before, self.size = self.size, self.size + written
            after = self.size
        if after > self.handler.max_bytes:
            raise Stopped(
                t(
                    "The result is larger than {most} GB. Choose fewer items.",
                    most=self.handler.max_bytes // 1024**3,
                )
            )
        if before // SPACE_CHECK_INTERVAL != after // SPACE_CHECK_INTERVAL and not self.engine.has_space(0):
            raise Stopped(t("There is not enough free disk space."))

    def forget_bytes(self, count: int) -> None:
        """Take back bytes of a failed attempt that were deleted."""
        with self._lock:
            self.size -= count

    def progress(self, done: int | None = None, total: int | None = None, current: str | None = None,
                 part: float = 0.0) -> None:  # fmt: skip
        """Tell the page how far the job is. May be called very often."""
        with self._lock:
            self.done = self.done if done is None else done
            self.total = self.total if total is None else total
            self.current = self.current if current is None else current[:200]
            self.part = min(max(part, 0.0), 1.0)
            now = time.monotonic()
            if now < self._next_event:
                return
            self._next_event = now + EVENT_INTERVAL
        self.engine.announce(self)

    def on_stop(self, action: Callable[[], None]) -> Callable[[], None]:
        """Run ``action`` when the job must stop, such as closing a connection.

        Return a function that withdraws it.
        """
        key = id(action)
        with self._lock:
            self._stoppers[key] = action
            stopping = self._stopping.is_set()
        if stopping:
            action()

        def withdraw() -> None:
            with self._lock:
                self._stoppers.pop(key, None)

        return withdraw

    def stop(self, reason: str) -> None:
        """Ask the handler to end and interrupt what it waits for."""
        with self._lock:
            if self._stopping.is_set():
                return
            self._stop = reason
            self._stopping.set()
            actions = list(self._stoppers.values())
        for action in actions:
            try:
                action()
            except Exception:
                log.exception("A job could not be interrupted")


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
                self._finish(job, CANCELLED, _CANCELLED)
            running = [job for job in self._running.values() if job.addon == addon]
            threads = [thread for thread in self._threads if thread.name in {job.id for job in running}]
        for job in running:
            job.stop(_CANCELLED)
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
                    self._finish(found[0], CANCELLED, _CANCELLED)
                else:
                    self._remove(found[0])
                return True
        running.stop(_CANCELLED)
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
                shutil.rmtree(job.folder, ignore_errors=True)
                row = self._database.read("SELECT attempts FROM jobs WHERE id = ?", job.id)[0]
                if job.handler.resume and row["attempts"] < MAX_ATTEMPTS:
                    self._database.write("UPDATE jobs SET state = ?, size = 0 WHERE id = ?", QUEUED, job.id)
                else:
                    self._finish(job, FAILED, _CLOSING)
            known = {
                row["id"] for row in self._database.read("SELECT id FROM jobs WHERE state = ?", SUCCEEDED)
            }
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
                if same >= job.handler.parallel:
                    continue
                if not self._lanes.take(self):
                    return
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
            state, error = CANCELLED if str(exc) == _CANCELLED else FAILED, str(exc)
        except Problem as exc:
            state, error = FAILED, str(exc)
        except Exception as exc:
            if job.stopping:  # Stopping often causes other errors, such as a closed connection.
                state, error = CANCELLED if job._stop == _CANCELLED else FAILED, job._stop
            elif isinstance(exc, OSError) and exc.errno == errno.ENOSPC:
                state, error = FAILED, t("There is not enough free disk space.")
            else:
                log.exception("A job failed")
                state, error = FAILED, t("Something went wrong. Please try again.")
        finally:
            timer.cancel()
        try:
            with self._lock:
                if state == FAILED and error == _CLOSING and job.handler.resume:
                    # Closing Veil is no failure: the next start continues, without counting this attempt.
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
