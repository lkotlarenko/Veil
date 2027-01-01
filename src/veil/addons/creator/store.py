# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Keeps the projects of a person: every file of an addon that they are making."""

from __future__ import annotations

import json
import re
import secrets
import time
from collections.abc import Callable, Mapping
from typing import Any

from veil.core.community.tables import MAX_UNPACKED
from veil.core.database import Database, Migration
from veil.core.errors import Problem
from veil.core.i18n import t

MIGRATIONS: tuple[Migration, ...] = (
    (
        "CREATE TABLE creator_projects (id TEXT PRIMARY KEY, name TEXT NOT NULL, icon TEXT NOT NULL, version TEXT NOT NULL,"
        " made REAL NOT NULL, changed REAL NOT NULL, revision INTEGER NOT NULL DEFAULT 1, locked TEXT NOT NULL DEFAULT '[]')",
        "CREATE TABLE creator_files (project TEXT NOT NULL REFERENCES creator_projects (id) ON DELETE CASCADE, path TEXT NOT NULL,"
        " text INTEGER NOT NULL, content BLOB NOT NULL, PRIMARY KEY (project, path)) WITHOUT ROWID",
    ),
)
MAX_PROJECTS, MAX_FILES, MAX_TEXT = 100, 200, 1_000_000
_PATH = re.compile(
    r"[A-Za-z0-9_][A-Za-z0-9_ .-]{0,79}(?:/[A-Za-z0-9_][A-Za-z0-9_ .-]{0,79}){0,5}|\.tests/[A-Za-z0-9_.-]{1,80}"
)
Files = dict[str, str | bytes]


def check_path(path: object) -> str:
    """A name inside of the addon. What a package can really have is checked once more when it is opened."""
    if (
        not isinstance(path, str)
        or not _PATH.fullmatch(path)
        or ".." in path
        or path.endswith((".", " ", "/"))
    ):
        raise Problem("Use letters, digits, - and _ for the name of a file, and a / for a folder.")
    return path


class Projects:
    def __init__(self, database: Database, clock: Callable[[], float] = time.time) -> None:
        self._database = database
        self._clock = clock

    def all(self) -> list[dict[str, Any]]:
        rows = self._database.read(
            "SELECT id, name, icon, version, changed FROM creator_projects ORDER BY changed DESC"
        )
        return [dict(row) for row in rows]

    def _row(self, project: str) -> Any:
        rows = self._database.read("SELECT * FROM creator_projects WHERE id = ?", project)
        if not rows:
            raise Problem("This project is no longer here.", status=404)
        return rows[0]

    def about(self, project: str) -> dict[str, Any]:
        row = self._row(project)
        return {name: row[name] for name in ("id", "name", "icon", "version", "changed", "revision")}

    def locked(self, project: str) -> list[str]:
        """The steps of the database that are out already, so they never change again."""
        found = json.loads(self._row(project)["locked"])
        return [name for name in found if isinstance(name, str)] if isinstance(found, list) else []

    def files(self, project: str) -> Files:
        self._row(project)
        rows = self._database.read(
            "SELECT path, text, content FROM creator_files WHERE project = ? ORDER BY path", project
        )
        return {
            row["path"]: bytes(row["content"]).decode() if row["text"] else bytes(row["content"])
            for row in rows
        }

    def add(self, files: Mapping[str, str | bytes], locked: list[str]) -> str:
        project = secrets.token_hex(8)
        with self._database.transaction():
            if self._database.read("SELECT COUNT(*) AS n FROM creator_projects")[0]["n"] >= MAX_PROJECTS:
                raise Problem(
                    t("Veil keeps up to {most} projects. Delete one first.", most=MAX_PROJECTS), status=507
                )
            self._database.write(
                "INSERT INTO creator_projects (id, name, icon, version, made, changed, locked) VALUES (?, '', '', '', ?, ?, ?)",
                project, self._clock(), self._clock(), json.dumps(locked),
            )  # fmt: skip
            self._write(project, {}, files)
        return project

    def save(self, project: str, revision: int, change: Callable[[Files], Mapping[str, str | bytes]]) -> None:
        """Change the files. ``revision`` is what the page has seen, so that two devices never overwrite each other."""
        with self._database.transaction():
            if self._row(project)["revision"] != revision:
                raise Problem("This project was changed on another device. Here is its newest state.", status=409, code="changed")  # fmt: skip
            before = self.files(project)
            self._write(project, before, change(dict(before)))

    def _write(
        self, project: str, before: Mapping[str, str | bytes], files: Mapping[str, str | bytes]
    ) -> None:
        if len(files) > MAX_FILES:
            raise Problem(t("An addon can have up to {most} files.", most=MAX_FILES))
        size = 0
        for path, content in files.items():
            check_path(path)
            raw = content.encode() if isinstance(content, str) else content
            size += len(raw)
            if isinstance(content, str) and len(raw) > MAX_TEXT:
                raise Problem(t("“{name}” is too large to edit it here.", name=path), status=413)
            if before.get(path) != content or path not in before:
                self._database.write(
                    "INSERT OR REPLACE INTO creator_files (project, path, text, content) VALUES (?, ?, ?, ?)",
                    project, path, isinstance(content, str), raw,
                )  # fmt: skip
        if size > MAX_UNPACKED:
            raise Problem("This addon is too large.", status=413)
        for path in set(before) - set(files):
            self._database.write("DELETE FROM creator_files WHERE project = ? AND path = ?", project, path)
        name, icon, version = _shown(files)
        self._database.write(
            "UPDATE creator_projects SET changed = ?, revision = revision + 1, name = CASE ? WHEN '' THEN name ELSE ? END,"
            " icon = CASE ? WHEN '' THEN icon ELSE ? END, version = CASE ? WHEN '' THEN version ELSE ? END WHERE id = ?",
            self._clock(), name, name, icon, icon, version, version, project,
        )  # fmt: skip

    def lock(self, project: str, steps: list[str]) -> None:
        """Somebody may have this version now."""
        self._database.write(
            "UPDATE creator_projects SET locked = ? WHERE id = ?",
            json.dumps(sorted({*self.locked(project), *steps})), project,
        )  # fmt: skip

    def remove(self, project: str) -> None:
        self._row(project)
        with self._database.transaction():
            self._database.write("DELETE FROM creator_files WHERE project = ?", project)
            self._database.write("DELETE FROM creator_projects WHERE id = ?", project)


def _shown(files: Mapping[str, str | bytes]) -> tuple[str, str, str]:
    """What the list of projects says about one. A description that is broken right now changes nothing there."""
    try:
        data = json.loads(files.get("veil-addon.json", ""))
        found = [data.get(name) for name in ("name", "icon", "version")]
    except (ValueError, AttributeError, RecursionError):
        return "", "", ""
    name, icon, version = (value[:60] if isinstance(value, str) else "" for value in found)
    return name, icon, version
