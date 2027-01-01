# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What addons by other people keep on this computer: a database and a library of files for each.

An addon only ever says an id, never a path. Its SQL runs in ``sql_worker.py``, a process of its own.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import threading
import time
from collections import defaultdict
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path
from typing import Any

from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.i18n import N, t
from veil.core.job import DISK_RESERVE, Job
from veil.core.manifest import GUEST_KINDS
from veil.core.media_types import kind_of
from veil.core.workers import WorkerCrash, WorkerPool
from veil.core.zipping import safe_name
from veil.security.files import make_private, private_folder
from veil.security.paths import new_file_flags, resolve_inside

DATABASES, FILES = "databases", "files"  # Folders below the one for addons by other people.
MAX_FILES = 20_000
MAX_LIBRARY = 10 * 1024**3
MAX_FILE = 4 * 1024**3
MAX_OPEN = 8  # Files that are being written, for each addon.
MAX_PAGE = 200
MAX_STATEMENTS = 1000
CHUNK = 1024 * 1024
SPACE_EVERY = 32 * CHUNK
SQL_MEMORY = 512 * 1024**2
SQL_TIMEOUT = 25.0  # A little more than the worker allows itself.
SQL_ANSWER = 24 * 1024**2
STEPS_TIMEOUT = 300.0
FULL = N("The library of this addon is full. Delete something in it first.")
NO_SPACE = N("There is not enough free disk space.")
_ID = re.compile(r"[0-9a-f]{32}")


def _room(folder: Path) -> int:
    """How many bytes may still be written, so that the computer always keeps its reserve."""
    return max(0, shutil.disk_usage(folder).free - DISK_RESERVE)


class Databases:
    """One SQLite file for each addon that has the permission."""

    def __init__(self, folder: Path) -> None:
        self._folder = folder / DATABASES
        self._pool = WorkerPool(Path(__file__).with_name("sql_worker.py"), parallel=2, memory=SQL_MEMORY)
        self._lock = threading.Lock()
        self._locks: dict[str, threading.Lock] = defaultdict(threading.Lock)

    def path(self, addon: str) -> Path:
        return self._folder / f"{addon}.db"

    def size(self, addon: str) -> int:
        """The bytes on the disk, together with what SQLite keeps next to it for a while."""
        found = 0
        for ending in ("", "-wal"):
            try:
                found += self.path(addon).with_name(f"{addon}.db{ending}").stat().st_size
            except OSError:
                continue
        return found

    def _ask(self, task: dict[str, Any], timeout: float = SQL_TIMEOUT) -> dict[str, Any]:
        try:
            found = json.loads(self._pool.ask(task, timeout=timeout, limit=SQL_ANSWER))
        except (WorkerCrash, ValueError) as exc:
            raise Problem("The database of this addon stopped working. Please try again.", status=502) from exc  # fmt: skip
        if not isinstance(found, dict) or "problem" in found:
            raise Problem(
                str(found.get("problem", ""))[:400] or "The database of this addon stopped working."
            )
        return found

    def _ready(self, addon: str) -> Path:
        path = self.path(addon)
        if not path.exists():
            private_folder(self._folder)
            os.close(os.open(path, os.O_RDWR | os.O_CREAT, 0o600))
            make_private(path)
        return path

    def run(self, addon: str, steps: Callable[[], list[str]], count: int, statements: object) -> Any:
        """Run statements together, completely or not at all. ``steps`` reads the files that make the tables."""
        if not isinstance(statements, list) or not 0 < len(statements) <= MAX_STATEMENTS or any(
            not isinstance(item, list) or len(item) != 2 for item in statements
        ):  # fmt: skip
            raise Problem(t("Give up to {most} statements with their values.", most=MAX_STATEMENTS))
        with self._lock:
            lock = self._locks[addon]
        with lock:
            path = self._ready(addon)
            # While SQLite changes something, it also needs a file with the old state.
            room = _room(self._folder) // 2
            task = {"path": str(path), "step": count, "statements": statements, "room": room}
            found = self._ask(task)
            if found.get("behind"):
                self._ask({"path": str(path), "steps": steps(), "room": room}, STEPS_TIMEOUT)
                found = self._ask(task)
        return found["answer"]

    def check(self, addon: str, steps: list[str], folder: Path) -> None:
        """Try the steps of a new version with a copy of the data, before the version is used."""
        trial = folder / "trial.db"
        try:
            if self.path(addon).exists():
                if _room(folder) < 2 * self.path(addon).stat().st_size:
                    raise Problem(NO_SPACE, status=507)
                self.copy(addon, trial)
            self._ask({"path": str(trial), "steps": steps, "room": _room(folder) // 2}, STEPS_TIMEOUT)
        finally:
            for file in (trial, folder / "trial.db-journal"):
                file.unlink(missing_ok=True)

    def copy(self, addon: str, target: Path) -> None:
        """Copy a database as it is at one moment."""
        self.copy_file(self.path(addon), target)

    def copy_file(self, source: Path, target: Path) -> None:
        os.close(os.open(target, new_file_flags(), 0o600))
        self._ask({"path": str(source), "copy": str(target)}, STEPS_TIMEOUT)

    def forget(self, addon: str) -> None:
        with self._lock:
            lock = self._locks[addon]
        with lock:
            for ending in ("", "-journal"):
                self.path(addon).with_name(f"{addon}.db{ending}").unlink(missing_ok=True)

    def close(self) -> None:
        self._pool.close()


class Writing:
    """A file on its way into a library. It only counts once ``finish`` was called."""

    def __init__(self, library: Library, addon: str, name: str, expected: int, task: str = "") -> None:
        self._library = library
        self.addon = addon
        self.id = secrets.token_hex(16)
        self.name = name
        self.task = task
        self._expected = expected
        self.size = 0
        self._next_look = 0
        self._path = library.folder(addon) / f"{self.id}.part"
        self._file = os.fdopen(os.open(self._path, new_file_flags(), 0o600), "wb")

    def write(self, data: bytes) -> None:
        if self._file.closed:
            raise Problem("This file is no longer being written.", status=404)
        if self.size + len(data) > MAX_FILE or (self._expected and self.size + len(data) > self._expected):
            raise Problem("This file is larger than it may be.", status=413)
        self._library.make_room(self, len(data))
        if self.size >= self._next_look:
            self._next_look = self.size + SPACE_EVERY
            if _room(self._path.parent) < SPACE_EVERY:
                raise Problem(NO_SPACE, status=507)
        self._file.write(data)
        self.size += len(data)

    def finish(self) -> dict[str, Any]:
        self._file.close()
        if self._expected and self.size != self._expected:
            raise Problem("The file did not arrive completely. Please try again.")
        return self._library.arrived(self, self._path)

    def close(self) -> None:
        """Called in the end, whatever happened."""
        self._file.close()
        self._library.gone(self)
        self._path.unlink(missing_ok=True)


class Library:
    """The files of all addons by other people. Each addon only sees its own."""

    def __init__(self, database: Database, folder: Path) -> None:
        self._database = database
        self._folder = folder / FILES
        self._lock = threading.RLock()
        self._writing: dict[str, Writing] = {}

    def folder(self, addon: str) -> Path:
        private_folder(self._folder)
        return private_folder(self._folder / addon)

    # --- Looking ---

    @staticmethod
    def _public(row: Any) -> dict[str, Any]:
        return {name: row[name] for name in ("id", "name", "kind", "size", "created")}

    def find(self, addon: str, search: str = "", kinds: Sequence[str] = (), start: int = 0, limit: int = 60) -> dict[str, Any]:  # fmt: skip
        rows = self._database.read(
            "SELECT * FROM community_files WHERE addon = ? ORDER BY created DESC, id", addon
        )
        words = search.casefold().split()
        found = [
            self._public(row) for row in rows
            if (not kinds or row["kind"] in kinds) and all(word in row["name"].casefold() for word in words)
        ]  # fmt: skip
        start, limit = max(0, start), max(1, min(limit, MAX_PAGE))
        return {"files": found[start : start + limit], "total": len(found), "size": sum(row["size"] for row in rows)}  # fmt: skip

    def about(self, addon: str, file_id: object) -> dict[str, Any]:
        rows = (
            self._database.read("SELECT * FROM community_files WHERE addon = ? AND id = ?", addon, file_id)
            if isinstance(file_id, str) and _ID.fullmatch(file_id) else []
        )  # fmt: skip
        if not rows:
            raise Problem("This file is not in the library of this addon.", status=404)
        return self._public(rows[0])

    def path(self, addon: str, file_id: object) -> Path:
        found = self.about(addon, file_id)
        path = resolve_inside(self._folder / addon, found["id"])
        if path is None:
            raise Problem(t("“{name}” is no longer available.", name=found["name"]), status=404)
        return path

    # --- Changing ---

    def create(self, addon: str, name: object, expected: int = 0, task: str = "") -> Writing:
        """Begin a new file. Those that nobody finishes end with their ``task``. Of others only the newest stay open."""
        clean = safe_name(str(name or "").strip()[:200], "file.txt").lstrip(".") or "file.txt"
        if kind_of(clean) not in GUEST_KINDS:
            raise Problem(t("Veil does not know this kind of file: “{clean}”.", clean=clean), status=415)
        if not 0 <= expected <= MAX_FILE:
            raise Problem("This file is larger than it may be.", status=413)
        with self._lock:
            mine = [writing for writing in self._writing.values() if writing.addon == addon]
            if len(mine) >= MAX_OPEN:
                mine[0].close()
            writing = Writing(self, addon, clean, expected, task)
            self._writing[writing.id] = writing
        return writing

    def writing(self, addon: str, file_id: object) -> Writing:
        with self._lock:
            found = self._writing.get(str(file_id))
        if found is None or found.addon != addon:
            raise Problem("This file is no longer being written.", status=404)
        return found

    def make_room(self, writing: Writing, more: int) -> None:
        with self._lock:
            used = self._database.read(
                "SELECT COUNT(*) AS n, COALESCE(SUM(size), 0) AS size FROM community_files WHERE addon = ?",
                writing.addon,
            )[0]
            coming = sum(item.size for item in self._writing.values() if item.addon == writing.addon)
            if used["n"] >= MAX_FILES or used["size"] + coming + more > MAX_LIBRARY:
                raise Problem(FULL, status=507)

    def arrived(self, writing: Writing, path: Path) -> dict[str, Any]:
        with self._lock:
            if self._writing.pop(writing.id, None) is None:
                raise Problem("This file is no longer being written.", status=404)
            path.replace(path.with_suffix(""))
            created = max(time.time(), (self._database.read("SELECT MAX(created) AS n FROM community_files")[0]["n"] or 0) + 0.001)  # fmt: skip
            self._database.write(
                "INSERT INTO community_files VALUES (?, ?, ?, ?, ?, ?)",
                writing.addon, writing.id, writing.name, kind_of(writing.name) or "", writing.size, created,
            )  # fmt: skip
        return self.about(writing.addon, writing.id)

    def gone(self, writing: Writing) -> None:
        with self._lock:
            self._writing.pop(writing.id, None)

    def add(self, addon: str, name: object, source: Path, job: Job | None = None) -> dict[str, Any]:
        """Take a copy of a file."""
        writing = self.create(addon, name)
        try:
            with source.open("rb") as file:
                while data := file.read(CHUNK):
                    if job:
                        job.check()
                    writing.write(data)
            return writing.finish()
        finally:
            writing.close()

    def rename(self, addon: str, file_id: object, name: object) -> dict[str, Any]:
        """The kind stays, because other tools trust it."""
        found = self.about(addon, file_id)
        clean = safe_name(str(name or "").strip()[:200], "").lstrip(".")
        if not clean or kind_of(clean) != found["kind"]:
            raise Problem("Choose a name with the same ending.")
        self._database.write("UPDATE community_files SET name = ? WHERE addon = ? AND id = ?", clean, addon, found["id"])  # fmt: skip
        return self.about(addon, file_id)

    def remove(self, addon: str, file_id: object) -> None:
        found = self.about(addon, file_id)
        self._database.write("DELETE FROM community_files WHERE addon = ? AND id = ?", addon, found["id"])
        (self._folder / addon / found["id"]).unlink(missing_ok=True)

    def forget(self, addon: str) -> None:
        self.stop(addon)
        self._database.write("DELETE FROM community_files WHERE addon = ?", addon)
        shutil.rmtree(self._folder / addon, ignore_errors=True)

    def stop(self, addon: str, task: str = "") -> None:
        """Give up everything that this addon, or one task of it, has not finished."""
        with self._lock:
            mine = [
                writing
                for writing in self._writing.values()
                if writing.addon == addon and task in {"", writing.task}
            ]
        for writing in mine:
            writing.close()

    def clean_up(self) -> None:
        """Bring the list and the disk together. Called once when Veil starts."""
        known: dict[str, set[str]] = defaultdict(set)
        for row in self._database.read("SELECT addon, id FROM community_files"):
            known[row["addon"]].add(row["id"])
        for addon, ids in known.items():
            there = {path.name for path in self._entries(self._folder / addon)}
            for missing in ids - there:
                self._database.write("DELETE FROM community_files WHERE addon = ? AND id = ?", addon, missing)
        for folder in self._entries(self._folder):
            for path in self._entries(folder):
                if path.name not in known.get(folder.name, set()):
                    path.unlink(missing_ok=True)

    @staticmethod
    def _entries(folder: Path) -> Iterator[Path]:
        try:
            yield from list(folder.iterdir())
        except OSError:
            return
