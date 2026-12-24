# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Reads the text in pictures with Tesseract, on this computer.

Two processes share the work, so that none of them has to be trusted. The one for pictures opens the file and only
hands out grey pixels. ``core/media/text_worker.py`` gets those pixels, and locks itself before the first one. What it
answers is checked here like anything else that comes from outside.
"""

from __future__ import annotations

import json
import secrets
import shutil
import unicodedata
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from veil.core.binaries import Binaries
from veil.core.errors import Problem
from veil.core.jobs import Job
from veil.core.media.pictures import ask_for_picture
from veil.core.packaged import part_command
from veil.core.process import RunningProcess, passed_environment
from veil.core.workers import WorkerPool
from veil.security.files import private_folder

LIBRARY = "tesseract"
SCRIPT = Path(__file__).resolve().parent / "media" / "text_worker.py"
MEMORY = 1536 * 1024**2
MAX_LANGUAGES = 5  # At once. Each one makes the work slower and the result less sure.
EDGE = 4000  # The longer side of what is read. More pixels only take longer.
OPEN_TIMEOUT = 60.0
PAGE_TIMEOUT = 240.0
MAX_ANSWER = 8 * 1024**2
MAX_WORDS = 20_000  # Of one picture.
MAX_WORD = 200
MAX_TEXT = 400_000  # Characters of one picture.
UNSURE = 40  # Signs without a letter or number that are less sure than this are mostly dirt.
_JOINERS = "\u200c\u200d"


class Unreadable(Problem):
    """One picture could not be read. The next one may work."""


@dataclass(frozen=True)
class PageText:
    """What was found in one picture. Places are pixels from the top left corner.

    A line is ``[start, direction, base, words]``. ``start`` is 2 for a new block, 1 for a new paragraph and 0
    otherwise. ``direction`` is 0 from left to right, 1 from right to left, and 2 from top to bottom. ``base`` is the
    line on which the letters stand, as two points. A word is ``[left, top, right, bottom, confidence, text]``.
    """

    width: int
    height: int
    lines: list[Any]
    text: str


class TextReader:
    def __init__(self, binaries: Binaries) -> None:
        self._binaries = binaries

    def languages(self) -> list[dict[str, Any]]:
        """Return the languages that can be read now."""
        if self._binaries.find(LIBRARY) is None:
            return []
        return [
            {"id": part.id, "name": part.name, "suits": list(part.suits)}
            for part in self._binaries.parts(LIBRARY)
        ]

    def check(self, languages: object) -> list[str]:
        """Return a choice of languages that comes from a page, or explain what is wrong with it."""
        known = [language["id"] for language in self.languages()]
        if not isinstance(languages, list) or not languages or any(item not in known for item in languages):
            raise Problem("Choose at least one language that is set up.")
        chosen = list(dict.fromkeys(languages))
        if len(chosen) > MAX_LANGUAGES:
            raise Problem(f"Choose up to {MAX_LANGUAGES} languages at once.")
        return chosen

    @contextmanager
    def open(self, job: Job, pictures: WorkerPool, languages: Sequence[str]) -> Iterator[Reading]:
        """Load the languages for the pictures of one job. Everything ends with the block or with the job."""
        library = self._binaries.find(LIBRARY)
        if library is None:
            raise Problem("Reading text is not set up yet.")
        # Copies in the folder of the job: Tesseract wants one folder, and nobody can remove them meanwhile.
        data = private_folder(job.folder / f"languages-{secrets.token_hex(4)}")
        names = []
        try:
            for language in self.check(list(languages)):
                files = self._binaries.files(language)  # Compared with their checksums now.
                names += [
                    file.stem for file in files
                ]  # Japanese has a second file for text from top to bottom.
                for file in files:
                    job.check(file.stat().st_size)
                    shutil.copyfile(file, data / file.name)
            reading = Reading(
                job, pictures, {"library": str(library), "data": str(data), "languages": "+".join(names)}
            )
            try:
                yield reading
            finally:
                reading.close()
        finally:
            shutil.rmtree(data, ignore_errors=True)


class Reading:
    """One helper process with its languages. It is replaced if a picture breaks it."""

    def __init__(self, job: Job, pictures: WorkerPool, start: dict[str, str]) -> None:
        self._job, self._pictures, self._start = job, pictures, start
        self._process: RunningProcess | None = None

    def close(self) -> None:
        process, self._process = self._process, None
        if process is not None:
            process.close()

    def _ask(self, question: dict[str, Any], pixels: bytes, timeout: float) -> bytes:
        process = self._process
        if process is None:
            return b""
        withdraw = self._job.on_stop(process.stop)
        try:
            return process.ask(json.dumps(question).encode() + b"\n" + pixels, MAX_ANSWER, timeout)
        except (OSError, ValueError):  # It ended, took too long or sent nonsense.
            self.close()
            return b""
        finally:
            withdraw()

    def _open(self) -> None:
        command = [*part_command(SCRIPT, ["-I", "-S"]), str(MEMORY)]
        environment = passed_environment({"OMP_THREAD_LIMIT": "1"})  # One processor is enough for one page.
        self._process = RunningProcess(command, SCRIPT.parent, environment, talk=True, memory=MEMORY)
        ready = self._ask(self._start, b"", OPEN_TIMEOUT)
        self._job.check()
        if ready != b"{}":
            self.close()
            raise Problem("The text could not be read. Set up the languages again in the settings.")

    def read(self, picture: Path) -> PageText:
        """Return the text of a picture. Raises Unreadable if only this one does not work."""
        try:
            grey = ask_for_picture(
                self._pictures, {"do": "grey", "path": str(picture), "edge": EDGE}, self._job
            )
        except Problem as exc:
            raise Unreadable(str(exc), status=exc.status) from exc
        width, height, pixels = int.from_bytes(grey[:4], "big"), int.from_bytes(grey[4:8], "big"), grey[8:]
        if self._process is None:
            self._open()
        answer = self._ask({"width": width, "height": height}, pixels, PAGE_TIMEOUT)
        self._job.check()
        try:
            lines = _checked(json.loads(answer), width, height)
        except (ValueError, TypeError, KeyError, OverflowError, RecursionError):
            self.close()
            raise Unreadable("The text of this page could not be read.") from None
        return PageText(width, height, lines, text_of(lines))


def _checked(answer: Any, width: int, height: int) -> list[Any]:
    """Build the lines anew, with nothing but numbers inside the picture and plain words."""
    lines: list[Any] = []
    words = size = 0
    for start, direction, base, found in answer["lines"]:
        kept = []
        for left, top, right, bottom, confidence, text in found:
            box = [_inside(left, width), _inside(top, height), _inside(right, width), _inside(bottom, height)]
            plain, sure = _plain(text), min(100, max(0, int(confidence)))
            dirt = sure < UNSURE and not any(sign.isalnum() for sign in plain)
            if not plain or dirt or box[0] >= box[2] or box[1] >= box[3]:
                continue
            words, size = words + 1, size + len(plain) + 2
            if words > MAX_WORDS or size > MAX_TEXT:
                break
            kept.append([*box, sure, plain])
        if kept:
            places = [_inside(value, limit) for value, limit in zip(base, (width, height) * 2, strict=True)]
            lines.append(
                [start if start in (1, 2) else 0, direction if direction in (1, 2) else 0, places, kept]
            )
    return lines


def _inside(value: Any, limit: int) -> int:
    return min(limit, max(0, int(value)))


def _plain(text: Any) -> str:
    """Leave out what nobody sees, such as control characters and marks that turn a text around."""
    if not isinstance(text, str):
        raise TypeError
    seen = (sign for sign in text[:MAX_WORD] if sign in _JOINERS or unicodedata.category(sign)[0] not in "CZ")
    return unicodedata.normalize("NFC", "".join(seen))


def _dense(sign: str) -> bool:
    """Whether a sign belongs to a script that has no spaces between words."""
    return unicodedata.east_asian_width(sign) in "WF" and not "\uac00" <= sign <= "\ud7a3"


def text_of(lines: Sequence[Any]) -> str:
    """Write the lines below each other, with an empty line between paragraphs."""
    parts: list[str] = []
    for at, (start, _direction, _base, words) in enumerate(lines):
        if at:
            parts.append("\n\n" if start else "\n")
        for number, word in enumerate(words):
            before = words[number - 1][5][-1] if number else ""
            if before and not (_dense(before) and _dense(word[5][0])):
                parts.append(" ")
            parts.append(word[5])
    return "".join(parts)
