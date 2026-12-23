# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What belongs to Veil: what goes into a backup, and what never does."""

from __future__ import annotations

import os
from collections.abc import Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from veil.core.backup.swap import Group
from veil.core.contract import Addon, OwnFiles
from veil.core.errors import Problem

EVERY_ROW = "1"
# Never part of a backup. After a restore, this computer keeps its own.
STAYS_HERE: Mapping[str, str] = {
    "vault": EVERY_ROW, "installation": EVERY_ROW, "backup_state": EVERY_ROW,
    # Nobody confirmed the programs of a backup, so addons by other people are never brought by one.
    "community_addons": EVERY_ROW,
}  # fmt: skip
EMPTIED = ("jobs", "secrets")  # Secrets go into an encrypted backup in their own way.
# Rows of other tables that stay as they are here: a backup opens this computer to nobody.
OWN_ROWS: Mapping[str, str] = {
    "settings": "(owner = 'veil' AND name = 'network') OR owner = 'community'",
    "secrets": "name LIKE 'tls/%'",
}
PRIVATE_SECRETS = ("tls/",)  # Private keys never leave the computer, not even encrypted.


@dataclass(frozen=True)
class Files:
    """The files of one kind that one addon keeps."""

    addon: type[Addon]
    own: OwnFiles
    folder: Path

    @property
    def id(self) -> str:
        return f"{self.addon.id}/{self.own.name}"

    def walk(self) -> Iterator[tuple[str, Path, int]]:
        """Return all files with their names in a backup and their sizes."""
        waiting = [(f"files/{self.id}", self.folder)]
        while waiting:
            name, folder = waiting.pop()
            try:
                entries = sorted(os.scandir(folder), key=lambda entry: entry.name)
            except OSError:
                continue
            for entry in entries:
                if (
                    entry.is_symlink()
                    or entry.name.startswith(".")
                    or entry.name.endswith((".part", ".new", ".tmp"))
                ):
                    continue
                if entry.is_file():
                    yield f"{name}/{entry.name}", Path(entry.path), entry.stat().st_size
                elif self.own.folder and entry.is_dir() and not entry.name.startswith("new-"):
                    waiting.append((f"{name}/{entry.name}", Path(entry.path)))

    def measure(self) -> tuple[int, int]:
        count = size = 0
        for _, _, one in self.walk():
            count, size = count + 1, size + one
        return count, size


class Contents:
    """``storage`` is where addons keep their files. It is a part of ``data``."""

    def __init__(self, addons: Sequence[type[Addon]], data: Path, storage: Path) -> None:
        self._addons = addons
        self._place = storage.relative_to(data)
        self.files = {
            found.id: found
            for addon in addons for own in addon.own_files
            for found in [Files(addon, own, storage / addon.id / own.folder)]
        }  # fmt: skip

    def check(self, chosen: Any) -> list[str]:
        if not isinstance(chosen, list) or not all(
            isinstance(item, str) and item in self.files for item in chosen
        ):
            raise Problem("Choose which files belong to the backup.")
        return [name for name in self.files if name in chosen]

    def usual(self) -> list[str]:
        return [name for name, files in self.files.items() if not files.own.large]

    def left_out(self) -> list[str]:
        """The tables that a backup has no rows of."""
        return [*STAYS_HERE, *EMPTIED, *(table for addon in self._addons for table in addon.stays_here)]

    def stays(self, brought: Collection[str]) -> dict[str, str]:
        """The tables that keep their rows after a restore that brought these files."""
        without = (
            table for name, files in self.files.items() if name not in brought for table in files.own.tables
        )
        ours = {table: rows for addon in self._addons for table, rows in addon.stays_here.items()}
        return {**STAYS_HERE, **ours, **dict.fromkeys(without, EVERY_ROW)}

    def groups(self, brought: Collection[str]) -> list[Group]:
        return [
            Group(name, (self._place / files.addon.id / files.own.folder).as_posix(), not files.own.folder, name not in brought)
            for name, files in self.files.items()
        ]  # fmt: skip

    def public(self, database: int) -> dict[str, Any]:
        found = []
        for name, files in self.files.items():
            count, size = files.measure()
            found.append(
                {"id": name, "addon": files.addon.name, "label": files.own.label, "large": files.own.large,
                 "count": count, "size": size}
            )  # fmt: skip
        return {"database": database, "files": found}
