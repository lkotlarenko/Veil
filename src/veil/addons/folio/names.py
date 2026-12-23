# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Finds out from the name of a file which part of which series it is."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import PurePosixPath

from veil.core.naming import natural

_NOTES = re.compile(r"\([^()]*\)|\[[^\[\]]*\]|\{[^{}]*\}")
_NUMBER = r"[ ._-]{0,3}(\d{1,5}(?:\.\d{1,3})?)(?![\w])"
_VOLUME = re.compile(rf"(?<!\w)(?:volume|vol|v|band|bd|tome|tomo|season|staffel){_NUMBER}", re.IGNORECASE)
_CHAPTER = re.compile(
    rf"(?<!\w)(?:chapter|chap|ch|c|episode|ep|e|issue|kapitel|kap|capitulo|cap|chapitre|part|teil|no|nr|#){_NUMBER}",
    re.IGNORECASE,
)
_PLAIN = re.compile(r"(?<![\w.])(\d{1,5}(?:\.\d{1,3})?)(?![\w])")
PICTURES = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif", ".bmp", ".heic", ".heif"}
_EDGES = " \t-–—_.,:;~#+"


@dataclass(frozen=True)
class Name:
    """What a name says. ``series`` is empty if it only consists of numbers."""

    series: str
    volume: float | None
    number: float | None
    title: str


def is_picture(name: str) -> bool:
    """Tell whether a file can be a page. Hidden files and leftovers of macOS are none."""
    path = PurePosixPath(name)
    return path.suffix.lower() in PICTURES and not any(
        part.startswith((".", "__MACOSX")) for part in path.parts
    )


def _tidy(text: str) -> str:
    return " ".join(text.replace("_", " ").split()).strip(_EDGES)


def parse(stem: str) -> Name:
    text = _NOTES.sub(" ", stem[:300]).replace("_", " ")
    volume, chapter = _VOLUME.search(text), _CHAPTER.search(text)
    if chapter is None:
        rest = (
            text if volume is None else text[: volume.start()] + " " * len(volume[0]) + text[volume.end() :]
        )
        numbers = list(_PLAIN.finditer(rest))
        # "Series 12" counts, but the number in "Series v03" was already used.
        chapter = numbers[-1] if numbers and (volume is None or numbers[-1].start() > volume.end()) else None
    found = [match for match in (volume, chapter) if match]
    if not found:
        name = _tidy(text) or _tidy(stem) or stem
        return Name(name, None, None, name)
    return Name(
        _tidy(text[: min(match.start() for match in found)]),
        float(volume[1]) if volume else None,
        float(chapter[1]) if chapter else None,
        _tidy(text[max(match.end() for match in found) :]),
    )


def reading_order(chapters: Sequence[tuple[float | None, float | None, str]]) -> list[int]:
    """Return the positions of (volume, number, name) in the order for reading.

    Numbers count, as long as every chapter has one. If each volume starts again with 1, its volume
    comes first. Otherwise the names decide.
    """
    numbers = [number for _, number, _ in chapters]
    volumes = [volume for volume, _, _ in chapters]
    names = [natural(name) for _, _, name in chapters]
    positions = range(len(chapters))
    if None not in numbers:
        if len(set(numbers)) < len(numbers) and None not in volumes:
            return sorted(positions, key=lambda at: (volumes[at] or 0, numbers[at] or 0, names[at]))
        return sorted(positions, key=lambda at: (numbers[at] or 0, volumes[at] or 0, names[at]))
    if None not in volumes:
        return sorted(positions, key=lambda at: (volumes[at] or 0, numbers[at] or 0, names[at]))
    return sorted(positions, key=lambda at: names[at])
