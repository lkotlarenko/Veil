# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Runs extensions. Each question to one starts a new Deno process without any permission, and ends it.

The process only talks with this file. It cannot read or write files, connect, start programs or see
variables, so an extension reaches nothing by itself. What it asks for is done here, or refused:
requests through ``visits.py``, pictures in the isolated picture process, and scripts of web pages in one more
Deno process, which can only answer with a text. See ``host/channel.js`` for the other side.
"""

from __future__ import annotations

import contextlib
import json
import secrets
import threading
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from veil.addons.folio.fetching import BROWSER_CHECK
from veil.addons.folio.visits import Trip, Visitor, pause
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.jobs import Job
from veil.core.media_types import picture_type
from veil.core.process import ProcessError, RunningProcess
from veil.security.files import private_folder

HOST = Path(__file__).resolve().parent / "host"
MEMORY = 256  # MB for the values of an extension, and as much for its own memory.
MAX_PROCESS = 1536 * 1024**2  # For everything. Windows enforces this one.
OPTIONS = (
    "run", "--quiet", "--no-prompt", "--no-config", "--no-remote", "--no-npm", "--no-lock", "--cached-only",
    f"--v8-flags=--max-old-space-size={MEMORY},--wasm-max-mem-pages={MEMORY * 16}",
)  # fmt: skip
QUIET = {"DENO_NO_UPDATE_CHECK": "1", "DENO_NO_PROMPT": "1", "NO_COLOR": "1"}
PARALLEL = 4
MAX_WAIT = 60.0
MAX_MESSAGE = 128 * 1024**2
MAX_HEAD = 32 * 1024**2
MAX_TURN = 15.0  # An extension that thinks longer than this is stuck.
MAX_TOTAL = 90.0
MAX_TOTAL_IN_JOB = 300.0
MAX_TURNS = 20_000
MAX_SCRIPTS = 4
MAX_SCRIPT_TIME = 10.0
MAX_DRAWN = 64
MAX_SLEEP = 30.0
STUCK = "This extension stopped working in the middle. Try again, or look for an update of it."
NO_DENO = "Extensions need the small program Deno. Set it up first."
TROUBLE = {
    "unsupported": "This extension cannot do that.",
    "network": "The site could not be reached.",
    "page": "The site answered in a way that this extension does not know. Look for an update of it.",
    "script": "The site needs scripts that this extension could not run.",
    "drawing": "This page could not be put together.",
    "version": "This extension was made for another version of Aidoku and does not work here.",
    "crash": STUCK,
}
OTHER = "This extension did not get what it was looking for. Try again later, or look for an update of it."
Ask = Callable[[dict[str, Any], Job | None], bytes]


@dataclass(frozen=True)
class Outcome:
    """What an extension answered."""

    result: Any
    parts: list[bytes] = field(default_factory=list)
    changes: Mapping[str, Any] = field(default_factory=dict)


class Refusal(Problem):
    """An extension says that something did not work. ``kind`` is one of the names in TROUBLE."""

    def __init__(self, text: str, kind: str, changes: Mapping[str, Any]) -> None:
        super().__init__(text, status=502, code="browser_check" if kind == "browser" else "")
        self.kind = kind
        self.changes = changes


def pack(head: Mapping[str, Any], parts: Sequence[bytes] = ()) -> bytes:
    text = json.dumps({**head, "parts": [len(part) for part in parts]}).encode()
    size = 4 + len(text) + sum(len(part) for part in parts)
    if size > MAX_MESSAGE:
        raise ValueError("This message is too long.")
    return b"".join((size.to_bytes(4, "big"), len(text).to_bytes(4, "big"), text, *parts))


def unpack(data: bytes) -> tuple[dict[str, Any], list[bytes]]:
    """Read a message. Raises ValueError for anything that is none."""
    size = int.from_bytes(data[:4], "big")
    if size > MAX_HEAD or size + 4 > len(data):
        raise ValueError("This is no message.")
    try:
        head = json.loads(data[4 : 4 + size])
    except RecursionError as exc:
        raise ValueError("This is no message.") from exc
    sizes = head.get("parts") if isinstance(head, dict) else None
    if not isinstance(sizes, list) or not all(type(part) is int and part >= 0 for part in sizes):
        raise ValueError("This is no message.")
    parts, at = [], 4 + size
    for part in sizes:
        parts.append(data[at : at + part])
        at += part
    if at != len(data):
        raise ValueError("This message has another length.")
    return head, parts


class _Scripts:
    """Scripts of web pages. Each context is a process of its own, and lives as long as the question."""

    def __init__(self, start: Callable[[str], contextlib.AbstractContextManager[RunningProcess]]) -> None:
        self._start = start
        self._open: dict[int, tuple[Any, RunningProcess]] = {}

    def ask(self, head: Mapping[str, Any]) -> dict[str, Any]:
        name, how, code = head["script"], head["do"], head["code"]
        if type(name) is not int or how not in {"eval", "wait", "get"} or not isinstance(code, str):
            raise ValueError("This is no question for a script.")
        if name not in self._open:
            if len(self._open) >= MAX_SCRIPTS:
                return {"value": None}
            manager = self._start("script.js")
            self._open[name] = manager, manager.__enter__()
        try:
            answer, _ = unpack(
                self._open[name][1].ask(pack({"do": how, "code": code}), MAX_HEAD, MAX_SCRIPT_TIME)
            )
        except (OSError, ValueError):
            return {"value": None}
        value = answer.get("value")
        return {"value": value if isinstance(value, str) else None}

    def close(self) -> None:
        for manager, _ in self._open.values():
            manager.__exit__(None, None, None)
        self._open.clear()


class Engine:
    def __init__(self, context: AddonContext, picture: Ask) -> None:
        self._context = context
        self._picture = picture
        self._places = threading.BoundedSemaphore(PARALLEL)

    @property
    def ready(self) -> bool:
        return self._context.find_binary("deno") is not None

    def run(self, wasm: bytes, visitor: Visitor, task: Mapping[str, Any], more: Sequence[bytes] = (),
            job: Job | None = None) -> Outcome:  # fmt: skip
        """Ask an extension one thing. Raises a Problem for people if it does not work."""
        deno = self._context.find_binary("deno")
        if deno is None:
            raise Problem(NO_DENO, status=409, code="setup")

        def start(script: str) -> contextlib.AbstractContextManager[RunningProcess]:
            return self._context.talk(
                job, deno, (*OPTIONS, str(HOST / script)), environment=QUIET, memory=MAX_PROCESS
            )

        if not self._places.acquire(timeout=MAX_WAIT):
            raise Problem("Veil is busy. Please try again.", status=503)
        trip, scripts = Trip(job), _Scripts(start)
        try:
            with start("host.js") as process:
                head, parts = self._talk(process, pack(task, (wasm, *more)), visitor, trip, scripts)
        except (OSError, ValueError, KeyError, TypeError, IndexError, OverflowError, ProcessError) as exc:
            # It ended, was stopped or sent nonsense. All of these mean the same for people.
            if job:
                job.check()
            raise Refusal(STUCK, "crash", {}) from exc
        finally:
            scripts.close()
            self._places.release()
        visitor.slow_down(head.get("limit"))
        changes = head.get("changes") if isinstance(head.get("changes"), dict) else {}
        assert isinstance(changes, dict)  # noqa: S101
        trouble = head.get("trouble")
        if trouble or (trip.trouble == BROWSER_CHECK and not trip.answers):
            raise _refusal(trouble, trip, changes)
        return Outcome(head.get("result"), parts, changes)

    def _talk(self, process: RunningProcess, message: bytes, visitor: Visitor, trip: Trip,
              scripts: _Scripts) -> tuple[dict[str, Any], list[bytes]]:  # fmt: skip
        end = time.monotonic() + (MAX_TOTAL_IN_JOB if trip.job else MAX_TOTAL)
        for _turn in range(MAX_TURNS):
            left = end - time.monotonic()
            if left <= 0:
                raise OSError("This took too long.")
            head, parts = unpack(process.ask(message, MAX_MESSAGE, min(MAX_TURN, left)))
            if trip.job:
                trip.job.check()
            if head.get("done") is True:
                return head, parts
            match head.get("ask"):
                case "fetch":
                    visitor.slow_down(head["limit"])
                    message = pack(*visitor.fetch(head["requests"], parts, trip))
                case "measure":
                    message = pack(self._measure(parts[0], trip.job))
                case "draw":
                    message = pack(*self._draw(head, parts, trip.job))
                case "script":
                    message = pack(scripts.ask(head))
                case "sleep":
                    pause(trip.job, max(0.0, min(float(head["seconds"]), MAX_SLEEP, left)))
                    message = pack({})
                case _:
                    raise ValueError("This question is not known.")
        raise OSError("This took too long.")

    # --- Pictures ---

    @contextlib.contextmanager
    def _files(self, parts: Sequence[bytes]) -> Iterator[list[str]]:
        """Lay pictures on the disk for a moment, where the picture process can open them."""
        if len(parts) > MAX_DRAWN:
            raise ValueError("These are too many pictures.")
        folder = private_folder(self._context.cache / "arriving")
        paths: list[Path] = []
        try:
            for part in parts:
                path = folder / f"{secrets.token_hex(12)}.part"
                paths.append(path)
                path.write_bytes(part)
            yield [str(path) for path in paths]
        finally:
            for path in paths:
                path.unlink(missing_ok=True)

    def _measure(self, data: bytes, job: Job | None) -> dict[str, Any]:
        if not picture_type(data[:16]):
            return {"width": 0, "height": 0}
        try:
            with self._files([data]) as (path,):
                width, height = json.loads(self._picture({"do": "measure", "path": path}, job))
            return {"width": width, "height": height}
        except Problem:
            return {"width": 0, "height": 0}

    def _draw(
        self, head: Mapping[str, Any], parts: Sequence[bytes], job: Job | None
    ) -> tuple[dict[str, Any], list[bytes]]:
        try:
            with self._files(parts) as paths:
                task = {
                    "do": "draw", "width": int(head["width"]), "height": int(head["height"]),
                    "steps": list(head["steps"]), "paths": paths, "last": head["last"] is True,
                }  # fmt: skip
                return {}, [self._picture(task, job)]
        except Problem:
            return {"error": True}, []


def _refusal(trouble: object, trip: Trip, changes: Mapping[str, Any]) -> Refusal:
    kind, text = "other", ""
    if isinstance(trouble, dict):
        kind, text = str(trouble.get("kind")), " ".join(str(trouble.get("message") or "").split())[:300]
    if trip.trouble == BROWSER_CHECK:
        return Refusal(BROWSER_CHECK, "browser", changes)
    if kind == "message" and text:
        return Refusal(f"The extension says: “{text}”", kind, changes)
    if trip.trouble and kind != "version":
        return Refusal(trip.trouble, kind, changes)
    return Refusal(TROUBLE.get(kind, OTHER), kind, changes)
