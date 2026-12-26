# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Looks at one picture and writes words, with llama.cpp on this computer or a service of the owner.

A picture is never given to the program as it is. Veil's own helper for pictures, which is locked, opens it and makes a small
plain JPG of it. The program only sees that, runs without network, and answers with text that is checked like anything
else that comes from outside.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

from veil.core.binaries import Binaries
from veil.core.binary_catalog import Package
from veil.core.captions.words import LONGEST, TAGS, Wish
from veil.core.errors import Problem
from veil.core.i18n import N, t
from veil.core.job import Job
from veil.core.memory import free_memory
from veil.core.process import ProcessError, RunningProcess, run
from veil.core.services.registry import Services
from veil.security.files import private_folder

PROGRAM, LIBRARY = "llama-mtmd-cli", "llama"
SERVICE = "service:"
EDGE = 768  # The longer side of what a model sees. More only takes longer.
PIECES = 400  # Of the picture that the model looks at.
TIMEOUT = 900.0  # For one picture on an old computer.
MAX_THREADS = 8
MAX_OUTPUT = 64 * 1024
# Small models like to say one word again and again. These rules only allow a few words with commas between them.
_GRAMMAR = (
    'root ::= think? tag (", " tag){3,8} "\\n"?\n'
    'think ::= "<think>\\n\\n</think>\\n\\n"\n'
    'tag ::= [^,.\\n:;<>`(){}0-9 "*#-] [^,.\\n:;<>`(){}"*#]{1,23}'
)
_FAILED = N("The picture could not be described. This computer may have too little free memory for it.")


class Engine:
    def __init__(
        self, binaries: Binaries, services: Services, free: Callable[[], int | None] = free_memory
    ) -> None:
        self._binaries = binaries
        self._services = services
        self._free = free

    def _parts(self) -> list[Package]:
        return self._binaries.parts(LIBRARY) if self._binaries.find(PROGRAM) is not None else []

    def models(self) -> list[dict[str, Any]]:
        """Return everything that can describe a picture now. What runs on this computer comes first."""
        return [
            {"id": part.id, "name": part.name, "help": part.purpose, "here": True} for part in self._parts()
        ] + [
            {"id": f"{SERVICE}{key}", "name": name, "help": t("Every picture is sent to this service."), "here": False}
            for key, name in self._services.eyes()
        ]  # fmt: skip

    def open(self, model: str) -> Callable[[Job, Path, Wish], str]:
        """Get a model ready for one job. What it returns describes one plain JPG."""
        if model.startswith(SERVICE):
            service = self._services.eye(model.removeprefix(SERVICE))
            return lambda job, picture, wish: service.describe(
                picture.read_bytes(), wish.question, LONGEST[wish.style], job.on_stop
            )
        part = next((part for part in self._parts() if part.id == model), None)
        program = self._binaries.find(PROGRAM)
        if part is None or program is None:
            raise Problem("Describing pictures is not set up yet.", code="no_model")
        free = self._free()
        if free is not None and free < part.memory:
            raise Problem(
                t(
                    "This computer has too little free memory for the model “{name}”. Close other programs or choose a smaller model.",
                    name=part.name,
                )
            )
        knows, sees = self._binaries.files(part.id)  # Compared with their checksums, once for each job.
        return lambda job, picture, wish: self._ask(job, program, part, (knows, sees), picture, wish)

    @staticmethod
    def _ask(
        job: Job, program: Path, part: Package, files: tuple[Path, Path], picture: Path, wish: Wish
    ) -> str:
        threads = str(max(1, min(MAX_THREADS, (os.cpu_count() or 2) // 2, int(job.threads()))))
        options = [
            "-m", str(files[0]), "--mmproj", str(files[1]), "--image", str(picture), "-p", wish.question, "--offline",
            # Only the processor: the graphics card belongs to games and films.
            "--device", "none", "--no-mmproj-offload", "-t", threads, "-tb", threads, "-n", str(LONGEST[wish.style]), "-c", "4096",
            "--image-max-tokens", str(PIECES), "--temp", "0.1", "--seed", "1", "--repeat-penalty", "1.1", "--no-warmup",
        ]  # fmt: skip
        if wish.style == TAGS:
            options += ["--grammar", _GRAMMAR]
        home = private_folder(job.folder / "home")
        withdraw: list[Callable[[], None]] = []

        def started(process: RunningProcess) -> None:
            withdraw.append(job.on_stop(process.stop))
            process.limit_memory(part.memory * 2)

        try:
            result = run(
                program, options, timeout=TIMEOUT, folder=home, on_start=started, memory=part.memory * 2, polite=True,
                max_output=MAX_OUTPUT, environment={"GGML_NO_BACKTRACE": "1", **dict.fromkeys(("HOME", "USERPROFILE", "LOCALAPPDATA", "APPDATA", "XDG_CACHE_HOME", "LLAMA_CACHE", "TMPDIR", "TEMP", "TMP"), str(home))},
            )  # fmt: skip
        except ProcessError as exc:
            job.check()  # The job ended the program. Then nothing is wrong with it.
            raise Problem(_FAILED) from exc
        finally:
            for action in withdraw:
                action()
        job.check()
        if result.code != 0:
            raise Problem(_FAILED)
        return result.output.decode("utf-8", "replace")
