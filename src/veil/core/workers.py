# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Python helpers in their own processes, for work that a broken file could crash.

A helper reads one line of JSON for each task and answers with four bytes for
the length and then the result. An empty result means that the task is impossible.
Long work may say in between how far it is, see ``RunningProcess.ask``.
"""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from veil.core.errors import Problem
from veil.core.packaged import part_command, part_folder
from veil.core.process import ProcessError, RunningProcess, passed_environment

log = logging.getLogger("veil")

IDLE_SECONDS = 20.0
MAX_TASKS = 500  # Then a new process starts, so that memory cannot grow forever.
MAX_WAIT = 30.0
OnStop = Callable[[Callable[[], None]], Callable[[], None]]
Hear = Callable[[float], None]


def _nothing() -> None:
    pass


class WorkerCrash(RuntimeError):
    """The helper ended, took too long or sent nonsense."""


class _Worker:
    def __init__(self, script: Path, memory: int) -> None:
        # -I: no user packages, no variables, and nothing from the current folder.
        command = [*part_command(script, ["-I"]), str(memory)]
        self._process = RunningProcess(
            command, part_folder(script), passed_environment(), talk=True, memory=memory, polite=True
        )
        self.tasks = 0

    def ask(self, task: dict[str, Any], timeout: float, limit: int, hear: Hear | None) -> bytes:
        self.tasks += 1
        try:
            return self._process.ask(json.dumps(task).encode() + b"\n", limit, timeout, hear)
        except (OSError, ValueError) as exc:
            raise WorkerCrash from exc

    def stop(self) -> None:
        self._process.stop()

    def close(self) -> None:
        self._process.close()


class WorkerPool:
    """Starts helpers when there is work and ends them when there is none."""

    def __init__(self, script: Path, *, parallel: int, memory: int) -> None:
        self._script = script
        self._memory = memory
        self._places = threading.BoundedSemaphore(parallel)
        self._lock = threading.Lock()
        self._free: list[_Worker] = []
        self._timer: threading.Timer | None = None
        self._closed = False

    def ask(self, task: dict[str, Any], *, timeout: float, limit: int, on_stop: OnStop = lambda stop: _nothing,
            hear: Hear | None = None) -> bytes:  # fmt: skip
        """Return the answer of a helper. Raises WorkerCrash if this task broke it.

        ``on_stop`` is ``Job.on_stop``. It lets a job end the helper in the middle of its work. ``hear`` learns how
        much of the work is done, from 0 to 1.
        """
        if not self._places.acquire(timeout=MAX_WAIT):
            raise Problem("Veil is busy. Please try again.", status=503)
        try:
            with self._lock:
                if self._closed:
                    raise Problem("Veil is closing.", status=503)
                worker = self._free.pop() if self._free else None
            if worker is None:
                try:
                    worker = _Worker(self._script, self._memory)
                except ProcessError as exc:
                    raise Problem(str(exc), status=503) from exc
            good, wanted = False, threading.Event()

            def stop() -> None:
                wanted.set()
                worker.stop()

            withdraw = on_stop(stop)
            try:
                answer = worker.ask(task, timeout, limit, hear)
                good = True
                return answer
            except WorkerCrash:
                if not wanted.is_set():
                    log.warning("A helper process ended unexpectedly", extra={"fault": "helper"})
                raise
            finally:
                withdraw()
                self._put_back(worker, good)
        finally:
            self._places.release()

    def _put_back(self, worker: _Worker, good: bool) -> None:
        with self._lock:
            keep = good and not self._closed and worker.tasks < MAX_TASKS
            if keep:
                self._free.append(worker)
                if self._timer is not None:
                    self._timer.cancel()
                self._timer = threading.Timer(IDLE_SECONDS, self._end_free)
                self._timer.daemon = True
                self._timer.start()
        if not keep:
            worker.close()

    def _end_free(self) -> None:
        with self._lock:
            workers, self._free, self._timer = self._free, [], None
        for worker in workers:
            worker.close()

    def close(self) -> None:
        with self._lock:
            self._closed = True
            if self._timer is not None:
                self._timer.cancel()
        self._end_free()
