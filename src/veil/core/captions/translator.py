# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Translates the lines of subtitles, with llama.cpp on this computer or a service of the owner.

A model gets numbered lines and nothing else. It never sees a time, so it can never move one. Whatever it answers is
checked: as many lines as were asked, in their order, and plain words. Lines that do not come back are asked for again
in smaller groups, and in the end stay as they were.
"""

from __future__ import annotations

import os
import re
import secrets
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from veil.core.binaries import Binaries
from veil.core.binary_catalog import TRANSLATE, Package
from veil.core.captions.engine import LIBRARY, MAX_THREADS, SERVICE
from veil.core.errors import Problem
from veil.core.i18n import N, t
from veil.core.job import Job
from veil.core.letters import visible
from veil.core.memory import free_memory
from veil.core.process import ProcessError, RunningProcess, run
from veil.core.services.registry import Services
from veil.security.files import private_folder

PROGRAM = "llama-completion"
LINES, SIGNS = 20, 1200  # The most that a model gets at once. With more, small models lose lines.
CONTEXT = 4096
TIMEOUT = 900.0  # For one group of lines on an old computer.
MAX_LINE = 1000
MAX_OUTPUT = 64 * 1024
# The code of a language, its name for people, and its name for a model.
TARGETS: dict[str, tuple[str, str]] = {
    "en": (N("English"), "English"), "pt-BR": (N("Brazilian Portuguese"), "Brazilian Portuguese"), "es": (N("Spanish"), "Spanish"),
    "ja": (N("Japanese"), "Japanese"), "ar": (N("Arabic"), "Arabic"), "bn": (N("Bengali"), "Bengali"), "zh": (N("Chinese"), "Simplified Chinese"),
    "zh-Hant": (N("Chinese (traditional)"), "Traditional Chinese"), "cs": (N("Czech"), "Czech"), "nl": (N("Dutch"), "Dutch"),
    "fr": (N("French"), "French"), "de": (N("German"), "German"), "he": (N("Hebrew"), "Hebrew"), "hi": (N("Hindi"), "Hindi"),
    "id": (N("Indonesian"), "Indonesian"), "it": (N("Italian"), "Italian"), "ko": (N("Korean"), "Korean"), "ms": (N("Malay"), "Malay"),
    "fa": (N("Persian"), "Persian"), "pl": (N("Polish"), "Polish"), "pt": (N("Portuguese"), "Portuguese"), "ru": (N("Russian"), "Russian"),
    "tl": (N("Tagalog"), "Filipino"), "th": (N("Thai"), "Thai"), "tr": (N("Turkish"), "Turkish"), "uk": (N("Ukrainian"), "Ukrainian"),
    "ur": (N("Urdu"), "Urdu"), "vi": (N("Vietnamese"), "Vietnamese"),
}  # fmt: skip
_ASKED = (
    "Translate the following text into {language}. Note that you should only output the translated result without any additional"
    " explanation:\n\n{lines}"
)
_ANSWERED = re.compile(r"^\s*(\d{1,3})[.:)]\s*(.*)$")
_FAILED = N("The subtitles could not be translated. This computer may have too little free memory for it.")
_END = "[end of text]"
_CODES = re.compile(r"<(?=[|｜])")  # A line of a stranger never looks like an instruction for the model.

Ask = Callable[[Job, str, int], str]  # Question, and how many lines the answer has.
Translate = Callable[[Job, Sequence[str], str, Callable[[float], None]], list[str]]


def grammar(count: int) -> str:
    """Allow exactly the lines with these numbers. After the last one the model may stop at once: if it had to begin
    another line first, it would rather go on talking."""
    lines = ' "\\n" '.join(f'"{number}. " text' for number in range(1, count + 1))
    return f'root ::= "\\n"? {lines} "\\n"?\ntext ::= [^\\n]+\n'


def groups(lines: Sequence[str]) -> list[list[int]]:
    """Put lines together that go to the model at once. What has no letters needs no translation."""
    found: list[list[int]] = []
    size = 0
    for at, line in enumerate(lines):
        if not any(sign.isalpha() for sign in line):
            continue
        if not found or len(found[-1]) >= LINES or size + len(line) > SIGNS:
            found.append([])
            size = 0
        found[-1].append(at)
        size += len(line)
    return found


def numbered(answer: str, count: int) -> list[str] | None:
    """Return the lines of an answer, or None if they are not exactly the ones that were asked for."""
    found: list[str] = []
    for line in answer.replace(_END, "").splitlines():
        if not line.strip():
            continue
        match = _ANSWERED.match(line)
        if match is None or int(match[1]) != len(found) + 1:
            return None
        found.append(visible(match[2], MAX_LINE))
    return found if len(found) == count and all(found) else None


class Translators:
    def __init__(
        self, binaries: Binaries, services: Services, free: Callable[[], int | None] = free_memory
    ) -> None:
        self._binaries = binaries
        self._services = services
        self._free = free

    def _parts(self) -> list[Package]:
        return self._binaries.parts(LIBRARY, TRANSLATE) if self._binaries.find(PROGRAM) is not None else []

    def models(self) -> list[dict[str, Any]]:
        """Return everything that can translate now. What runs on this computer comes first."""
        return [
            {"id": part.id, "name": part.name, "help": part.purpose, "here": True} for part in self._parts()
        ] + [
            {"id": f"{SERVICE}{key}", "name": name, "help": t("Every line is sent to this service."), "here": False}
            for key, name in self._services.eyes()
        ]  # fmt: skip

    def check(self, model: object, to: object) -> tuple[str, str]:
        """Return a choice that comes from a page, or explain what is wrong with it."""
        if not isinstance(to, str) or to not in TARGETS:
            raise Problem("Choose a language from the list.")
        known = self.models()
        if not known:
            raise Problem("Translating is not set up yet.", code="no_translator")
        if not isinstance(model, str) or not any(one["id"] == model for one in known):
            raise Problem("Choose a model that is set up.")
        return model, to

    def name(self, model: str) -> str:
        return next((str(one["name"]) for one in self.models() if one["id"] == model), "")

    def open(self, model: str) -> Translate:
        """Get a model ready for one job."""
        if model.startswith(SERVICE):
            service = self._services.eye(model.removeprefix(SERVICE))
            return _with(lambda job, question, count: service.write(question, count * 120, job.on_stop))
        part = next((part for part in self._parts() if part.id == model), None)
        program = self._binaries.find(PROGRAM)
        if part is None or program is None:
            raise Problem("Translating is not set up yet.", code="no_translator")
        free = self._free()
        if free is not None and free < part.memory:
            raise Problem(
                t(
                    "This computer has too little free memory for the model “{name}”. Close other programs or choose a smaller model.",
                    name=part.name,
                )
            )
        (file,) = self._binaries.files(part.id)  # Compared with its checksum, once for each job.
        return _with(lambda job, question, count: _ask(job, program, part, file, question, count))


def _with(ask: Ask) -> Translate:
    def translate(job: Job, lines: Sequence[str], to: str, tell: Callable[[float], None]) -> list[str]:
        done = list(lines)
        waiting = groups(lines)
        whole, finished = sum(map(len, waiting)) or 1, 0
        missed = 0
        while waiting:
            job.check()
            group = waiting.pop(0)
            plain = [_CODES.sub("< ", " ".join(lines[at].split())) for at in group]
            text = "\n".join(f"{number}. {line}" for number, line in enumerate(plain, 1))
            answer = numbered(ask(job, _ASKED.format(language=TARGETS[to][1], lines=text), len(group)), len(group))  # fmt: skip
            job.check()
            if answer is not None and any(
                len(new) > 5 * len(old) + 80 for new, old in zip(answer, plain, strict=True)
            ):
                answer = None  # The model went on talking.
            if answer is None and len(group) > 1:
                middle = len(group) // 2
                waiting[:0] = [group[:middle], group[middle:]]
                continue
            finished += len(group)
            if answer is None:
                missed += 1
            for at, line in zip(group, answer or (), strict=False):
                done[at] = line
            tell(finished / whole)
        if missed * 2 > whole:
            raise Problem("The model does not translate this well enough. Try another model or another language.")  # fmt: skip
        return done

    return translate


def _ask(job: Job, program: Path, part: Package, model: Path, question: str, count: int) -> str:
    threads = str(max(1, min(MAX_THREADS, (os.cpu_count() or 2) // 2, int(job.threads()))))
    home = private_folder(job.folder / "home")
    name = secrets.token_hex(8)
    asked, rules = home / f"{name}.txt", home / f"{name}.gbnf"
    asked.write_text(question, "utf-8", newline="\n")
    rules.write_text(grammar(count), "utf-8", newline="\n")
    options = [
        "-m", str(model), "-f", str(asked), "--grammar-file", str(rules), "--jinja", "-st", "--no-display-prompt", "--offline",
        # Only the processor: the graphics card belongs to games and films.
        "--device", "none", "-t", threads, "-tb", threads, "-n", str(CONTEXT // 2), "-c", str(CONTEXT), "--temp", "0.1", "--seed", "1", "--no-warmup",
    ]  # fmt: skip
    withdraw: list[Callable[[], None]] = []

    def started(process: RunningProcess) -> None:
        withdraw.append(job.on_stop(process.stop))
        process.limit_memory(part.memory * 2)

    try:
        result = run(
            program, options, timeout=TIMEOUT, folder=home, on_start=started, memory=part.memory * 2, polite=True, max_output=MAX_OUTPUT,
            environment={"GGML_NO_BACKTRACE": "1", **dict.fromkeys(("HOME", "USERPROFILE", "LOCALAPPDATA", "APPDATA", "XDG_CACHE_HOME", "LLAMA_CACHE", "TMPDIR", "TEMP", "TMP"), str(home))},
        )  # fmt: skip
    except ProcessError as exc:
        job.check()  # The job ended the program. Then nothing is wrong with it.
        raise Problem(_FAILED) from exc
    finally:
        for action in withdraw:
            action()
        asked.unlink(missing_ok=True)
        rules.unlink(missing_ok=True)
    job.check()
    if result.code != 0:
        raise Problem(_FAILED)
    return result.output.decode("utf-8", "replace")
