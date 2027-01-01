# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What one person calls their folders, and into which one new files go if nothing else is chosen.

Nothing on the disk changes. A name of one's own only replaces the name that pages show.
"""

from __future__ import annotations

from pathlib import Path

from veil.core.database import Database, Migration
from veil.core.errors import Problem

MIGRATIONS: tuple[Migration, ...] = (
    ("CREATE TABLE folder_book (path TEXT PRIMARY KEY, name TEXT NOT NULL DEFAULT '', main INTEGER NOT NULL DEFAULT 0) WITHOUT ROWID",),
)  # fmt: skip
LONGEST = 60
MOST = 500  # Folders that somebody described. There can only be 32 for each tool.


class FolderBook:
    """All methods may be called by any thread."""

    def __init__(self, database: Database) -> None:
        self._database = database

    def name(self, path: Path) -> str:
        """The name that this person gave a folder, or nothing."""
        rows = self._database.read("SELECT name FROM folder_book WHERE path = ?", str(path))
        return str(rows[0]["name"]) if rows else ""

    def main(self) -> Path | None:
        """Where new files go if somebody chose nothing else."""
        rows = self._database.read("SELECT path FROM folder_book WHERE main = 1 LIMIT 1")
        return Path(rows[0]["path"]) if rows else None

    def call(self, path: Path, name: object) -> None:
        """Give a folder a name. An empty one brings its own name back."""
        if not isinstance(name, str):
            raise Problem("Enter a name.")
        text = " ".join("".join(char if char.isprintable() else " " for char in name).split())
        if len(text) > LONGEST:
            raise Problem("Choose a shorter name.")
        if text == path.name:
            text = ""
        self._make_room(path)
        self._database.write(
            "INSERT INTO folder_book (path, name) VALUES (?, ?) ON CONFLICT DO UPDATE SET name = excluded.name",
            str(path), text,
        )  # fmt: skip

    def prefer(self, path: Path | None) -> None:
        """Make a folder the usual one, or none."""
        if path is not None:
            self._make_room(path)
        with self._database.transaction():
            self._database.write("UPDATE folder_book SET main = 0 WHERE main = 1")
            if path is not None:
                self._database.write(
                    "INSERT INTO folder_book (path, main) VALUES (?, 1) ON CONFLICT DO UPDATE SET main = 1",
                    str(path),
                )

    def _make_room(self, path: Path) -> None:
        self._database.write("DELETE FROM folder_book WHERE name = '' AND main = 0")
        rows = self._database.read("SELECT COUNT(*) AS n FROM folder_book WHERE path <> ?", str(path))
        if rows[0]["n"] >= MOST:
            raise Problem("There are too many folders with names of their own.")
