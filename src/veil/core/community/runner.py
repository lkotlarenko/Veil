# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Runs the program of an addon: one new Deno process without any permission for each question.

What the program asks for goes to ``services.py``. ``backend.js`` is the other side.
"""

from __future__ import annotations

import json
import shutil
import threading
import time
from collections.abc import Collection, Mapping
from typing import Any

from veil.core.amounts import is_number
from veil.core.community.services import Services, to_bytes
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.i18n import N, t
from veil.core.job import DISK_RESERVE, Job, Stopped
from veil.core.media_types import WEB_PAGES, kind_of
from veil.core.process import ProcessError, RunningProcess
from veil.core.sandbox import FOLDER, MAX_MESSAGE, MAX_PROCESS, OPTIONS, QUIET, pack, second_try, unpack
from veil.core.zipping import safe_name

HOST = FOLDER.with_name("community") / "backend.js"
PARALLEL = 4
MAX_WAIT = 30.0
MAX_TURN = 30.0  # Seconds in which a program thinks without asking or telling anything.
MAX_TURN_IN_TASK = 300.0
MAX_TOTAL = 60.0
MAX_TURNS = 100_000
MAX_RESULT = 8 * 1024**2
MAX_TOLD = 4000
TELL_EVERY = 0.05
NO_DENO = N("This addon needs the small program Deno. Set it up first.")


class Crash(Problem):
    """The program ended, hung or sent nonsense."""

    status = 502


class Runner:
    """Shared by all addons, so that together they cannot fill the computer with processes."""

    def __init__(self) -> None:
        self._places = threading.BoundedSemaphore(PARALLEL)

    def run(self, context: AddonContext, name: str, program: bytes, services: Services, question: Mapping[str, Any],
            files: Collection[str], job: Job | None = None, seconds: float = 0.0) -> Any:  # fmt: skip
        """Ask the program one thing. ``name`` is that of the addon, and ``seconds`` how long a task may take."""
        deno = context.find_binary("deno")
        if deno is None:
            raise Problem(NO_DENO, status=409, code="setup")
        while not self._places.acquire(timeout=1.0 if job else MAX_WAIT):
            if job is None:
                raise Problem("Veil is busy. Please try again.", status=503)
            job.check()

        end = time.monotonic() + (seconds or MAX_TOTAL)

        def ask() -> dict[str, Any]:
            options = (*OPTIONS, str(HOST))
            with context.talk(job, deno, options, environment=QUIET, memory=MAX_PROCESS) as process:
                return self._talk(process, pack(question, (program,)), context, services, files, job, end)

        try:
            head = second_try(ask)
        except (OSError, ValueError, KeyError, TypeError, OverflowError, ProcessError) as exc:
            if isinstance(exc, Problem):
                raise
            if job:
                job.check()
                if time.monotonic() >= end:  # It only needed too long, so nothing is wrong with the program.
                    raise Problem(
                        t("“{name}” was not finished in time, so Veil stopped it.", name=name), status=504
                    ) from exc
            raise Crash(
                t(
                    "“{name}” stopped working in the middle. Try again, or look for an update of it.",
                    name=name,
                )
            ) from exc
        finally:
            self._places.release()
        trouble = head.get("trouble")
        if trouble is not None:
            text = " ".join(str(trouble).split())[:300]
            raise Problem(
                f"“{name}” says: {text}" if text else t("“{name}” could not do that.", name=name), status=502
            )
        return head.get("result")

    @staticmethod
    def _talk(process: RunningProcess, message: bytes, context: AddonContext, services: Services,
              files: Collection[str], job: Job | None, end: float) -> dict[str, Any]:  # fmt: skip
        told = 0.0
        for _turn in range(MAX_TURNS):
            left = end - time.monotonic()
            if left <= 0:
                raise OSError("This took too long.")
            head, parts = unpack(
                process.ask(message, MAX_MESSAGE, min(MAX_TURN_IN_TASK if job else MAX_TURN, left))
            )
            if job:
                job.check()
            if head.get("done") is True:
                if parts or len(str(head.get("result"))) > MAX_RESULT:
                    raise ValueError("This answer is too long.")
                return head
            service, given = head["ask"], head["given"]
            if not isinstance(given, dict):
                raise ValueError("This is no question.")
            try:
                answer: Any = None
                if service == "pages.tell":
                    data = given.get("data")
                    if len(json.dumps(data)) > MAX_TOLD:
                        raise Problem(
                            "Tell the pages up to 4,000 letters at once. They can ask for the rest."
                        )
                    # A program that tells more than anyone can read waits instead of flooding the pages.
                    time.sleep(max(0.0, told + TELL_EVERY - time.monotonic()))
                    told = time.monotonic()
                    context.tell_pages(data)
                elif service == "space" and job:
                    more = given.get("bytes")
                    if type(more) is not int or more < 0 or shutil.disk_usage(job.folder).free - more < DISK_RESERVE:  # fmt: skip
                        raise Problem("There is not enough free disk space for this.", status=507)
                elif service == "progress" and job:
                    done, total, part = (given.get(key) for key in ("done", "total", "part"))
                    job.progress(
                        done if type(done) is int and 0 <= done < 10**9 else None,
                        total if type(total) is int and 0 <= total < 10**9 else None,
                        str(given.get("text") or ""), float(part) if is_number(part) else 0.0,
                    )  # fmt: skip
                elif service == "result.write" and job:
                    _write(job, given)
                else:
                    answer = services.answer(service, given, files, job)
                message = pack({"answer": answer})
            except Stopped:
                raise
            except Problem as exc:
                message = pack({"problem": str(exc)})
        raise OSError("This took too long.")


def _write(job: Job, given: Mapping[str, Any]) -> None:
    """Add to the one file that a task can make."""
    if not job.file:
        name = safe_name(str(given.get("name") or ""), "result.txt").lstrip(".")
        if kind_of(name) in {None, "code"} or name.lower().endswith(WEB_PAGES):
            raise Problem(t("Veil does not know this kind of file: “{name}”.", name=name))
        job.file = name
    data = to_bytes(given.get("body"), MAX_MESSAGE // 2)
    job.check(len(data))
    with (job.folder / job.file).open("ab") as file:
        file.write(data)
