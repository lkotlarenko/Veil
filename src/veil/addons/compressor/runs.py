# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What became of each file of a whole folder, together with the smaller files that wait for a decision.

Each run has a private folder. ``about.json`` says what it is, ``rows`` gets one line for every change of a file, and
``made`` holds the finished files. So nothing is lost if Veil ends in the middle, and removing the folder removes it all.
"""

from __future__ import annotations

import json
import secrets
import shutil
import threading
import time
from collections import Counter
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any

from veil.core.errors import Problem
from veil.core.inputs import Seen
from veil.security.files import private_folder, write_private

MOST_FILES = 5000  # In one run.
MOST_RUNS = 3
KEPT = 7 * 24 * 3600.0
WAITING, DONE, SKIPPED, FAILED, REPLACED = "waiting", "done", "kept", "failed", "replaced"
STATES = (WAITING, DONE, SKIPPED, FAILED, REPLACED)
PAGE = 100


@dataclass(frozen=True)
class Row:
    """One file. ``path`` and ``modified`` are what it was when its smaller version was made. Pages never see them."""

    ref: str
    name: str
    kind: str
    inside: str
    before: int
    thumb: str = ""
    state: str = WAITING
    after: int = 0
    ending: str = ""
    note: str = ""
    fix: str = ""  # What could help, see FIXES in plan.py.
    using: str = ""  # The fix that somebody chose for it.
    path: str = ""
    modified: int = 0

    @property
    def seen(self) -> Seen:
        return Seen(Path(self.path), self.before, self.modified)

    def public(self, number: int) -> dict[str, Any]:
        return {"number": number, **{name: getattr(self, name) for name in
                ("name", "kind", "inside", "thumb", "state", "before", "after", "ending", "note", "fix")}}  # fmt: skip


@dataclass
class About:
    folder: str  # The id of the folder at its addon.
    name: str
    media: str
    deep: bool
    wishes: dict[str, Any]
    created: float = field(default_factory=time.time)
    job: str = ""  # The newest task that works with it.
    halted: str = ""  # Why Veil ended early, if it did.
    halted_fix: str = ""


class Run:
    """One run. Only one task at a time changes it."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.id = folder.name
        self.made = private_folder(folder / "made")
        self.about = About(**json.loads((folder / "about.json").read_text("utf-8")))
        self.rows: list[Row] = []
        self._lock = threading.Lock()
        with (folder / "rows").open(encoding="utf-8") as lines:
            for line in lines:
                try:
                    number, values = json.loads(line)
                    row = Row(**values)
                except (ValueError, TypeError):
                    continue  # Veil ended while it wrote this line.
                if number == len(self.rows):
                    self.rows.append(row)
                elif 0 <= number < len(self.rows):
                    self.rows[number] = row

    def save(self) -> None:
        write_private(self.folder / "about.json", json.dumps(asdict(self.about)).encode())

    def set(self, number: int, **values: Any) -> Row:
        with self._lock:
            row = self.rows[number] = replace(self.rows[number], **values)
            with (self.folder / "rows").open("a", encoding="utf-8") as lines:
                # A line that was cut off must not spoil this one.
                lines.write("\n" + json.dumps([number, asdict(row)]) + "\n")
        return row

    def file(self, number: int) -> Path:
        return self.made / f"{number}{self.rows[number].ending}"

    def numbers(self, state: str) -> list[int]:
        return [number for number, row in enumerate(self.rows) if row.state == state]

    def summary(self) -> dict[str, Any]:
        """Everything for the cards above the list."""
        counts = Counter(row.state for row in self.rows)
        smaller = [row for row in self.rows if row.state in {DONE, REPLACED}]
        ready = [row for row in self.rows if row.state == DONE]
        return {
            "id": self.id, "name": self.about.name, "created": int(self.about.created), "job": self.about.job,
            "total": len(self.rows), "counts": {state: counts[state] for state in STATES},
            "before": sum(row.before for row in smaller), "after": sum(row.after for row in smaller),
            "ready_before": sum(row.before for row in ready), "ready_after": sum(row.after for row in ready),
            "all_before": sum(row.before for row in self.rows if row.state != WAITING),
            "fixes": dict(Counter(row.fix for row in self.rows if row.state == FAILED and row.fix)),
            "stronger": sum(row.state == SKIPPED and row.fix == "stronger" for row in self.rows),
            "halted": self.about.halted, "halted_fix": self.about.halted_fix,
            "until": int(self.about.created + KEPT),
        }  # fmt: skip

    def page(self, state: str, start: int, limit: int) -> dict[str, Any]:
        found = self.numbers(state) if state else list(range(len(self.rows)))
        part = found[max(0, start) : max(0, start) + max(1, min(limit, PAGE))]
        return {"total": len(found), "items": [self.rows[number].public(number) for number in part]}


class Runs:
    def __init__(self, folder: Path) -> None:
        self._folder = private_folder(folder)
        self._lock = threading.Lock()
        self._open: dict[str, Run] = {}

    def all(self) -> list[Run]:
        """The newest first. Those that are too old are gone."""
        found = []
        for folder in self._folder.iterdir():
            try:
                run = self.find(folder.name)
            except Problem:
                shutil.rmtree(folder, ignore_errors=True)  # Veil ended before it was complete.
                continue
            found.append(run)
        found.sort(key=lambda run: run.about.created, reverse=True)
        return found

    def tidy(self, busy: Iterable[str], room_for: int = 0) -> None:
        """Remove what is too old, and make room for new runs. Those with a task stay."""
        busy = set(busy)
        for place, run in enumerate(self.all()):
            old = time.time() - run.about.created > KEPT
            if run.id not in busy and (old or place >= MOST_RUNS - room_for):
                self.remove(run)

    def find(self, run_id: str) -> Run:
        with self._lock:
            if run := self._open.get(run_id):
                return run
            folder = self._folder / run_id
            try:
                if len(run_id) != 32 or not run_id.isalnum() or not folder.is_dir():
                    raise ValueError
                run = self._open[run_id] = Run(folder)
            except (OSError, ValueError, TypeError) as exc:
                raise Problem("These results are not here any more.", status=404) from exc
            return run

    def make(self, about: About, rows: Iterable[Row]) -> Run:
        folder = private_folder(self._folder / secrets.token_hex(16))
        lines = "".join(json.dumps([number, asdict(row)]) + "\n" for number, row in enumerate(rows))
        write_private(folder / "rows", lines.encode())
        write_private(folder / "about.json", json.dumps(asdict(about)).encode())
        return self.find(folder.name)

    def remove(self, run: Run) -> None:
        with self._lock:
            self._open.pop(run.id, None)
        shutil.rmtree(run.folder, ignore_errors=True)
