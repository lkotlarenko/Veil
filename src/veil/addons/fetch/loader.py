# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Loads one file, over several connections at the same time if its server allows that.

The file has parts. Every connection fills one of them, and helps with the largest part once its own is done. What has
arrived is remembered, so that a pause, a lost connection or a restart costs nothing. A server that sends anything but
the wanted piece of the same file ends the attempt, so that two versions are never mixed.
"""

from __future__ import annotations

import os
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import BinaryIO

from veil.addons.fetch.links import HEADERS, LOGIN, content_range, refusal, whole_size
from veil.core.errors import Problem
from veil.core.i18n import t
from veil.security.outbound import OutboundClient, OutboundError, OutboundResponse
from veil.security.paths import new_file_flags, open_for_changes

MAX_SIZE = 4 * 1024**4
PIECE = 64 * 1024
SMALLEST = 2 * 1024**2  # Smaller parts are not worth another connection.
SPACE_CHECK = 16 * 1024**2
MAX_PIECES = 32  # As many as a page shows of one file.
SAVE_EVERY = 5.0
PATIENCE = 45.0  # Seconds without any data.
AGAIN = (2.0, 5.0, 15.0, 30.0, 60.0, 120.0)  # Waiting before another attempt, if nothing arrives in between.
LONGEST_WAIT = 300.0
MAX_CHANGES = 2
LATER = {408, 425, 429, 500, 502, 503, 504}
Parts = list[list[int]]


class Limiter:
    """Shares a number of bytes per second between everything that asks it."""

    def __init__(self, rate: int = 0) -> None:
        self.rate = rate
        self._next = 0.0
        self._lock = threading.Lock()

    def take(self, count: int) -> float:
        """Return how many seconds to wait after ``count`` bytes."""
        with self._lock:
            if self.rate <= 0:
                return 0.0
            now = time.monotonic()
            self._next = max(self._next, now) + count / self.rate
            return self._next - now


class _Again(Exception):
    """The connection was lost or the server is busy. Another attempt may work."""

    def __init__(self, text: str, wait: float = 0.0) -> None:
        super().__init__(text)
        self.wait = wait


class NotGiven(Problem):
    """The server does not give out the file, or not to one more connection. ``login`` says that it wants to know who asks."""

    def __init__(self, text: str, login: bool = False) -> None:
        super().__init__(text)
        self.login = login


class _Changed(Exception):
    """The server has another file now, or cannot send pieces of it any more."""


@dataclass
class State:
    """What is known about a file, and what of it has arrived. ``parts`` are lists of start, position and end."""

    url: str
    size: int = -1
    tag: str = ""  # A sign of the version, from the server.
    parts: Parts = field(default_factory=list)

    @property
    def loaded(self) -> int:
        return sum(at - start for start, at, _end in self.parts)


class Download:
    """Runs in the thread of the caller and starts one more for each connection."""

    def __init__(self, outbound: OutboundClient, path: Path, state: State, *, connections: Callable[[], int],
                 limits: list[Limiter], save: Callable[[State], None], room: Callable[[int], bool], private: bool,
                 headers: Callable[[str], Mapping[str, str]] = lambda url: {}) -> None:  # fmt: skip
        self._outbound = outbound
        self._path = path
        self.state = state
        self._connections = connections
        self._limits = limits
        self._save = save
        self._room = room
        self._headers = headers  # What each address on the way gets in addition, such as a login.
        self._mode = 0o600 if private else 0o666
        self._lock = threading.RLock()
        self._woken = threading.Condition(self._lock)
        self._stop = threading.Event()
        self._open: set[OutboundResponse] = set()
        self._owned: list[list[int]] = []
        self._alone = False  # The server takes no more connections, or sends no pieces.
        self._single = False  # Pieces of this server did not fit together.
        self._problem: BaseException | None = None
        self._workers = 0
        self._unchecked = 0
        self._run = 0  # Threads of an earlier attempt must not write any more.

    resting = False  # The server did not answer, and there is a break before the next attempt.

    @property
    def loaded(self) -> int:
        with self._lock:
            return self.state.loaded

    def pieces(self) -> tuple[int, list[list[int]]]:
        """How many connections there are, and the pieces of the file in order: start, position and end of each."""
        with self._lock:
            found: list[list[int]] = []
            for start, at, end in sorted(self.state.parts):
                # What is complete and belongs together is one piece.
                if found and found[-1][1] == found[-1][2] == start and at == end:
                    found[-1][1:] = [at, end]
                else:
                    found.append([start, at, end])
            return self._workers, found if len(found) <= MAX_PIECES else []

    @property
    def folder(self) -> Path:
        return self._path.parent

    def stop(self) -> None:
        self._stop.set()
        with self._lock:
            answers = list(self._open)
            self._woken.notify_all()
        for answer in answers:
            answer.abort()

    # --- The whole file ---

    def run(self) -> bool:
        """Load what is missing. Return False if ``stop`` was called. An empty beginning does not stay."""
        done = False
        try:
            done = self._load()
        finally:
            if not done and not self.loaded:
                self._path.unlink(missing_ok=True)
        return done

    def _load(self) -> bool:
        failures = changes = 0
        with self._file() as file:
            while not self._stop.is_set():
                before = self.loaded
                try:
                    self._attempt(file)
                    if self._stop.is_set():
                        break
                    self._remember(file)
                    return True
                except _Changed:
                    changes += 1
                    if changes > MAX_CHANGES:
                        raise Problem(
                            "The server sends a different file every time. Try again later."
                        ) from None
                    with self._lock:
                        self._single = True
                        self.state.parts, self.state.size, self.state.tag = [], -1, ""
                        file.truncate(0)
                except _Again as exc:
                    failures = 0 if self.loaded > before else failures + 1
                    self._remember(file)
                    if failures > len(AGAIN):
                        raise Problem(str(exc)) from exc
                    self.resting = True
                    self._stop.wait(min(LONGEST_WAIT, max(exc.wait, AGAIN[max(0, failures - 1)])))
                    self.resting = False
                except BaseException:
                    self._remember(file)
                    raise
            self._remember(file)
            return False

    def _file(self) -> BinaryIO:
        """The unfinished file. Without it, everything starts again."""
        if self.state.parts:
            try:
                file: BinaryIO = open_for_changes(self._path)
                # A part of which nothing arrived yet may begin behind the end of the file.
                written = max((at for start, at, _end in self.state.parts if at > start), default=0)
                if os.fstat(file.fileno()).st_size >= written:
                    return file
                file.close()
            except OSError:
                pass
        self._path.unlink(missing_ok=True)
        self.state.parts, self.state.size, self.state.tag = [], -1, ""
        return os.fdopen(os.open(self._path, new_file_flags(), self._mode), "r+b", buffering=0)

    def _remember(self, file: BinaryIO) -> None:
        """Remember only what the disk really has."""
        with self._lock:
            known = State(
                self.state.url, self.state.size, self.state.tag, [list(part) for part in self.state.parts]
            )
        os.fsync(file.fileno())
        self._save(known)

    def _attempt(self, file: BinaryIO) -> None:
        """Start connections and watch them until the file is complete or none is left."""
        with self._lock:
            self._run += 1
            self._owned, self._problem, self._workers, self._alone = [], None, 0, self._single
            if self.state.size >= 0 and not self._room(self.state.size - self.state.loaded):
                raise Problem("There is not enough free disk space for this file.")
            run = self._run
        try:
            saved = time.monotonic()
            while not self._stop.is_set():
                with self._lock:
                    # While others go on, a lost connection is no reason to end. Without any, it is time for a break.
                    if self._problem is not None and not (
                        self._workers and isinstance(self._problem, _Again)
                    ):
                        raise self._problem
                    if self._is_complete():
                        return
                    self._start_more(file, run)
                    if not self._workers:
                        raise self._problem or _Again(t("The connection was interrupted."))
                    self._woken.wait(0.5)
                if time.monotonic() - saved > SAVE_EVERY:
                    saved = time.monotonic()
                    self._remember(file)
        finally:
            with self._lock:
                self._run += 1
                answers = list(self._open)
            for answer in answers:
                answer.abort()

    def _is_complete(self) -> bool:
        return self.state.size >= 0 and self.state.loaded >= self.state.size

    # --- Parts. These methods need the lock. ---

    def _start_more(self, file: BinaryIO, run: int) -> None:
        """The first connection learns the size. Then others join."""
        first = not self.state.parts
        wanted = 1 if first or self._alone else max(1, self._connections())
        while self._workers < wanted:
            part = [0, 0, -1] if first else self._next_part()
            if part is None:
                return
            if first:
                self.state.parts = [part]
            self._owned.append(part)
            self._workers += 1
            threading.Thread(target=self._work, args=(file, part, run), daemon=True, name="fetch").start()
            if first or self.state.size < 0:
                return

    def _next_part(self) -> list[int] | None:
        """A part that nobody fills, or the second half of the largest one."""
        for part in self.state.parts:
            if not any(part is owned for owned in self._owned) and (part[1] < part[2] or part[2] < 0):
                return part
        if self.state.size < 0 or self._alone:
            return None
        largest = max(self._owned, key=lambda part: part[2] - part[1], default=None)
        if largest is None or largest[2] - largest[1] < 2 * SMALLEST:
            return None
        middle = largest[1] + (largest[2] - largest[1]) // 2
        fresh = [middle, middle, largest[2]]
        largest[2] = middle
        self.state.parts.append(fresh)
        return fresh

    # --- One connection ---

    def _work(self, file: BinaryIO, part: list[int], run: int) -> None:
        problem: BaseException | None = None
        try:
            self._fill(file, part, run)
        except OutboundError as exc:
            problem = _Again(str(exc))
        except BaseException as exc:
            problem = exc
        with self._lock:
            if run != self._run:
                return
            self._workers -= 1
            self._owned = [owned for owned in self._owned if owned is not part]
            if problem is not None:
                # As long as others go on, this only means that the server wants fewer connections.
                if self._workers and isinstance(problem, (_Again, NotGiven)):
                    self._alone = True
                elif self._problem is None or not isinstance(problem, _Again):
                    self._problem = problem
            self._woken.notify_all()

    def _fill(self, file: BinaryIO, part: list[int], run: int) -> None:
        with self._lock:
            known, at, end = self.state.size, part[1], part[2]
            headers = {**HEADERS, "Range": f"bytes={at}-{end - 1 if end > 0 else ''}"}
            if at and self.state.tag:
                headers["If-Range"] = self.state.tag
        answer = self._outbound.open(self.state.url, headers=lambda target: {**headers, **self._headers(target)}, allow=lambda target: True, max_bytes=MAX_SIZE,
                                     idle_timeout=PATIENCE, connect_deadline=30.0, total_timeout=30 * 86400.0,
                                     plain=True)  # fmt: skip
        with answer:
            with self._lock:
                if run != self._run or self._stop.is_set():
                    return
                self._open.add(answer)
            try:
                self._begin(answer, part, at, known)
                while self._take(answer, file, part, run):
                    pass
            finally:
                with self._lock:
                    self._open.discard(answer)

    def _begin(self, answer: OutboundResponse, part: list[int], at: int, known: int) -> None:
        """Check that the server sends exactly the wanted piece of the same file."""
        if answer.status == 416 and not at and known < 0:  # An empty file has no first byte.
            size = 0
        elif answer.status not in {200, 206}:
            text = refusal(answer.status)
            if answer.status in LATER:
                wait = answer.headers.get("Retry-After") or ""
                raise _Again(text, float(wait) if wait.isdigit() and len(wait) < 6 else 0.0)
            raise _Changed if answer.status == 416 else NotGiven(text, answer.status in LOGIN)
        elif answer.status == 206:
            place = content_range(answer.headers)
            if place is None or place[0] != at:
                raise _Changed
            size = place[2]
        else:
            size = whole_size(answer.headers)
        with self._lock:
            if known >= 0 and self.state.tag and _version(answer) not in {"", self.state.tag}:
                raise _Changed
            if (
                at and answer.status == 200
            ):  # The whole file from its start: this server knows no pieces, or not always.
                raise (
                    _Again(t("The connection was interrupted."))
                    if known == size and self._workers > 1
                    else _Changed
                )
            if known >= 0:
                if known != size:
                    raise _Changed
                return
            if size > MAX_SIZE:
                raise Problem("This file is too large for Veil.")
            if size > 0 and not self._room(size):
                raise Problem("There is not enough free disk space for this file.")
            self._alone = self._single or answer.status == 200
            self.state.size, part[2] = size, size
            self.state.tag = _version(answer) if answer.status == 206 else ""
            self._woken.notify_all()  # Now others can join.

    def _take(self, answer: OutboundResponse, file: BinaryIO, part: list[int], run: int) -> bool:
        """Write the next piece. Return whether there is more to do."""
        with self._lock:
            if part[2] >= 0 and part[1] >= part[2]:
                return False
        data = answer.read(PIECE)
        with self._lock:
            if run != self._run or self._stop.is_set():
                return False
            if not data:
                if part[2] >= 0:
                    raise _Again(t("The connection was interrupted."))
                self.state.size = part[2] = part[1]  # Only now it is known how large the file is.
                return False
            if part[2] >= 0:
                data = data[: part[2] - part[1]]
            file.seek(part[1])
            _write(file, data)
            part[1] += len(data)
            self._unchecked += len(data)
            if self._unchecked >= SPACE_CHECK:
                self._unchecked = 0
                if not self._room(SPACE_CHECK):
                    raise Problem("There is not enough free disk space.")
        if wait := max(limit.take(len(data)) for limit in self._limits):
            self._stop.wait(wait)
        return True


def _write(file: BinaryIO, data: bytes) -> None:
    """A file without a buffer may take less than everything at once."""
    view = memoryview(data)
    while view:
        view = view[file.write(view) :]


def _version(answer: OutboundResponse) -> str:
    """A sign that only stays the same if every byte does. Weak ones promise less, so they do not count."""
    tag = (answer.headers.get("ETag") or "").strip()
    if tag.startswith('"') and tag.endswith('"') and 2 < len(tag) <= 300 and tag.isprintable():
        return tag
    date = (answer.headers.get("Last-Modified") or "").strip()
    return date if 0 < len(date) <= 60 and date.isprintable() else ""
