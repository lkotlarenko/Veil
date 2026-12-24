# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Hides places in a picture, so that what was there cannot be worked out again.

A usual mosaic keeps the average of every small block. Somebody who knows the font can try all texts until
the averages fit. Here, a place is first reduced to a few colours that are close to each other. Everything that
is shown is drawn from these few numbers. "Cover" uses nothing of the picture at all.

This happens to the original before everything else, so nothing that is made later has ever seen these places.
"""

from __future__ import annotations

import math
import random
from typing import Any

from PIL import Image

MOST_COLOURS = 2  # Along the longer side of a place.
NEARER = 0.35  # How far a colour may be away from the average of the whole place.
ROUND = 16  # Steps of the colours that are kept, from 0 to 255.
MOSAIC = 14  # Blocks that are drawn along the longer side.
MOSAIC_DIFFERENCE = 9  # How much brighter or darker a block may be. Only for the look.
COVER = (0, 0, 0)


def _few_colours(part: Image.Image) -> Image.Image:
    """Return a tiny picture with everything that is allowed to stay."""
    longest = max(part.size)
    size = (
        max(1, math.floor(MOST_COLOURS * part.width / longest + 0.5)),
        max(1, math.floor(MOST_COLOURS * part.height / longest + 0.5)),
    )
    tiny = part.resize(size, Image.Resampling.BOX)
    middle = part.resize((1, 1), Image.Resampling.BOX).resize(size)
    return Image.blend(middle, tiny, NEARER).point(lambda value: min(255, round(value / ROUND) * ROUND))


def _mosaic(few: Image.Image, size: tuple[int, int]) -> Image.Image:
    longest = max(size)
    blocks = max(1, round(MOSAIC * size[0] / longest)), max(1, round(MOSAIC * size[1] / longest))
    small = few.resize(blocks, Image.Resampling.BILINEAR)
    chance = random.Random(blocks[0] * 1000 + blocks[1])  # noqa: S311 - only a pattern
    changes = [chance.randint(-MOSAIC_DIFFERENCE, MOSAIC_DIFFERENCE) for _ in range(blocks[0] * blocks[1])]
    pattern = Image.frombytes("L", blocks, bytes(128 + change for change in changes))
    bands = []
    for name, band in zip(small.getbands(), small.split(), strict=True):
        if name != "A":
            values = zip(band.tobytes(), pattern.tobytes(), strict=True)
            band = Image.frombytes("L", blocks, bytes(max(0, min(255, a + b - 128)) for a, b in values))
        bands.append(band)
    return Image.merge(small.mode, bands).resize(size, Image.Resampling.NEAREST)


def hide(picture: Image.Image, places: list[dict[str, Any]]) -> Image.Image:
    """Return a copy without these places. ``box`` is left, top, width and height as parts of the picture."""
    result = picture.copy()
    for place in places:
        left, top, width, height = place["box"]
        # Rather a little too much than too little.
        box = (
            max(0, math.floor(left * picture.width)), max(0, math.floor(top * picture.height)),
            min(picture.width, math.ceil((left + width) * picture.width)),
            min(picture.height, math.ceil((top + height) * picture.height)),
        )  # fmt: skip
        size = max(1, box[2] - box[0]), max(1, box[3] - box[1])
        if place["kind"] == "cover":
            result.paste(COVER if result.mode == "RGB" else (*COVER, 255), box)
            continue
        few = _few_colours(result.crop(box))
        if place["kind"] == "pixels":
            result.paste(_mosaic(few, size), box)
        else:
            result.paste(few.resize(size, Image.Resampling.BICUBIC), box)
    return result
