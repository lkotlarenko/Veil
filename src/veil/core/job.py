# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""One piece of work: what its handler is told, and what it can say about how far it is."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from veil.core.i18n import N

if TYPE_CHECKING:
    from veil.core.jobs import JobEngine


import json
import sqlite3
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from veil.core.i18n import t

log = logging.getLogger("veil")

CANCELLED_BY_HAND = N("Cancelled.")
QUEUED, RUNNING, SUCCEEDED, FAILED, CANCELLED = "queued", "running", "succeeded", "failed", "cancelled"
UNFINISHED = (QUEUED, RUNNING)
DISK_RESERVE = 1024**3
SPACE_CHECK_INTERVAL = 32 * 1024**2
EVENT_INTERVAL = 0.25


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
    keeps: bool = (
        False  # With ``resume``: the folder of the job stays, and the handler goes on with what is in it.
    )
    aside: bool = False  # Somebody looks at the answer as it comes. It takes no lane from others, and is not in the list of tasks.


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
                "aside": self.handler.aside, "slower": self.state == RUNNING and self.engine.governor.busy,
            }  # fmt: skip

    # --- For handlers ---

    @property
    def stopping(self) -> bool:
        return self._stopping.is_set()

    def threads(self) -> str:
        """How many threads one helper may use, as an option for programs. Fewer while somebody needs the computer."""
        return str(self.engine.governor.threads())

    def has_to_step_back(self) -> bool:
        """Whether somebody needs the computer now. Work that nobody waits for then ends, and goes on later."""
        return self.background and self.engine.governor.look().busy

    @property
    def cancelled(self) -> bool:
        """Whether somebody stopped it on purpose."""
        return self._stop == CANCELLED_BY_HAND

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
                 part: float = 0.0, step: bool = False) -> None:  # fmt: skip
        """Tell the page how far the job is. May be called very often, and then some of it is not told.

        ``step`` is for the few moments that a page must hear of at once, such as another answer to show.
        """
        with self._lock:
            self.done = self.done if done is None else done
            self.total = self.total if total is None else total
            self.current = self.current if current is None else current[:200]
            self.part = min(max(part, 0.0), 1.0)
            now = time.monotonic()
            if now < self._next_event and not step:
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
