# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Arrows, boxes and texts on a picture, to show somebody what is meant.

Their places belong to the original, before it is turned or cropped, so that they stay with what they point at.
Texts are always upright. Everything is drawn from numbers, so a small preview looks like the finished file.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

from PIL import Image, ImageDraw

from veil.addons.editor.shape import frame, upright_size
from veil.core.media.fonts import font_for

INKS = {
    "red": (225, 29, 42), "orange": (245, 130, 15), "yellow": (255, 214, 10), "green": (22, 163, 74),
    "blue": (29, 100, 240), "black": (16, 16, 16), "white": (255, 255, 255),
}  # fmt: skip
THICK = 0.0015  # Of the longer side of the original, for each step of the thickness.
ROUND = 0.35  # How round a plate is, as a part of its height.
SMOOTH = 4  # So many dots are drawn in each direction for one of the result.
MOST_DOTS = 12_000_000  # For one drawing. A huge one gets fewer dots, and needs them less.
MAX_FONT = 2000
Point = tuple[float, float]


def _turned(x: float, y: float, recipe: dict[str, Any]) -> Point:
    """Where a place of the original is after mirroring and turning, as parts of the picture."""
    if recipe["mirror"]:
        x = 1 - x
    for _ in range(recipe["turn"] // 90):
        x, y = 1 - y, x
    return x, y


def _way(full: tuple[int, int], recipe: dict[str, Any], size: tuple[int, int]) -> tuple[Callable[[float, float], Point], float]:  # fmt: skip
    """How a place of the original gets into the result, and how large one of its dots is there."""
    width, height = upright_size(*full, recipe)
    left, top, part_width, part_height = frame(width, height, recipe)
    angle = math.radians(recipe["angle"])
    cos, sin = math.cos(angle), math.sin(angle)

    def go(x: float, y: float) -> Point:
        x, y = _turned(x, y, recipe)
        across, down = (x - 0.5) * width, (y - 0.5) * height
        across, down = cos * across - sin * down + width / 2, sin * across + cos * down + height / 2
        return (across - left) / part_width * size[0], (down - top) / part_height * size[1]

    return go, size[0] / part_width


def light(colour: tuple[int, int, int]) -> bool:
    return 0.299 * colour[0] + 0.587 * colour[1] + 0.114 * colour[2] > 150


def _paint(picture: Image.Image, colour: tuple[int, int, int], points: list[Point], around: float,
           draw: Callable[[ImageDraw.ImageDraw, Callable[[Point], Point], float], None]) -> None:  # fmt: skip
    """Draw a shape with smooth edges. Only the part of the picture that it covers is worked on."""
    box = (
        max(0, math.floor(min(x for x, _ in points) - around)), max(0, math.floor(min(y for _, y in points) - around)),
        min(picture.width, math.ceil(max(x for x, _ in points) + around)),
        min(picture.height, math.ceil(max(y for _, y in points) + around)),
    )  # fmt: skip
    width, height = box[2] - box[0], box[3] - box[1]
    if width <= 0 or height <= 0:
        return  # It was cropped away.
    smooth = max(1.0, min(float(SMOOTH), math.sqrt(MOST_DOTS / (width * height))))
    mask = Image.new("L", (max(1, round(width * smooth)), max(1, round(height * smooth))))
    draw(
        ImageDraw.Draw(mask),
        lambda point: ((point[0] - box[0]) * smooth, (point[1] - box[1]) * smooth),
        smooth,
    )
    _stamp(picture, colour, mask.resize((width, height), Image.Resampling.BOX), (box[0], box[1]))


def _stamp(picture: Image.Image, colour: tuple[int, int, int], mask: Image.Image, place: tuple[int, int]) -> None:  # fmt: skip
    if picture.mode == "RGBA":
        layer = Image.new("RGBA", mask.size, (*colour, 0))
        layer.putalpha(mask)
        picture.alpha_composite(
            layer, (max(0, place[0]), max(0, place[1])), (max(0, -place[0]), max(0, -place[1]))
        )
    else:
        picture.paste(Image.new("RGB", mask.size, colour), place, mask)


def _line(picture: Image.Image, colour: tuple[int, int, int], points: list[Point], thick: float) -> None:
    def draw(pen: ImageDraw.ImageDraw, at: Callable[[Point], Point], smooth: float) -> None:
        radius = thick * smooth / 2
        placed = [at(point) for point in points]
        pen.line(placed, 255, max(1, round(thick * smooth)))
        for x, y in placed:  # Round ends and corners.
            pen.ellipse((x - radius, y - radius, x + radius, y + radius), 255)

    _paint(picture, colour, points, thick, draw)


def _arrow(picture: Image.Image, colour: tuple[int, int, int], start: Point, end: Point, thick: float) -> None:  # fmt: skip
    long = math.hypot(end[0] - start[0], end[1] - start[1]) or 1.0
    along = (end[0] - start[0]) / long, (end[1] - start[1]) / long
    head = min(long, max(4 * thick, 4.0))
    neck = end[0] - along[0] * head, end[1] - along[1] * head
    half = head * 0.55
    tip = [end, (neck[0] - along[1] * half, neck[1] + along[0] * half), (neck[0] + along[1] * half, neck[1] - along[0] * half)]  # fmt: skip
    if long > head:
        # A little into the head, so that no gap is seen between them.
        _line(picture, colour, [start, (neck[0] + along[0] * head * 0.2, neck[1] + along[1] * head * 0.2)], thick)  # fmt: skip
    _paint(picture, colour, tip, 1, lambda pen, at, _smooth: pen.polygon([at(point) for point in tip], 255))


def _text(picture: Image.Image, note: dict[str, Any], middle: Point, width: float, height: float) -> None:
    """A text that fits into its box. It gets a thin edge in the opposite colour, or a plate behind it."""
    text, colour = note["text"], INKS[note["colour"]]
    against = (0, 0, 0) if light(colour) else (255, 255, 255)
    plate = note["plate"]
    space = height * 0.16 if plate else 0.0
    measure = font_for(text, 100).getbbox(text, stroke_width=0 if plate else 4)
    scale = min(max(1.0, width - 3 * space) / max(1, measure[2] - measure[0]),
                max(1.0, height - 2 * space) / max(1, measure[3] - measure[1]), MAX_FONT / 100)  # fmt: skip
    font = font_for(text, max(1.0, 100 * scale))
    edge = 0.0 if plate else 4 * scale
    box = font.getbbox(text, stroke_width=edge)
    size = max(1, math.ceil(box[2] - box[0])), max(1, math.ceil(box[3] - box[1]))
    place = round(middle[0] - size[0] / 2), round(middle[1] - size[1] / 2)
    if plate:
        corners = [(middle[0] - size[0] / 2 - 1.5 * space, middle[1] - size[1] / 2 - space),
                   (middle[0] + size[0] / 2 + 1.5 * space, middle[1] + size[1] / 2 + space)]  # fmt: skip
        radius = ROUND * (corners[1][1] - corners[0][1])
        _paint(picture, colour, corners, 1, lambda pen, at, smooth: pen.rounded_rectangle((*at(corners[0]), *at(corners[1])), radius * smooth, 255))  # fmt: skip
    for ink, stroke in ((against, 0.0),) if plate else ((against, edge), (colour, 0.0)):
        mask = Image.new("L", size)
        ImageDraw.Draw(mask).text((-box[0], -box[1]), text, 255, font, stroke_width=stroke)
        _stamp(picture, ink, mask, place)


def add_notes(picture: Image.Image, full: tuple[int, int], recipe: dict[str, Any]) -> None:
    """Draw all notes into the finished picture, in their order."""
    go, scale = _way(full, recipe, picture.size)
    for note in recipe["notes"]:
        colour = INKS[note["colour"]]
        if note["kind"] == "arrow":
            x, y, to_x, to_y = note["line"]
            _arrow(picture, colour, go(x, y), go(to_x, to_y), max(1.0, note["thick"] * THICK * max(full) * scale))  # fmt: skip
            continue
        left, top, width, height = note["box"]
        if note["kind"] == "box":
            edges = [(left, top), (left + width, top), (left + width, top + height), (left, top + height), (left, top)]  # fmt: skip
            _line(picture, colour, [go(*point) for point in edges], max(1.0, note["thick"] * THICK * max(full) * scale))  # fmt: skip
            continue
        across, down = width * full[0] * scale, height * full[1] * scale
        if recipe["turn"] % 180:
            across, down = down, across
        _text(picture, note, go(left + width / 2, top + height / 2), across, down)
