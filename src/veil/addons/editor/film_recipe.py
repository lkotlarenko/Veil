# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What an edited video is made of: parts of files, one after another, as a small piece of JSON.

Cutting, splitting and joining are all the same: a list of parts, each with a beginning and an end.
FFmpeg only ever sees numbers that were checked here, never a text from outside.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from veil.addons.editor.recipe import PLAIN, check_part, number_between, wrong_edits
from veil.addons.editor.shape import frame, upright_size
from veil.addons.editor.sound_recipe import Look, clean_look
from veil.core.errors import Problem
from veil.core.i18n import t
from veil.core.media.metadata import Details, clean_fields

MAX_PARTS = 100
SHORTEST = 0.1  # Seconds.
LONGEST = 24 * 3600.0
SLOWEST, FASTEST = 0.25, 4.0
LOUDEST = 200
MAX_RATE = 60.0
SIDES = (0, 2160, 1080, 720, 480)  # The shorter side of the result. 0 keeps the size.
FILMS = {"mp4": "MP4", "webm": "WebM"}
SOUNDS = {"mp3": "MP3", "m4a": "M4A", "opus": "Opus", "wav": "WAV"}
_SHAPE = ("turn", "mirror", "crop", "ratio")
_PART = {"ref", "from", "to", "speed", "volume", *_SHAPE}


@dataclass(frozen=True)
class Part:
    """A part of a file, and what is done to it."""

    ref: str
    start: float
    end: float
    speed: float
    volume: int  # Per cent. 0 is silent.
    shape: Mapping[str, Any]

    @property
    def length(self) -> float:
        """How long it takes in the result."""
        return (self.end - self.start) / self.speed

    @property
    def plain(self) -> bool:
        """Whether the pictures stay exactly as they are."""
        return self.speed == 1 and all(self.shape[key] == PLAIN[key] for key in _SHAPE)

    def size(self, width: int, height: int) -> tuple[int, int, int, int]:
        """Return the used part of the turned picture: left, top, width and height, as H.264 needs them."""
        across, down = upright_size(width, height, dict(self.shape))
        left, top, part_width, part_height = frame(across, down, dict(self.shape))
        size = (max(2, int(part_width) // 2 * 2), max(2, int(part_height) // 2 * 2))
        return min(max(0, round(left)), across - size[0]), min(max(0, round(top)), down - size[1]), *size


@dataclass(frozen=True)
class Film:
    parts: tuple[Part, ...]
    form: str  # One of FILMS or SOUNDS.
    side: int
    together: bool  # One file, or one for each part.
    quick: bool  # Move the cuts a little, so that nothing is encoded again.
    look: Look = field(default_factory=Look)  # What is done to the sound of the whole film.
    details: Details = field(default_factory=Details)

    @property
    def length(self) -> float:
        return sum(part.length for part in self.parts)


def _part(data: object) -> Part:
    if not isinstance(data, Mapping) or set(data) - _PART or not isinstance(data.get("ref"), str):
        raise wrong_edits()
    start = number_between(data.get("from"), 0, LONGEST)
    end = number_between(data.get("to"), 0, LONGEST)
    if end - start < SHORTEST - 1e-6:
        raise Problem("One of the parts is too short. Make it longer or delete it.")
    shape = {key: check_part(key, data[key]) if key in data else PLAIN[key] for key in _SHAPE}
    return Part(
        ref=data["ref"][:200], start=round(start, 4), end=round(end, 4),
        speed=round(number_between(data.get("speed", 1), SLOWEST, FASTEST), 3),
        volume=round(number_between(data.get("volume", 100), 0, LOUDEST)),
        shape={**PLAIN, **shape},
    )  # fmt: skip


def _film_look(data: object) -> Look:
    """The same as in the sound editor, except for what each part decides or what would change the length."""
    look = clean_look(data)
    if look.speed != 1 or look.tape or look.mono:
        raise wrong_edits()
    return look


def clean_film(data: Mapping[str, Any]) -> Film:
    """Check a film from outside. Anything unknown is refused."""
    parts, form, side = data.get("parts"), data.get("format"), data.get("side", 0)
    if not isinstance(parts, list) or not parts:
        raise Problem("There is nothing left to export. Undo brings the parts back.")
    if len(parts) > MAX_PARTS:
        raise Problem(t("A video can have up to {most} parts.", most=MAX_PARTS))
    if not isinstance(form, str) or form not in {*FILMS, *SOUNDS}:
        raise Problem("Choose a format.")
    if isinstance(side, bool) or side not in SIDES:
        raise Problem("Choose a size.")
    return Film(
        parts=tuple(_part(part) for part in parts), form=form, side=int(side),
        together=data.get("together") is not False, quick=data.get("quick") is True,
        look=_film_look(data.get("look", {})),
        details=Details(data.get("details") is True, clean_fields(data.get("tags", {}))),
    )  # fmt: skip
