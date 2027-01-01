# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Works out what a song is called. Websites often only know the title of a video and who uploaded it."""

from __future__ import annotations

import re
from collections.abc import Mapping

from veil.core.sounds import SoundFacts

# What people add to the title of a video, and nobody wants in the title of a song. "(Live)" and "(Remix)" belong to it.
_ADDED = r"(?:official|offizielles?|oficial|lyrics?|letra|audio|video|visuali[sz]er|music|clip|videoclip|clipe|mv|m/v|hd|hq|4k|full|version|with)"
_NOISE = re.compile(
    rf"\s*[\(\[]\s*(?!(?:full\s+version|version|music|full|clip)\s*[\)\]]){_ADDED}(?:[\s/|-]+{_ADDED})*\s*[\)\]]",
    re.IGNORECASE,
)
_BETWEEN = re.compile(r"\s+[-–—]\s+")
_ALBUM = re.compile(r"^album\s+[-–—]\s+", re.IGNORECASE)


def clean_title(title: str) -> str:
    return " ".join(_NOISE.sub("", title).split()).strip(" -–—|") or title


def _number(value: str, most: int) -> int:
    return int(value) if value.isascii() and value.isdigit() and len(value) < 6 and int(value) <= most else 0


def read_facts(
    details: Mapping[str, str], title: str, *, album: str = "", by: str = "", track: int = 0
) -> SoundFacts:
    """Return the names of a song. ``album`` is set if somebody says that a whole list is one, with the ``track`` in it."""
    name, artist = clean_title(details.get("title") or title), details.get("artist", "")
    parts = _BETWEEN.split(name, maxsplit=1)
    if len(parts) == 2 and all(parts):
        # An uploader is rarely the artist. The title knows it better.
        if details.get("guessed") or not artist:
            artist, name = parts
        elif parts[0].casefold() == artist.casefold():
            name = parts[1]
    album_artist = details.get("album_artist", "")
    if album:
        album_artist = album_artist or by.removesuffix(" - Topic").strip() or artist
    return SoundFacts(
        title=name.strip(), artist=artist.strip(), album=_ALBUM.sub("", album) or details.get("album", ""),
        album_artist=album_artist, genre=details.get("genre", ""), track=_number(details.get("track", ""), 9999) or track,
        disc=_number(details.get("disc", ""), 99), year=_number(details.get("date", ""), 9999),
    )  # fmt: skip


def tags_of(facts: SoundFacts) -> dict[str, str]:
    """The same for FFmpeg."""
    found = {
        "title": facts.title, "artist": facts.artist, "album": facts.album, "album_artist": facts.album_artist, "genre": facts.genre,
        "track": str(facts.track or ""), "disc": str(facts.disc or ""), "date": str(facts.year or ""),
    }  # fmt: skip
    return {name: value for name, value in found.items() if value}
