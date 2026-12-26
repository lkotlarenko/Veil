# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Reads what music files say about themselves, in a separate process. See core/workers.py for the protocol.

A file can be broken or made to attack whatever opens it. Nothing here writes, and every text and picture has a limit.
"""

from __future__ import annotations

import io
import json
import re
import sys
from collections.abc import Callable, Iterable
from pathlib import Path, PurePath
from typing import Any, BinaryIO

# This file is started alone, without anything of Veil. Let it find the rest of the source.
sys.path.append(str(Path(__file__).resolve().parents[3]))

from mutagen import MutagenError
from mutagen.aac import AAC
from mutagen.flac import FLAC, Picture
from mutagen.id3 import ID3
from mutagen.mp3 import MP3
from mutagen.mp4 import MP4
from mutagen.oggflac import OggFLAC
from mutagen.oggopus import OggOpus
from mutagen.oggvorbis import OggVorbis
from mutagen.wave import WAVE

from veil.core.media.picture_worker import Refused, open_plain, serve, shrink

READERS: dict[str, tuple[Callable[..., Any], ...]] = {
    ".mp3": (MP3,), ".m4a": (MP4,), ".aac": (AAC, MP4), ".flac": (FLAC,), ".wav": (WAVE,),
    ".ogg": (OggVorbis, OggOpus, OggFLAC), ".opus": (OggOpus, OggVorbis),
}  # fmt: skip
MAX_TEXT = 300
MAX_LYRICS = 200_000
MAX_LINES = 5000
MAX_PICTURE = 32 * 1024**2
MAX_CHAPTERS = 500
FRONT = 3  # What the makers of tags call the front of an album.
# The same thing has another name in every kind of file.
NAMES = {
    "title": ("TIT2", "title", "\xa9nam"),
    "artist": ("TPE1", "artist", "\xa9ART"),
    "album": ("TALB", "album", "\xa9alb"),
    "album_artist": ("TPE2", "albumartist", "album artist", "aART"),
    "genre": ("TCON", "genre", "\xa9gen"),
    "year": ("TDRC", "TYER", "TDOR", "date", "year", "originaldate", "\xa9day"),
    "track": ("TRCK", "tracknumber", "trkn"),
    "disc": ("TPOS", "discnumber", "disk"),
}


def _tags(file: Any) -> Any:
    """The tags of a file. AAC has its own only in front of the sound, which mutagen does not look at."""
    return file.tags if file.tags is not None else {}


def _frames(tags: Any, name: str) -> list[Any]:
    return list(tags.getall(name))


def _values(tags: Any, names: Iterable[str]) -> list[Any]:
    """Return the first of these fields that has something."""
    for name in names:
        try:
            found = tags.get(name) if not isinstance(tags, ID3) else _frames(tags, name)
        except (KeyError, ValueError):
            continue
        if isinstance(tags, ID3):
            # Genres can be numbers there, and only this property knows their names.
            found = [text for frame in found for text in (frame.genres if name == "TCON" else frame.text)]
        if found:
            return list(found) if isinstance(found, (list, tuple)) else [found]
    return []


def _text(tags: Any, names: Iterable[str]) -> str:
    parts = dict.fromkeys(
        " ".join(str(value).replace("\0", " ").split()) for value in _values(tags, names)[:5]
    )
    return "; ".join(part for part in parts if part)[:MAX_TEXT].encode("utf-8", "replace").decode()


def _number(tags: Any, names: Iterable[str]) -> int:
    """Return a number such as 3 of "3/12"."""
    values = _values(tags, names)
    first = (
        values[0][0] if values and isinstance(values[0], tuple) and values[0] else values[0] if values else ""
    )
    found = re.match(r"\s*(\d{1,4})", str(first))
    return int(found[1]) if found else 0


def _open(path: str, file: BinaryIO) -> Any:
    for reader in READERS.get(PurePath(path).suffix.lower(), ()):
        file.seek(0)
        try:
            return reader(file)
        except (MutagenError, EOFError, ValueError, IndexError, KeyError):
            continue
    raise Refused("broken")


def _pictures(file: Any) -> Iterable[tuple[int, bytes]]:
    """All pictures of a file, with what they show."""
    tags = _tags(file)
    if isinstance(tags, ID3):
        yield from ((int(frame.type), frame.data) for frame in _frames(tags, "APIC"))
    elif isinstance(file, MP4):
        yield from ((FRONT, bytes(data)) for data in tags.get("covr", []))
    else:
        yield from ((int(one.type), one.data) for one in getattr(file, "pictures", []))
        for text in tags.get("metadata_block_picture", [])[:10]:
            import base64

            read_picture: Any = Picture
            one = read_picture(base64.b64decode(text))
            yield int(one.type), one.data


def read(path: str, file: Any) -> dict[str, Any]:
    tags = _tags(file)
    found: dict[str, Any] = {
        name: _text(tags, NAMES[name]) for name in ("title", "artist", "album", "album_artist", "genre")
    }
    seconds = float(getattr(file.info, "length", 0) or 0)
    return {
        **found, "year": _number(tags, NAMES["year"]), "track": _number(tags, NAMES["track"]), "disc": _number(tags, NAMES["disc"]),
        "seconds": round(seconds, 3) if 0 < seconds < 10**7 else 0, "cover": next((True for _, data in _pictures(file) if data), False),
    }  # fmt: skip


def cover(file: Any, edge: int) -> bytes:
    pictures = [(kind != FRONT, data) for kind, data in _pictures(file) if data and len(data) <= MAX_PICTURE]
    if not pictures:
        raise Refused("missing")
    return shrink(io.BytesIO(min(pictures, key=lambda one: one[0])[1]), edge, True)


def lyrics(file: Any) -> dict[str, Any]:
    """Return the words of a song. ``lines`` have their time in milliseconds, if the file knows it."""
    tags = _tags(file)
    if isinstance(tags, ID3):
        for frame in _frames(tags, "SYLT"):
            if frame.format == 2 and frame.type in {0, 1, 2}:  # Milliseconds, and words of the song.
                lines = [[int(at), str(text).strip()[:MAX_TEXT]] for text, at in frame.text[:MAX_LINES]]
                return {"lines": lines, "text": ""}
        text = "\n".join(frame.text for frame in _frames(tags, "USLT")[:1])
    else:
        names = (
            ("\xa9lyr",)
            if isinstance(file, MP4)
            else ("syncedlyrics", "lyrics", "unsyncedlyrics", "unsynced lyrics")
        )
        text = str(next(iter(_values(tags, names)), ""))
    return {"lines": [], "text": text[:MAX_LYRICS].encode("utf-8", "replace").decode()}


def chapters(file: Any) -> list[dict[str, Any]]:
    """Return where the parts of a long recording begin."""
    tags = _tags(file)
    found = []
    if isinstance(tags, ID3):
        for frame in _frames(tags, "CHAP")[:MAX_CHAPTERS]:
            names = [str(name) for sub in frame.sub_frames.getall("TIT2") for name in sub.text]
            found.append(
                {"at": frame.start_time / 1000, "title": " ".join(" ".join(names).split())[:MAX_TEXT]}
            )
    elif isinstance(file, MP4) and file.chapters:
        found = [
            {"at": float(one.start), "title": str(one.title)[:MAX_TEXT]}
            for one in list(file.chapters)[:MAX_CHAPTERS]
        ]
    return sorted((one for one in found if one["at"] < 10**7), key=lambda one: one["at"])


def do(task: dict[str, Any]) -> bytes:
    path = str(task["path"])
    with open_plain(path) as plain:
        if task["do"] == "shrink":  # A picture next to the music, or one of a podcast.
            return shrink(plain, int(task["edge"]), True)
        file = _open(path, plain)
        if task["do"] == "cover":
            return cover(file, int(task["edge"]))
        answers: dict[str, Callable[[], Any]] = {
            "read": lambda: read(path, file), "lyrics": lambda: lyrics(file), "chapters": lambda: chapters(file)
        }  # fmt: skip
        return json.dumps(answers[task["do"]]()).encode()


if __name__ == "__main__":
    serve(do)
