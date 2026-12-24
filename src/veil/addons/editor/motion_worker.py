# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Draws edited frames of moving pictures in a separate process.

Opening, limits and writing belong to core/media/animated_worker.py. This file only adds the edits of a photo to
every frame. Paths come from Veil, never from a browser.
"""

from __future__ import annotations

import io
import sys
from pathlib import Path
from typing import Any

# This file is started alone, without anything of Veil. Let it find the rest of the source.
sys.path.append(str(Path(__file__).resolve().parents[3]))

from PIL import Image

from veil.addons.editor.draw import render
from veil.addons.editor.fonts import MissingLetters
from veil.addons.editor.recipe import PLAIN
from veil.core.media.animated_painting import alpha_of
from veil.core.media.animated_worker import MAX_WRITTEN, SHEET_HEIGHT, Film, Work, look, make
from veil.core.media.picture_worker import Refused, encode, on_paper, open_plain, open_upright, serve

STAMP_EDGE = 3000
QUALITY = 85


class Studio:
    def __init__(self) -> None:
        self._work = Work()
        self._key: tuple[str, int, int] | None = None
        self._film: Film | None = None  # The page asks for one frame after the other.
        self._stamp: tuple[tuple[str, int], Image.Image] | None = None

    def do(self, task: dict[str, Any]) -> bytes:
        if task["do"] not in {"make", "show", "still"} or "recipe" not in task:
            return self._work.do(task)
        recipe, stamp = {**PLAIN, **task["recipe"]}, self._stamp_of(task["stamp"])
        try:
            if task["do"] == "make":
                return make(task, lambda picture: render(picture, picture.size, recipe, stamp))
            if task["do"] == "still":
                return self._still(task, recipe, stamp)
            return self._show(task, recipe, stamp)
        except MissingLetters:
            raise Refused("letters") from None

    def _stamp_of(self, path: str) -> Image.Image | None:
        if not path:
            return None
        key = (path, Path(path).stat().st_mtime_ns)
        if self._stamp is None or self._stamp[0] != key:
            try:
                self._stamp = key, open_upright(path, STAMP_EDGE)[0]
            except Exception:
                raise Refused("stamp") from None
        return self._stamp[1]

    def _frames(self, path: str, first: int, count: int, recipe: dict[str, Any], stamp: Image.Image | None,
                edge: int = 0) -> list[Image.Image]:  # fmt: skip
        with open_plain(path) as file:
            state = Path(path).stat()
            key = (path, state.st_mtime_ns, state.st_size)
            film, self._film = self._film if self._key == key else None, None
            if film is None and (found := look(file)):
                film = Film(found)
            if film is None:
                if first or count != 1:
                    raise Refused("missing")
                picture, full, _extra = open_upright(path, edge * 2)
                return [render(picture, full, recipe, stamp, edge)]
            result = [
                render(frame.copy(), frame.size, recipe, stamp, edge)
                for frame in (film.get(file, place) for place in range(first, first + count))
            ]
            if film.animation.kind != "avif":  # That one keeps the file open.
                self._key, self._film = key, film
            return result

    def _show(self, task: dict[str, Any], recipe: dict[str, Any], stamp: Image.Image | None) -> bytes:
        """Return some frames below each other as one still WebP."""
        frames = self._frames(task["path"], int(task["first"]), int(task["count"]), recipe, stamp, int(task["edge"]))  # fmt: skip
        width, height = frames[0].size
        if height * len(frames) > SHEET_HEIGHT:
            raise Refused("missing")
        sheet = Image.new("RGBA", (width, height * len(frames)))
        for place, frame in enumerate(frames):
            sheet.paste(frame, (0, height * place))
        output = io.BytesIO()
        (sheet.convert("RGB") if alpha_of(sheet)[0] == 255 else sheet).save(
            output, "WEBP", quality=QUALITY, method=2
        )
        return output.getvalue()

    def _still(self, task: dict[str, Any], recipe: dict[str, Any], stamp: Image.Image | None) -> bytes:
        """Return one frame as an ordinary picture."""
        (picture,) = self._frames(task["path"], int(task["first"]), 1, recipe, stamp)
        if task["format"] == "jpg" or alpha_of(picture.convert("RGBA"))[0] == 255:
            picture = on_paper(picture)
        return encode(picture, "PNG" if task["format"] == "png" else "JPEG", int(task["quality"]), {})


if __name__ == "__main__":
    serve(Studio().do, MAX_WRITTEN)
