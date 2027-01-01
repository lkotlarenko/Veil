# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Runs llama.cpp once, for one picture or a few lines. If the graphics card has time and room, it helps, and if it fails,
the processor does the same work again."""

from __future__ import annotations

import logging
import os
import signal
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
_BROKEN = tuple(int(getattr(signal, name)) for name in ("SIGABRT", "SIGBUS", "SIGFPE", "SIGILL", "SIGSEGV") if hasattr(signal, name))  # fmt: skip


def crashed(code: int) -> bool:
    """Whether a program broke, instead of saying that something is wrong. Windows has large numbers for that, other systems signals."""
    return code >= 0xC0000000 or -code in _BROKEN


def ask(job: Job, binaries: Binaries, program: Path, part: Package, options: Sequence[str], home: Path, *, timeout: float,
        failed: str, alone: Sequence[str] = (), ending: bytes = b"") -> str:  # fmt: skip
    """Return what the program writes. ``alone`` are the options for the processor without a card, ``ending`` is what it
    writes last. On Windows, llama.cpp sometimes breaks while it closes. An answer that is complete is kept then, and
    anything else is tried once more."""
    threads = str(max(1, min(MAX_THREADS, (os.cpu_count() or 2) // 2, int(job.threads()))))
    withdraw: list[Callable[[], None]] = []

    def started(process: RunningProcess) -> None:
        withdraw.append(job.on_stop(process.stop))
        process.limit_memory(part.memory * 2)

    card = binaries.card_for(part.memory)
    tries = [card, None] if card else [None]
    again = True
    while tries:
        help = tries.pop(0)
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
        broke = crashed(result.code)
        if result.code == 0 or (broke and ending and result.output.replace(b"\r\n", b"\n").endswith(ending)):
            return result.output.decode("utf-8", "replace")
        # What it says may contain names of files, so only its number is written down.
        log.warning("%s ended with %s%s", program.stem, result.code, ", with the graphics card" if help else "")  # fmt: skip
        if broke and help is None and again:
            again = False
            tries.append(None)
    raise Problem(failed)
