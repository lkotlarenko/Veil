# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Looks at one picture and writes words, with llama.cpp on this computer or a service of the owner.

A picture is never given to the program as it is. Veil's own helper for pictures, which is locked, opens it and makes a small
plain JPG of it. The program only sees that, runs without network, and answers with text that is checked like anything
else that comes from outside.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from veil.core.binaries import Binaries
from veil.core.binary_catalog import Package
from veil.core.captions.asking import ask
from veil.core.captions.words import BRIEF, LONGEST, MOST_TAGS, RICH, TAGS, WHOLE, Wish
from veil.core.errors import Problem
from veil.core.i18n import N, t
from veil.core.job import Job
from veil.core.memory import free_memory
from veil.core.services.registry import Services
from veil.security.files import private_folder

PROGRAM, LIBRARY = "llama-mtmd-cli", "llama"
SERVICE = "service:"
EDGE = 1024  # The longer side of the plain copy.
# Pieces of the picture that the model looks at. More of them show small things and take longer.
PIECES = {BRIEF: 400, RICH: 400, WHOLE: 800}
LARGE = 3 * 1024**3  # Bytes of memory.
TIMEOUT = 900.0  # For one picture on an old computer.
# Small models like to say one word again and again. These rules only allow a few words with commas between them.
_GRAMMAR = (
    'root ::= think? tag (", " tag){3,%d} "\\n"?\n'
    'think ::= "<think>\\n\\n</think>\\n\\n"\n'
    'tag ::= [^,.\\n:;<>`(){}0-9 "*#-] [^,.\\n:;<>`(){}"*#]{1,23}'
)
# A text and a few words, in the one form that Veil can read.
_GRAMMAR_BOTH = (
    'root ::= think? "{\\"caption\\": \\"" text "\\", \\"tags\\": [" tag (", " tag){3,%d} "]}" "\\n"?\n'
    'think ::= "<think>\\n\\n</think>\\n\\n"\n'
    "text ::= piece{0,%d} letter{1,200}\n"
    "piece ::= letter{200}\n"
    'letter ::= [^"\\\\\\n<>{}]\n'
    'tag ::= "\\"" [^,.\\n:;<>`(){}0-9 "*#\\\\-] [^,.\\n:;<>`(){}"*#\\\\]{1,23} "\\""'
)
_LETTERS = 6  # For each piece of a word. A longer text would leave no room for the words.
_ENDING = b"\n\n\n"  # One line break ends the answer, two the program.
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
                picture.read_bytes(), wish.question, wish.longest, job.on_stop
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

    def _ask(self, job: Job, program: Path, part: Package, files: tuple[Path, Path], picture: Path, wish: Wish) -> str:  # fmt: skip
        options = [
            "-m", str(files[0]), "--mmproj", str(files[1]), "--image", str(picture), "-p", wish.question, "-n", str(wish.longest), "-c", "4096",
            "--image-max-tokens", str(PIECES[wish.detail]), "--temp", "0.1", "--seed", "1", "--repeat-penalty", "1.1",
        ]  # fmt: skip
        if part.memory > LARGE:
            options.append("--no-repack")  # Another copy of the model would be a little faster, and need twice the memory.  # fmt: skip
        if wish.both:
            options += ["--grammar", _GRAMMAR_BOTH % (MOST_TAGS[wish.detail] - 1, LONGEST[wish.style][wish.detail] * _LETTERS // 200)]  # fmt: skip
        elif wish.style == TAGS:
            options += ["--grammar", _GRAMMAR % (MOST_TAGS[wish.detail] - 1)]
        home = private_folder(job.folder / "home")
        return ask(job, self._binaries, program, part, options, home, timeout=TIMEOUT, failed=_FAILED, alone=("--no-mmproj-offload",), ending=_ENDING)  # fmt: skip
