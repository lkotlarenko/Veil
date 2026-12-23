# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What an edited sound is made of: parts of files, one after another, and what is done to all of them.

FFmpeg only ever sees numbers that were checked here. The only texts are the tags. Each of them follows
its own name in one argument, so that it cannot become an option or a filter.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from veil.addons.editor.recipe import number_between, wrong_edits
from veil.core.errors import Problem

MAX_CUTS = 500  # A long talk without its pauses has many parts.
SHORTEST = 0.05  # Seconds.
LONGEST = 24 * 3600.0
FORMATS = {"mp3": "MP3", "m4a": "M4A", "opus": "Opus", "flac": "FLAC", "wav": "WAV"}
BANDS = (60, 150, 400, 1000, 2400, 6000, 10000, 15000)  # The same as in sound-look.js.
LOUDNESS = {"off": 0.0, "voice": -16.0, "music": -14.0, "broadcast": -23.0}  # In LUFS.
HUM = (0, 50, 60)  # The mains of Europe and of America, for example.
TAGS = ("title", "artist", "album")
MAX_TAG = 200
_LOOK = {
    "noise",
    "hum",
    "low",
    "high",
    "gain",
    "loudness",
    "bands",
    "speed",
    "tape",
    "mono",
    "fade_in",
    "fade_out",
}


@dataclass(frozen=True)
class Piece:
    ref: str
    start: float
    end: float

    @property
    def length(self) -> float:
        return self.end - self.start


@dataclass(frozen=True)
class Look:
    """What is done to the whole sound. Everything is off at first."""

    noise: int = 0  # Per cent.
    hum: int = 0  # In Hertz, or 0.
    low: int = 0  # Everything below is taken away, in Hertz. 0 leaves it.
    high: int = 0  # Everything above.
    gain: float = 0.0  # In decibels.
    loudness: str = "off"
    bands: tuple[float, ...] = (0.0,) * len(BANDS)
    speed: float = 1.0
    tape: bool = False  # Voices get higher when it is faster, as with a tape.
    mono: bool = False
    fade_in: float = 0.0
    fade_out: float = 0.0


@dataclass(frozen=True)
class Song:
    pieces: tuple[Piece, ...]
    look: Look
    form: str
    together: bool
    keep_tags: bool  # Those of the first file that are not named in ``tags``.
    tags: Mapping[str, str] = field(default_factory=dict)

    @property
    def length(self) -> float:
        return sum(piece.length for piece in self.pieces) / self.look.speed


def _piece(data: object) -> Piece:
    if (
        not isinstance(data, Mapping)
        or set(data) - {"ref", "from", "to"}
        or not isinstance(data.get("ref"), str)
    ):
        raise wrong_edits()
    start = round(number_between(data.get("from"), 0, LONGEST), 4)
    end = round(number_between(data.get("to"), 0, LONGEST), 4)
    if end - start < SHORTEST - 1e-6:
        raise Problem("One of the parts is too short. Make it longer or delete it.")
    return Piece(data["ref"][:200], start, end)


def _switch(value: object) -> bool:
    if not isinstance(value, bool):
        raise wrong_edits()
    return value


def clean_look(data: object) -> Look:
    if not isinstance(data, Mapping) or set(data) - _LOOK:
        raise wrong_edits()
    plain = Look()
    bands = data.get("bands", list(plain.bands))
    if not isinstance(bands, list) or len(bands) != len(BANDS):
        raise wrong_edits()
    loudness = data.get("loudness", "off")
    if not isinstance(loudness, str) or loudness not in LOUDNESS:
        raise wrong_edits()
    hum = data.get("hum", 0)
    if isinstance(hum, bool) or hum not in HUM:
        raise wrong_edits()
    low, high = (
        round(number_between(data.get("low", 0), 0, 1000)),
        round(number_between(data.get("high", 0), 0, 20000)),
    )
    if (low and low < 20) or (high and high < 2000):
        raise wrong_edits()
    return Look(
        noise=round(number_between(data.get("noise", 0), 0, 100)), hum=int(hum), low=low, high=high,
        gain=round(number_between(data.get("gain", 0), -30, 30), 1), loudness=loudness,
        bands=tuple(round(number_between(band, -12, 12), 1) for band in bands),
        speed=round(number_between(data.get("speed", 1), 0.25, 4), 3), tape=_switch(data.get("tape", False)),
        mono=_switch(data.get("mono", False)), fade_in=round(number_between(data.get("fade_in", 0), 0, 30), 2),
        fade_out=round(number_between(data.get("fade_out", 0), 0, 30), 2),
    )  # fmt: skip


def clean_tag(value: object) -> str:
    """One line of plain text. Control characters would only confuse players."""
    if not isinstance(value, str):
        raise wrong_edits()
    text = "".join(
        " " if unicodedata.category(sign) in {"Cc", "Cs", "Zl", "Zp"} else sign for sign in value[:2000]
    )
    text = " ".join(text.split())
    if len(text) > MAX_TAG:
        raise Problem(f"Use up to {MAX_TAG} characters for the title, the artist and the album.")
    return text


def clean_song(data: Mapping[str, Any]) -> Song:
    """Check a song from outside. Anything unknown is refused."""
    parts, form, tags = data.get("parts"), data.get("format"), data.get("tags", {})
    if not isinstance(parts, list) or not parts:
        raise Problem("There is nothing left to export. Undo brings the parts back.")
    if len(parts) > MAX_CUTS:
        raise Problem(f"A sound can have up to {MAX_CUTS} parts.")
    if not isinstance(form, str) or form not in FORMATS:
        raise Problem("Choose a format.")
    if not isinstance(tags, Mapping) or set(tags) - set(TAGS):
        raise wrong_edits()
    return Song(
        pieces=tuple(_piece(part) for part in parts), look=clean_look(data.get("look", {})), form=form,
        together=data.get("together") is not False, keep_tags=data.get("keep_tags") is True,
        tags={name: clean_tag(tags[name]) for name in TAGS if name in tags},
    )  # fmt: skip
