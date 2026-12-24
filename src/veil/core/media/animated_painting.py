# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Turns the frames of a moving picture into the small files that animated_files.py puts together.

Only the part that is different from the frame before is stored. Used by animated_worker.py in its own process.
"""

from __future__ import annotations

import io
from typing import Any

from PIL import Image, ImageChops

from veil.core.media.animated_files import CLEAR, KEEP
from veil.core.media.animated_writing import Writer

MOST_COLOURS = 256
TRY_AGAIN = 12  # Every so many frames, both ways to write a WebP are compared.


def alpha_of(picture: Image.Image) -> tuple[int, int]:
    """The lowest and the highest opacity in a picture, from 0 to 255."""
    low, high = picture.getchannel("A").getextrema()
    return int(low), int(high)  # type: ignore[arg-type]


def changed_part(before: Image.Image | None, now: Image.Image, step: int = 1) -> tuple[int, int, int, int]:
    """The smallest box around everything that is different. ``step`` is what its beginning must be a multiple of."""
    if before is None:
        return 0, 0, *now.size
    box = ImageChops.difference(before, now).getbbox(alpha_only=False) or (0, 0, 1, 1)
    return box[0] // step * step, box[1] // step * step, box[2], box[3]


class Painter:
    """Turns pictures into the small files that a Writer puts together."""

    def __init__(self, writer: Writer, task: dict[str, Any]) -> None:
        self.writer, self.quality, self.lossless = writer, int(task["quality"]), task["lossless"]
        self.solid = bool(task["solid"])  # Nothing is see-through.
        self.colours, self.dither = min(MOST_COLOURS, int(task["colours"])), task["dither"] != "none"
        self.before: Image.Image | None = None

    def add(self, picture: Image.Image, delay: int) -> None:
        raise NotImplementedError

    def end(self) -> None:
        self.writer.end()


class PngPainter(Painter):
    """Every frame without loss. ``quality`` is how hard to try for a small file. All frames need the same colours."""

    def add(self, picture: Image.Image, delay: int) -> None:
        box = changed_part(self.before, picture)
        part = picture.crop(box)
        output = io.BytesIO()
        (part.convert("RGB") if self.solid else part).save(output, "PNG", compress_level=self.quality)
        self.writer.add(output.getvalue(), box[0], box[1], delay)
        self.before = picture


class WebpPainter(Painter):
    """With or without loss. If ``lossless`` is None, whatever is smaller: drawings without, photos with."""

    _count = 0
    _exact: bool | None = None

    def add(self, picture: Image.Image, delay: int) -> None:
        box = changed_part(self.before, picture, 2)
        part = picture.crop(box)
        if alpha_of(part)[0] == 255:
            part = part.convert("RGB")
        exact = self._exact if self.lossless is None else self.lossless
        if self.lossless is None and (self._count % TRY_AGAIN == 0 or exact is None):
            ways = [self._write(part, True), self._write(part, False)]
            data = min(ways, key=len)
            self._exact = data is ways[0]
        else:
            data = self._write(part, bool(exact))
        self.writer.add(data, box[0], box[1], delay)
        self.before = picture
        self._count += 1

    def _write(self, part: Image.Image, exact: bool) -> bytes:
        output = io.BytesIO()
        part.save(
            output, "WEBP", lossless=exact, quality=60 if exact else self.quality, method=3 if exact else 4
        )
        return output.getvalue()


class GifPainter(Painter):
    """Exact as long as a frame has no more than the wanted colours. Whatever stays the same is left out.

    A GIF can add points, but only take them away with the whole frame before. So a frame waits until it is known
    whether the next one needs that.
    """

    _waiting: tuple[Image.Image, int] | None = None

    def add(self, picture: Image.Image, delay: int) -> None:
        alpha = picture.getchannel("A")
        if alpha_of(picture)[0] < 255:
            alpha = alpha.point(lambda value: 255 if value >= 128 else 0)
            clean = Image.new("RGBA", picture.size)
            clean.paste(picture.convert("RGB"), mask=alpha)
            picture = clean
        if self._waiting:
            lost = ImageChops.subtract(self._waiting[0].getchannel("A"), alpha).getbbox() is not None
            self._write(*self._waiting, lost)
        self._waiting = picture, delay

    def end(self) -> None:
        if self._waiting:
            self._write(*self._waiting, False)
        self.writer.end()

    def _write(self, picture: Image.Image, delay: int, lost: bool) -> None:
        box = (picture.getbbox() or (0, 0, 1, 1)) if lost else changed_part(self.before, picture)
        part = picture.crop(box)
        drawn = part.getchannel("A")
        solid = alpha_of(part)[0] == 255
        colours = part.convert("RGB")
        if self.before is not None:
            old = self.before.crop(box)
            bands = [*ImageChops.difference(old.convert("RGB"), colours).split(), ImageChops.difference(old.getchannel("A"), drawn)]  # fmt: skip
            different = bands[0]
            for band in bands[1:]:
                different = ImageChops.lighter(different, band)
            new = ImageChops.multiply(different.point(lambda value: 255 if value else 0), drawn)
            found = new if new.getbbox() else drawn
            if not solid or len(self._used(colours, found)) < self.colours:
                drawn, solid = found, False
        data = self._gif(colours, None if solid else drawn)
        self.writer.add(data, box[0], box[1], delay, CLEAR if lost else KEEP)
        self.before = None if lost else picture

    def _used(self, picture: Image.Image, drawn: Image.Image) -> list[Any]:
        """The colours that are really drawn, or a long list if there are too many."""
        picture = picture.copy()
        picture.paste((0, 0, 0), mask=ImageChops.invert(drawn))
        return picture.getcolors(self.colours - 1) or [None] * self.colours

    def _gif(self, picture: Image.Image, drawn: Image.Image | None) -> bytes:
        """Return a GIF of one frame. Points that are not ``drawn`` are see-through."""
        hidden = ImageChops.invert(drawn) if drawn else None
        if hidden:
            picture.paste((0, 0, 0), mask=hidden)
        most = self.colours - 1 if hidden else self.colours
        if picture.getcolors(most):
            flat = picture.quantize(most, Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
        else:
            table = picture.quantize(most, Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
            flat = (
                picture.quantize(palette=table, dither=Image.Dither.FLOYDSTEINBERG) if self.dither else table
            )
        options: dict[str, Any] = {}
        if hidden:
            used = flat.getextrema()[1]
            clear = int(used) + 1  # type: ignore[arg-type]
            palette = (flat.getpalette() or [])[: 3 * clear]
            flat.putpalette([*palette, *[0] * (3 * clear + 3 - len(palette))])
            flat.paste(clear, mask=hidden)
            options["transparency"] = clear
        output = io.BytesIO()
        flat.save(output, "GIF", optimize=False, interlace=0, **options)
        return output.getvalue()


PAINTERS: dict[str, type[Painter]] = {"png": PngPainter, "webp": WebpPainter, "gif": GifPainter}
