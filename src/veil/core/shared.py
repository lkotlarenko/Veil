# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Folders that an addon shares, so that others can put files there without knowing it."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from veil.core.errors import Problem
from veil.core.picker import FolderPicker


@dataclass(frozen=True)
class SharedFolder:
    id: str
    name: str
    path: Path

    def public(self) -> dict[str, str]:
        return {"id": self.id, "name": self.name}


class SharedFolders:
    def __init__(self, picker: FolderPicker) -> None:
        self._picker = picker
        self._offers: list[tuple[Callable[[], list[Path]], Callable[[Path, Sequence[Path]], None]]] = []
        self.owners: list[dict[str, str]] = []  # Where the user can choose such folders.

    def offer(
        self,
        owner: dict[str, str],
        folders: Callable[[], list[Path]],
        added: Callable[[Path, Sequence[Path]], None],
    ) -> None:
        """Share folders. ``added`` is told about every new file."""
        self._offers.append((folders, added))
        self.owners.append(owner)

    def all(self) -> list[SharedFolder]:
        paths = dict.fromkeys(path for folders, _added in self._offers for path in folders())
        return [SharedFolder(**self._picker.describe(path), path=path) for path in paths]

    def find(self, folder_id: str) -> SharedFolder:
        for folder in self.all():
            if folder.id == folder_id:
                return folder
        raise Problem("This folder is not available any more. Please choose it again.")

    def added(self, folder: SharedFolder, files: Sequence[Path]) -> None:
        for folders, added in self._offers:
            if folder.path in folders():
                added(folder.path, files)
