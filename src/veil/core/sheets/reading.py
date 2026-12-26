# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Asks the locked-in helper for the tables in a file."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from veil.core.i18n import N
from veil.core.jobs import Job
from veil.core.media.pictures import ask_for_picture
from veil.core.workers import WorkerPool

SCRIPT = Path(__file__).resolve().with_name("sheet_worker.py")
MEMORY = 1024**3
TIMEOUT = 60.0
_BROKEN = N("This table could not be read. It may be damaged, or be something else than its name says.")
PROBLEMS = {
    b"": _BROKEN, b"?broken": _BROKEN, b"?format": _BROKEN,
    b"?locked": N("This file is protected with a password. Open it in its own program and save a copy without one."),
    b"?large": N("This table is too large. Split it into several files."),
    b"?long": N("This table has too many rows or columns. Split it into several files."),
    b"?empty": N("There is nothing in this table."),
}  # fmt: skip


@dataclass(frozen=True)
class Table:
    name: str
    rows: list[list[str]]


class SheetReader:
    def __init__(self) -> None:
        self._workers = WorkerPool(SCRIPT, parallel=1, memory=MEMORY)

    def read(self, path: Path, job: Job | None = None) -> list[Table]:
        answer = ask_for_picture(self._workers, {"path": str(path)}, job, TIMEOUT, PROBLEMS)
        return [Table(str(one["name"]), one["rows"]) for one in json.loads(answer)]

    def close(self) -> None:
        self._workers.close()
