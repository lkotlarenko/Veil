# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Clarity, structure, vignette and film grain.

All of them change the finished picture strip by strip, so that a very large one needs little more memory.
What they need to know about the whole picture comes from small copies, so there are no seams, and a
preview gets the same as the finished file.
"""

from __future__ import annotations

import math
import random
from collections.abc import Callable, Iterator
from functools import lru_cache
from typing import Any

from PIL import Image, ImageChops, ImageFilter

STRIP = 6_000_000  # Pixels that are worked on at once.
# Name, how far it looks around as a part of the longer side, and how large its copy is at most.
DETAILS = (("clarity", 0.016, 800), ("structure", 0.0028, 2400))
DETAIL_STRENGTH = 0.9
HALO = 45  # Larger differences count less and less. Otherwise, dark edges get a shine.
NEUTRAL = 128
DARKEST = 0.88  # How much light the strongest vignette takes from the corners.
VIGNETTE_START = 0.3  # Of the way from the middle to a corner.
VIGNETTE_SIZE = 129
GRAINS = 1600  # Along the longer side, whatever size the picture has.
GRAIN_SOFTNESS = 1.2  # Finer grain would look different in a small preview.
GRAIN_STRENGTH = 0.95
GRAIN_SEED = 20261224  # Always the same, so that preview and file have the same grain.

Change = Callable[[Image.Image, tuple[int, int]], Image.Image]


def _strips(size: tuple[int, int]) -> Iterator[tuple[int, int]]:
    step = max(1, STRIP // size[0])
    for top in range(0, size[1], step):
        yield top, min(size[1], top + step)


def _each_strip(picture: Image.Image, change: Change) -> None:
    """Replace the colours of ``picture``. What is see-through stays as it is."""
    for top, bottom in _strips(picture.size):
        place = (0, top, picture.width, bottom)
        strip = picture.crop(place)
        result = change(strip.convert("RGB"), (top, bottom))
        if strip.mode == "RGBA":
            result.putalpha(strip.getchannel("A"))
        picture.paste(result, place)


def _part(small: Image.Image, size: tuple[int, int], rows: tuple[int, int], used: tuple[float, float] | None = None
          ) -> Image.Image:  # fmt: skip
    """Return some rows of a small copy that is stretched to ``size``. ``used`` is the part of it that counts."""
    width, height = used or small.size
    box = (0, rows[0] * height / size[1], width, rows[1] * height / size[1])
    return small.resize((size[0], rows[1] - rows[0]), Image.Resampling.BICUBIC, box=box)


def _grey(strip: Image.Image) -> Image.Image:
    """The same for red, green and blue."""
    return Image.merge("RGB", (strip, strip, strip))


def _surroundings(picture: Image.Image, radius: float, edge: int) -> Image.Image:
    """Return how bright it is around each place, from a small copy."""
    scale = min(1.0, edge / max(picture.size))
    size = max(1, round(picture.width * scale)), max(1, round(picture.height * scale))
    # First by whole numbers, which needs no copy of the large picture.
    whole = max(1, int(1 / scale / 2))
    small = picture.reduce(whole) if whole > 1 else picture
    light = small.convert("RGB").convert("L")
    if light.size != size:
        light = light.resize(size, Image.Resampling.BICUBIC)
    return light.filter(ImageFilter.GaussianBlur(radius * max(size)))


def _middle(value: int, least: float) -> int:
    """Black and white places keep their details, so changes count most for what lies between."""
    level = value / 255
    return round(255 * min(1.0, least + (1 - least) * 5 * level * (1 - level)))


def _steeper(strength: float) -> list[int]:
    found = []
    for value in range(256):
        away = value - NEUTRAL
        found.append(max(0, min(255, round(NEUTRAL + strength * away / (1 + abs(away) / HALO)))))
    return found


@lru_cache(maxsize=1)
def _corners() -> Image.Image:
    """How strongly each place counts for a vignette: nothing in the middle, everything in the corners."""
    half = (VIGNETTE_SIZE - 1) / 2
    values = bytearray()
    for down in range(VIGNETTE_SIZE):
        for across in range(VIGNETTE_SIZE):
            far = math.hypot(across / half - 1, down / half - 1) / math.sqrt(2)
            part = min(1.0, max(0.0, (far - VIGNETTE_START) / (1 - VIGNETTE_START)))
            values.append(round(255 * part * part * (3 - 2 * part)))
    return Image.frombytes("L", (VIGNETTE_SIZE, VIGNETTE_SIZE), bytes(values))


def add_light(picture: Image.Image, recipe: dict[str, Any]) -> None:
    """Change the contrast between neighbours, and the light of the corners."""
    details = [
        (_surroundings(picture, radius, edge), _steeper(DETAIL_STRENGTH * recipe[name] / 100))
        for name, radius, edge in DETAILS
        if recipe[name]
    ]
    vignette = recipe["vignette"] / 100
    if not details and not vignette:
        return
    between = [_middle(value, 0.15) for value in range(256)]
    corners = [round(value * abs(vignette) * DARKEST) for value in range(256)]
    if vignette > 0:
        corners = [255 - value for value in corners]

    def change(strip: Image.Image, rows: tuple[int, int]) -> Image.Image:
        if details:
            light = strip.convert("L")
            neutral = Image.new("L", light.size, NEUTRAL)
            total = neutral
            for small, steeper in details:
                away = ImageChops.subtract(light, _part(small, picture.size, rows), 1, NEUTRAL)
                total = ImageChops.add(total, away.point(steeper), 1, -NEUTRAL)
            total = Image.composite(total, neutral, light.point(between))
            strip = ImageChops.add(strip, _grey(total), 1, -NEUTRAL)
        if vignette:
            shade = _grey(_part(_corners(), picture.size, rows).point(corners))
            strip = (ImageChops.multiply if vignette > 0 else ImageChops.screen)(strip, shade)
        return strip

    _each_strip(picture, change)


@lru_cache(maxsize=1)
def _grains() -> Image.Image:
    """A square of film grain. A picture of any shape uses its upper left part."""
    data = random.Random(GRAIN_SEED).randbytes(GRAINS * GRAINS)  # noqa: S311 - only a pattern
    return Image.frombytes("L", (GRAINS, GRAINS), data).filter(ImageFilter.GaussianBlur(GRAIN_SOFTNESS))


def add_grain(picture: Image.Image, strength: int) -> None:
    if not strength:
        return
    longest = max(picture.size)
    used = GRAINS * picture.width / longest, GRAINS * picture.height / longest
    factor = GRAIN_STRENGTH * strength / 100
    weaker = [max(0, min(255, round(NEUTRAL + (value - 127.5) * factor))) for value in range(256)]
    between = [_middle(value, 0.35) for value in range(256)]

    def change(strip: Image.Image, rows: tuple[int, int]) -> Image.Image:
        grain = _part(_grains(), picture.size, rows, used).point(weaker)
        grain = Image.composite(grain, Image.new("L", grain.size, NEUTRAL), strip.convert("L").point(between))
        return ImageChops.add(strip, _grey(grain), 1, -NEUTRAL)

    _each_strip(picture, change)
