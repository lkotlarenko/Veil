# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Frames of moving pictures for the player of the pages.

Some browsers cannot take a moving picture apart themselves. They get a few frames below each other as one still
picture, and ask for the next ones while they play. ``ref`` is always the reference of a file that Veil offers.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from veil.core.errors import Problem
from veil.core.i18n import N
from veil.core.inputs import InputFile, InputFiles
from veil.core.media.animated import AnimatedPictures, Moving
from veil.core.media.cache import PictureCache
from veil.core.media.frame_plan import Shape

EDGES = (480, 960, 1920)  # The longer side of a frame. A page takes the one that fits its screen.
SHEET_POINTS = 4_000_000  # 16 MB in the memory of a browser.
SHEET_HEIGHT = 16_000
SHEET_FRAMES = 24
MAX_CACHE = 256 * 1024**2
GONE = N("This moving picture has changed. Please open it again.")


class Playback:
    def __init__(self, inputs: InputFiles, folder: Path) -> None:
        self._inputs = inputs
        self._pictures = AnimatedPictures(parallel=2)
        self._cache = PictureCache(folder, MAX_CACHE)

    def close(self) -> None:
        self._pictures.close()

    def look(self, ref: str) -> dict[str, Any]:
        """Return what a page has to know to play a picture, or that it does not move."""
        file = self._inputs.open(ref)
        found = self._pictures.moves(file.path, file.name) if file.kind == "image" else None
        if found is None:
            return {"moving": None}
        sheets = {}
        for edge in EDGES:
            width, height, count = _sheet(found, edge)
            sheets[str(edge)] = {"width": width, "height": height, "count": count}
        return {"moving": {**found.public(), "version": _version(file), "sheets": sheets}}

    def sheet(self, ref: str, version: str, edge: int, number: int) -> Path:
        """Return a file with some frames. The address belongs to this content for ever, so browsers may keep it."""
        file = self._inputs.open(ref)
        if version != _version(file):
            raise Problem(GONE, status=404)
        found = self._pictures.moves(file.path, file.name) if edge in EDGES and file.kind == "image" else None
        if found is None:
            raise Problem("This frame does not exist.", status=404)
        count = _sheet(found, edge)[2]
        if not 0 <= number * count < found.frames:
            raise Problem("This frame does not exist.", status=404)
        place = self._cache.place(f"sheet 1 {file.path} {version} {edge} {number}")
        if not place.is_file():
            self._cache.write(place, self._pictures.sheet(file.path, number * count, count, edge))
        return place


def _version(file: InputFile) -> str:
    stat = file.path.stat()
    return hashlib.sha256(f"{file.ref} {stat.st_mtime_ns} {stat.st_size}".encode()).hexdigest()[:16]


def _sheet(found: Moving, edge: int) -> tuple[int, int, int]:
    """The size of a frame, and how many of them are on one sheet."""
    width, height = Shape(edge=edge).size(found.width, found.height)
    return width, height, max(1, min(SHEET_FRAMES, SHEET_POINTS // (width * height), SHEET_HEIGHT // height))
