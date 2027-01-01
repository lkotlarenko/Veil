# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The files that were saved last. Other tools can go on with them, as long as they are still there."""

from __future__ import annotations

import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from veil.addons.downloader.choice import MAX_SAVED
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.i18n import N
from veil.core.inputs import FilePage, OfferedFile
from veil.core.media_types import kind_of
from veil.security.paths import resolve_inside

NOT_THERE = N("This file is no longer available. It may have been moved or deleted.")


class Saved:
    def __init__(self, context: AddonContext, inside: str) -> None:
        self._context, self._database, self._inside = context, context.database, inside

    def add(self, root: Path, name: str, size: int) -> int:
        """Remember a new file. The oldest ones are forgotten."""
        with self._database.transaction():
            self._database.write(
                "INSERT INTO downloader_saved (root, name, kind, size, saved) VALUES (?, ?, ?, ?, ?)",
                str(root), name, kind_of(name) or "", size, time.time(),
            )  # fmt: skip
            number = int(self._database.read("SELECT MAX(id) AS id FROM downloader_saved")[0]["id"])
            self._database.write("DELETE FROM downloader_saved WHERE id <= ?", number - MAX_SAVED)
        return number

    def forget(self) -> None:
        self._database.write("DELETE FROM downloader_saved")

    def locate(self, item: object) -> OfferedFile | None:
        """Find a file again. Its folder still has to be one in which this person may save."""
        if not str(item).isascii() or not str(item).isdigit() or len(str(item)) > 15:
            return None
        rows = self._database.read("SELECT root, name FROM downloader_saved WHERE id = ?", int(str(item)))
        if not rows:
            return None
        folder = next(
            (folder.path for folder in self._context.shared.all() if str(folder.path) == rows[0]["root"]),
            None,
        )
        path = resolve_inside(folder, f"{self._inside}/{rows[0]['name']}") if folder else None
        return OfferedFile(path, rows[0]["name"]) if path else None

    def is_there(self, number: int) -> bool:
        return self.locate(number) is not None

    def find(self, search: str, kinds: Sequence[str], start: int, limit: int) -> FilePage:
        words, places = search.casefold().split(), {str(folder.path) for folder in self._context.shared.all()}
        rows = [
            row for row in self._database.read("SELECT id, root, name, kind, size FROM downloader_saved ORDER BY id DESC")
            if row["kind"] in kinds and row["root"] in places and all(word in row["name"].casefold() for word in words)
        ]  # fmt: skip
        there = [row for row in rows if self.locate(row["id"])]
        return FilePage([self._public(row) for row in there[start : start + limit]], len(there))

    @staticmethod
    def _public(row: Any) -> dict[str, Any]:
        return {
            "id": str(row["id"]),
            "name": row["name"],
            "kind": row["kind"],
            "size": row["size"],
            "thumb": "",
        }

    def give(self, item: object, keeper: str) -> str:
        """Put a copy into another addon and return its name there."""
        found = self.locate(item)
        if found is None:
            raise Problem(NOT_THERE, status=404)
        return self._context.inputs.keep(keeper, found.name, found.path)
