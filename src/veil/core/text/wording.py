# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Asks the locked-in helper for the words in a file."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from veil.core.i18n import N
from veil.core.job import Job
from veil.core.media.pictures import ask_for_picture
from veil.core.workers import WorkerPool

SCRIPT = Path(__file__).resolve().with_name("words_worker.py")
MEMORY = 2 * 1024**3
TIMEOUT = 120.0
_KINDS = {".pdf": "pdf", ".docx": "docx", ".odt": "odt", ".html": "html", ".htm": "html"}
_BROKEN = N("This file could not be read. It may be damaged, or be something else than its name says.")
PROBLEMS = {
    b"": _BROKEN, b"?broken": _BROKEN, b"?empty": N("There are no pages in this PDF."),
    b"?locked": N("This file is protected with a password. Open it in its own program and save a copy without one."),
    b"?large": N("This file is too large."),
    b"?crowded": N("This PDF has more than 3,000 pages."),
}  # fmt: skip


@dataclass(frozen=True)
class Words:
    text: str
    whole: int  # How many characters there are in all. ``text`` may only be the beginning.


class WordReader:
    def __init__(self) -> None:
        self._workers = WorkerPool(SCRIPT, parallel=1, memory=MEMORY)

    def read(self, path: Path, name: str, most: int, job: Job | None = None) -> Words:
        """Return the words of a file without their look. What it is, its name says."""
        kind = _KINDS.get(PurePosixPath(name).suffix.lower(), "text")
        answer = ask_for_picture(self._workers, {"path": str(path), "kind": kind, "most": most}, job, TIMEOUT, PROBLEMS)  # fmt: skip
        told = json.loads(answer)
        return Words(str(told["text"])[:most], int(told["whole"]))

    def close(self) -> None:
        self._workers.close()
