# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Runs llama.cpp once, for one picture or a few lines. If the graphics card has time and room, it helps, and if it fails,
the processor does the same work again."""

from __future__ import annotations

import logging
import os
from collections.abc import Callable, Sequence
from pathlib import Path

from veil.core.binaries import Binaries
from veil.core.binary_catalog import Package
from veil.core.errors import Problem
from veil.core.job import Job
from veil.core.process import ProcessError, RunningProcess, run

log = logging.getLogger("veil")
MAX_THREADS = 8
MAX_OUTPUT = 64 * 1024
_HOMES = ("HOME", "USERPROFILE", "LOCALAPPDATA", "APPDATA", "XDG_CACHE_HOME", "LLAMA_CACHE", "TMPDIR", "TEMP", "TMP")  # fmt: skip


def ask(job: Job, binaries: Binaries, program: Path, part: Package, options: Sequence[str], home: Path, *, timeout: float,
        failed: str, alone: Sequence[str] = ()) -> str:  # fmt: skip
    """Return what the program writes. ``alone`` are the options for the processor without a card."""
    threads = str(max(1, min(MAX_THREADS, (os.cpu_count() or 2) // 2, int(job.threads()))))
    withdraw: list[Callable[[], None]] = []

    def started(process: RunningProcess) -> None:
        withdraw.append(job.on_stop(process.stop))
        process.limit_memory(part.memory * 2)

    card = binaries.card_for(part.memory)
    for help in (card, None) if card else (None,):
        given = [*options, "-t", threads, "-tb", threads, "--offline", "--no-warmup", *(help.options if help else ("--device", "none", *alone))]  # fmt: skip
        environment = {"GGML_NO_BACKTRACE": "1", **(help.environment if help else {}), **dict.fromkeys(_HOMES, str(home))}  # fmt: skip
        try:
            result = run(program, given, timeout=timeout, folder=home, on_start=started, memory=part.memory * 2, polite=True,
                         max_output=MAX_OUTPUT, environment=environment)  # fmt: skip
        except ProcessError as exc:
            job.check()  # The job ended the program. Then nothing is wrong with it.
            if help is None:
                raise Problem(failed) from exc
            continue
        finally:
            for action in withdraw:
                action()
            withdraw.clear()
        job.check()
        if result.code == 0:
            return result.output.decode("utf-8", "replace")
        # What it says may contain names of files, so only its number is written down.
        log.warning("%s ended with %s%s", program.stem, result.code, ", with the graphics card" if help else "")  # fmt: skip
    raise Problem(failed)
