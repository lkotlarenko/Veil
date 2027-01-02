# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Folders that an addon shares, so that others can put files there without knowing it."""

from __future__ import annotations

import shutil
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from veil.core.errors import Problem
from veil.core.filing import clean_up, has_room, save_free
from veil.core.i18n import t
from veil.core.picker import FolderPicker
from veil.core.zipping import safe_name
from veil.security.paths import folder_inside

MAX_AT_ONCE = 100 * 1000**2  # Larger files are copied by a job, see core/media/work.py.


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
    shows: bool = True  # Whether new files can be seen in the addon, as in the Gallery.
    kinds: Sequence[str] = ()  # What the addon shows.
    place: Callable[[Path, Path], str] = lambda folder, file: (
        ""
    )  # The page of the addon that shows this file.


class SharedFolders:
    def __init__(self, picker: FolderPicker, main: Callable[[], Path | None] = lambda: None) -> None:
        """``main`` is where new files go if somebody chose nothing else."""
        self._picker = picker
        self.main = main
        self._offers: list[_Offer] = []

    def offer(
        self,
        owner: dict[str, str],
        folders: Callable[[], list[Path]],
        added: Callable[[Path, Sequence[Path]], None],
        shows: bool = True,
        kinds: Sequence[str] = (),
        place: Callable[[Path, Path], str] = lambda folder, file: "",
    ) -> None:
        """Share folders. ``added`` is told about every new file. ``shows`` says whether they can be seen there."""
        self._offers.append(_Offer(owner, folders, added, shows, kinds, place))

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

    def is_main(self, path: Path) -> bool:
        return path == self.main()

    def shown_in(self, folder: SharedFolder) -> dict[str, str] | None:
        """The addon in which new files of this folder can be seen."""
        return next(
            (offer.owner for offer in self._offers if offer.shows and folder.path in offer.folders()), None
        )

    def _shows(self, folder: Path, kind: str) -> _Offer | None:
        """The addon in which a file of this kind can be seen. One that only shows a few kinds knows more about them."""
        found = [offer for offer in self._offers if offer.shows and kind in offer.kinds and folder in offer.folders()]  # fmt: skip
        return min(found, key=lambda offer: len(offer.kinds), default=None)

    def shows(self, folder: Path, kind: str) -> dict[str, str] | None:
        offer = self._shows(folder, kind)
        return offer.owner if offer else None

    def place_of(self, folder: Path, file: Path, kind: str) -> tuple[str, str] | None:
        """The addon that shows a file of a shared folder, and the page for it there, which can be its first one."""
        offer = self._shows(folder, kind)
        return (offer.owner["id"], offer.place(folder, file)) if offer else None

    def made_for(self, folder: SharedFolder) -> list[str]:
        """The only kinds of files that the addon of this folder shows, such as songs. Empty if it shows many."""
        kinds = next(
            (offer.kinds for offer in self._offers if offer.shows and folder.path in offer.folders()), ()
        )
        return list(kinds) if len(kinds) == 1 else []

    def find(self, folder_id: str, place: str = "") -> SharedFolder:
        """Folders get new ids with every start of Veil. A job that goes on after one also knows the ``place``."""
        for folder in self.all():
            if folder.id == folder_id or (place and str(folder.path) == place):
                return folder
        raise Problem("This folder is not available any more. Please choose it again.")

    def save(self, folder_id: str, inside: str, name: str, path: Path) -> str:
        """Copy a small file into a folder that Veil makes in a shared one, and return the name it got."""
        folder, size = self.find(folder_id), path.stat().st_size
        if size > MAX_AT_ONCE:
            raise Problem("This file is too large to be saved this way.", status=413)
        try:
            target = folder_inside(folder.path, inside)
        except OSError:
            target = None
        if target is None:
            raise Problem(t("Veil cannot write into “{name}”. Choose another folder.", name=folder.name))
        if not has_room(target, size):
            raise Problem("There is not enough free disk space.", status=507)
        clean_up(target)
        with path.open("rb") as source:
            name = save_free(
                target,
                safe_name(name, "file").lstrip(".- ") or "file",
                lambda out: shutil.copyfileobj(source, out),
            )
        self.added(folder, [target / name])
        return name

    def added(self, folder: SharedFolder, files: Sequence[Path]) -> None:
        for offer in self._offers:
            if folder.path in offer.folders():
                offer.added(folder.path, files)
