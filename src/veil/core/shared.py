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


@dataclass(frozen=True)
class _Offer:
    owner: dict[str, str]
    folders: Callable[[], list[Path]]
    added: Callable[[Path, Sequence[Path]], None]


class SharedFolders:
    def __init__(self, picker: FolderPicker) -> None:
        self._picker = picker
        self._offers: list[_Offer] = []

    def offer(
        self,
        owner: dict[str, str],
        folders: Callable[[], list[Path]],
        added: Callable[[Path, Sequence[Path]], None],
    ) -> None:
        """Share folders. ``added`` is told about every new file."""
        self._offers.append(_Offer(owner, folders, added))

    def arrange(self, addon_ids: Sequence[str]) -> None:
        """Keep only the folders of these addons, in this order."""
        self._offers = [offer for name in addon_ids for offer in self._offers if offer.owner["id"] == name]

    @property
    def owners(self) -> list[dict[str, str]]:
        """Where the user can choose such folders."""
        return [offer.owner for offer in self._offers]

    def all(self) -> list[SharedFolder]:
        paths = dict.fromkeys(path for offer in self._offers for path in offer.folders())
        return [SharedFolder(**self._picker.describe(path), path=path) for path in paths]

    def find(self, folder_id: str) -> SharedFolder:
        for folder in self.all():
            if folder.id == folder_id:
                return folder
        raise Problem("This folder is not available any more. Please choose it again.")

    def added(self, folder: SharedFolder, files: Sequence[Path]) -> None:
        for offer in self._offers:
            if folder.path in offer.folders():
                offer.added(folder.path, files)
