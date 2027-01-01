# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Songs that come from web pages. Another addon loads them, and Tunes gives them their place."""

from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

from veil.addons.tunes.given import copy_free
from veil.addons.tunes.schema import MAX_NAME
from veil.core.contract import Addon
from veil.core.errors import Problem
from veil.core.filing import has_room
from veil.core.finding import plain
from veil.core.i18n import N, t
from veil.core.media_types import kind_of
from veil.core.routes import Call, Reply, Route
from veil.core.sounds import KeptSound, SoundFacts, SoundPlace
from veil.core.zipping import safe_name
from veil.security.paths import folder_inside

if TYPE_CHECKING:
    from veil.addons.tunes.library import Library
    from veil.addons.tunes.playlists import Playlists

NO_PLACE = N("This folder is not available any more. Please choose it again.")
MAX_BODY = 1_000_000  # A whole list with its addresses.
MAX_PARTS = 5
LONGEST = 180  # Bytes of one folder or file name. A Japanese letter takes three.
FORMATS = {"M4A": "m4a", "Opus": "opus", "MP3": "mp3"}
OWN = "My own pattern"
# The pattern for songs of an album, and the one for all others.
PATTERNS = {
    "Artist / Album / 01 - Title": ("{artist}/{album}/{track} - {title}", "Singles/{artist} - {title}"),
    "Album / 01 - Title": ("{album}/{track} - {title}", "{artist} - {title}"),
    "Artist / Title": ("{artist}/{title}", "{artist}/{title}"),
    "Artist - Title": ("{artist} - {title}", "{artist} - {title}"),
}
_WORD = re.compile(r"\{(artist|album|track|title|year)\}")
_LOOSE = re.compile(r"^[\s\-–—_.]+|[\s\-–—_]+$")


def _short(text: str) -> str:
    return text.encode("utf-8", "replace")[:LONGEST].decode("utf-8", "ignore").strip()


def file_place(pattern: str, facts: SoundFacts) -> list[str]:
    """Return the folders and the name of a song, without its ending. What a song does not say leaves no gap."""
    words = {
        "artist": facts.album_artist or facts.artist, "album": facts.album, "title": facts.title,
        "track": f"{facts.track:02}" if facts.track else "", "year": str(facts.year or ""),
    }  # fmt: skip
    parts = []
    for part in pattern.split("/")[:MAX_PARTS]:
        # A slash in a name, as in "AC/DC", does not make a folder.
        text = _WORD.sub(lambda found: words[found[1]].replace("/", "_").replace("\\", "_"), part)
        text = _short(_LOOSE.sub("", text))
        if text:
            parts.append(safe_name(text, "Unknown").lstrip(".") or "Unknown")
    last = _short(_LOOSE.sub("", facts.title)) or "Song"
    return parts if parts and "{title}" in pattern.split("/")[:MAX_PARTS][-1] else [*parts, safe_name(last, "Song")]  # fmt: skip


class TakesSongs(Addon):
    """The part of Tunes that other addons and the page ask."""

    if TYPE_CHECKING:
        library: Library
        playlists: Playlists

    @property
    def import_routes(self) -> Sequence[Route]:
        return (
            Route("GET", "import", self.show_import),
            Route("POST", "import/look", self.look_for_songs),
            Route("POST", "import/start", self.import_songs, MAX_BODY),
        )

    # --- What the page asks ---

    def show_import(self, call: Call) -> Reply:
        return {"loader": self.context.sounds.loader(), **self.sound_library()}

    def look_for_songs(self, call: Call) -> Reply:
        return {"job": self.context.sounds.look(call.text("url", 2000))}

    def import_songs(self, call: Call) -> Reply:
        """Order songs in the format that this person wants in the library."""
        settings = self.context.settings
        place = SoundPlace.read({**call.data, "library": self.id})
        order = {
            **{name: call.data.get(name) for name in ("url", "title", "by", "items")}, "album": call.data.get("album") is True,
            "sound": FORMATS.get(str(settings.get("import_format")), "m4a"), "square": settings.get("import_square") is not False,
            "library": place.public(),
        }  # fmt: skip
        return {"job": self.context.sounds.load(order)}

    # --- For whoever loads songs ---

    def sound_library(self) -> dict[str, Any]:
        return {
            "folders": [
                self.context.describe_folder(path) for path in self.context.folders_to_fill("folders")
            ],
            "playlists": [{"id": one["id"], "name": one["name"]} for one in self.playlists.all()],
        }

    def _folder(self, folder_id: str) -> Path:
        for path in self.context.folders_to_fill("folders"):
            if not folder_id or self.context.describe_folder(path)["id"] == folder_id:
                return path
        raise Problem(NO_PLACE)

    def check_sound_place(self, place: SoundPlace) -> None:
        self._folder(place.folder)
        if place.playlist:
            self.playlists.row(place.playlist)
        if len(place.new_playlist) > MAX_NAME:
            raise Problem("Give the playlist a shorter name.")

    def _pattern(self, facts: SoundFacts) -> str:
        chosen = str(self.context.settings.get("import_places"))
        own = str(self.context.settings.get("import_pattern") or "").strip().replace("\\", "/")
        if chosen == OWN and "{title}" in own:
            return own
        album, single = PATTERNS.get(chosen) or next(iter(PATTERNS.values()))
        return album if facts.album else single

    def _have(self, facts: SoundFacts, seconds: float) -> int | None:
        """The number of the same song, if it is in the library already."""
        if not facts.artist or not seconds:
            return None
        same = self.library.known().get(plain(f"{facts.artist}\n{facts.title}"), [])
        return next((number for number, lasts in same if abs(lasts - seconds) < 2), None)

    def keep_sound(self, path: Path, facts: SoundFacts, place: SoundPlace) -> KeptSound:
        if kind_of(path.name) != "audio":
            raise Problem(t("{name} does not take files of this kind.", name=self.name))
        root = self._folder(place.folder)
        song = self._have(facts, float(self.library.seconds_of(path)))
        known = song is not None
        *folders, name = file_place(self._pattern(facts), facts)
        name = f"{name}{path.suffix}"
        if song is None:
            if not has_room(root, path.stat().st_size):
                raise Problem("The computer with Veil does not have enough free disk space.", status=507)
            target: Path | None = root
            try:
                for folder in folders:
                    target = folder_inside(target, folder) if target else None
            except OSError:
                target = None
            if target is None:
                raise Problem(t("Veil cannot write into “{name}”. Choose another folder.", name=self.context.folder_name(root)))  # fmt: skip
            name = copy_free(target, name, path)
            self.files_added(root, [target / name])
            song = self.library.number_of(root, target / name)
        if song and (place.playlist or place.new_playlist):
            place = place.into(place.playlist or self.playlists.save(0, place.new_playlist))
            self.playlists.add(place.playlist, [song])
            self.context.tell_pages()
        return KeptSound(name, str(song or ""), place, known)
