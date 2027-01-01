# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Brings addons together that load sound from web pages, and those that keep a library of it. Neither knows the other one."""

from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any, Protocol

from veil.core.errors import Problem

MAX_ID = 64
MAX_NEW = 120
MAX_NUMBER = 2**53


@dataclass(frozen=True)
class SoundFacts:
    """What a song says about itself."""

    title: str
    artist: str = ""
    album: str = ""
    album_artist: str = ""
    genre: str = ""
    track: int = 0
    disc: int = 0
    year: int = 0


@dataclass(frozen=True)
class SoundPlace:
    """Where somebody wants to have a song: in which library, and there in which folder and playlist."""

    library: str
    folder: str = ""
    playlist: int = 0
    new_playlist: str = ""

    @classmethod
    def read(cls, data: object) -> SoundPlace:
        """Check what a page sent. The library still has to look whether all of this exists."""
        found = data if isinstance(data, dict) else {}
        library, folder = found.get("library"), found.get("folder") or ""
        playlist, name = found.get("playlist") or 0, found.get("new_playlist") or ""
        good = (
            isinstance(library, str) and 0 < len(library) <= MAX_ID and isinstance(folder, str) and len(folder) <= MAX_ID
            and type(playlist) is int and 0 <= playlist < MAX_NUMBER and isinstance(name, str)
        )  # fmt: skip
        if not good or len(name) > MAX_NEW:
            raise Problem("Choose where the songs should go.")
        return cls(str(library), folder, playlist, "" if playlist else " ".join(name.split()))

    def public(self) -> dict[str, Any]:
        return asdict(self)

    def into(self, playlist: int) -> SoundPlace:
        """The same place, once its new playlist exists."""
        return replace(self, playlist=playlist, new_playlist="")


@dataclass(frozen=True)
class KeptSound:
    name: str
    item: str  # The id of the song among the files of its library.
    place: SoundPlace
    known: bool = False  # It was there already, so nothing was saved.


class SoundLibrary(Protocol):
    def sound_library(self) -> dict[str, Any]: ...

    def check_sound_place(self, place: SoundPlace) -> None: ...

    def keep_sound(self, path: Path, facts: SoundFacts, place: SoundPlace) -> KeptSound: ...


class SoundLoader(Protocol):
    def sound_loader(self) -> dict[str, Any]: ...

    def look_for_sounds(self, url: str) -> dict[str, Any]: ...

    def load_sounds(self, order: Mapping[str, Any]) -> dict[str, Any]: ...


class Sounds:
    """There is one for each person."""

    def __init__(self) -> None:
        self._libraries: dict[str, tuple[str, SoundLibrary]] = {}
        self._loaders: dict[str, tuple[str, SoundLoader]] = {}

    def take_library(self, addon_id: str, name: str, library: SoundLibrary) -> None:
        self._libraries = {**self._libraries, addon_id: (name, library)}

    def take_loader(self, addon_id: str, name: str, loader: SoundLoader) -> None:
        self._loaders = {**self._loaders, addon_id: (name, loader)}

    def arrange(self, addon_ids: Collection[str]) -> None:
        self._libraries = {name: self._libraries[name] for name in addon_ids if name in self._libraries}
        self._loaders = {name: self._loaders[name] for name in addon_ids if name in self._loaders}

    # --- For whoever loads ---

    def libraries(self) -> list[dict[str, Any]]:
        """The libraries that can take songs now, with their ``folders`` and ``playlists``."""
        found = [
            {"id": addon_id, "name": name, **library.sound_library()}
            for addon_id, (name, library) in self._libraries.items()
        ]
        return [one for one in found if one["folders"]]

    def check(self, place: SoundPlace) -> None:
        """Refuse a place that does not exist before anything is loaded."""
        self._library(place).check_sound_place(place)

    def keep(self, path: Path, facts: SoundFacts, place: SoundPlace) -> KeptSound:
        """Put a copy of a finished song into a library, which shows it at once."""
        return self._library(place).keep_sound(path, facts, place)

    def _library(self, place: SoundPlace) -> SoundLibrary:
        found = self._libraries.get(place.library)
        if found is None:
            raise Problem("Choose where the songs should go.")
        return found[1]

    # --- For a library ---

    def loader(self) -> dict[str, Any] | None:
        """Who loads songs, and whether it is ``ready``. Nothing if no addon for that is switched on."""
        for addon_id, (name, loader) in self._loaders.items():
            return {"id": addon_id, "name": name, **loader.sound_loader()}
        return None

    def look(self, url: str) -> dict[str, Any]:
        return self._loader().look_for_sounds(url)

    def load(self, order: Mapping[str, Any]) -> dict[str, Any]:
        """Start loading. The order has the ``url``, ``items``, ``sound``, ``square``, ``album`` and ``library`` of the person."""
        return self._loader().load_sounds(order)

    def _loader(self) -> SoundLoader:
        for _name, loader in self._loaders.values():
            return loader
        raise Problem("Switch on an addon that saves sound from web pages first.")
