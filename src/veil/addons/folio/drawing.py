# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Draws what an extension asks for, such as a page whose parts were mixed up. Only used by book_worker.py.

The steps come from an extension, so nothing in them is trusted. Coordinates begin at the top left.
"""

from __future__ import annotations

import io
import itertools
import math
from collections.abc import Sequence
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from veil.core.media.picture_worker import FORMATS, MAX_PIXELS, Refused, open_plain

MAX_STEPS = 50_000
MAX_CANVAS = 64_000_000
MAX_SIDE = 32_768
FAR = 1e6
Matrix = tuple[float, float, float, float, float, float]
Points = list[tuple[float, float]]
SAME: Matrix = (1, 0, 0, 0, 1, 0)


def measure(path: str) -> tuple[int, int]:
    with open_plain(path) as file, Image.open(file, formats=FORMATS) as image:
        if image.size[0] * image.size[1] > MAX_PIXELS:
            raise Refused("large")
        image.load()  # A picture that cannot be shown is none.
        return image.size


def draw(width: int, height: int, steps: Sequence[dict[str, Any]], paths: Sequence[str], last: bool) -> bytes:
    """Return the drawing as a file: exactly as it is, or for people if it is the ``last`` one."""
    if not (0 < width <= MAX_SIDE and 0 < height <= MAX_SIDE) or width * height > MAX_CANVAS:
        raise Refused("large")
    if len(steps) > MAX_STEPS:
        raise Refused("crowded")
    canvas, matrix = Image.new("RGBA", (width, height)), SAME
    pictures: dict[int, Image.Image] = {}
    for step in steps:
        match step["do"]:
            case "place":
                matrix = _matrix(*_numbers(step["by"], 5))
            case "copy":
                at = int(step["picture"])
                if at not in pictures:
                    pictures[at] = _open(paths[at])
                _copy(canvas, pictures[at], _numbers(step["from"], 4), _numbers(step["to"], 4), matrix)
            case "fill":
                _paint(canvas, step["path"], _colour(step["color"]), None, matrix)
            case "stroke":
                _paint(canvas, step["path"], _colour(step["color"]), _numbers([step["width"]], 1)[0], matrix)
            case "text":
                _write(canvas, step, matrix)
    result = io.BytesIO()
    if last and canvas.getchannel("A").getextrema() == (255, 255):
        canvas.convert("RGB").save(result, "JPEG", quality=93, subsampling=0)
    else:
        canvas.save(result, "PNG", compress_level=1)
    return result.getvalue()


def _numbers(values: Any, count: int) -> list[float]:
    found = [float(value) for value in values]
    if len(found) != count or not all(math.isfinite(value) and abs(value) <= FAR for value in found):
        raise Refused("broken")
    return found


def _colour(values: Any) -> tuple[int, int, int, int]:
    red, green, blue, alpha = (max(0.0, float(value)) for value in values)
    return min(255, round(red)), min(255, round(green)), min(255, round(blue)), min(255, round(alpha * 255))


def _open(path: str) -> Image.Image:
    with open_plain(path) as file, Image.open(file, formats=FORMATS) as image:
        if image.size[0] * image.size[1] > MAX_PIXELS:
            raise Refused("large")
        plain = image.mode in {"RGB", "L", "CMYK", "YCbCr"} and "transparency" not in image.info
        return image.convert("RGB" if plain else "RGBA")


def _matrix(x: float, y: float, across: float, down: float, angle: float) -> Matrix:
    cosine, sine = math.cos(angle), math.sin(angle)
    return across * cosine, -across * sine, x, down * sine, down * cosine, y


def _moved(matrix: Matrix, x: float, y: float) -> tuple[float, float]:
    a, b, c, d, e, f = matrix
    return a * x + b * y + c, d * x + e * y + f


def _copy(canvas: Image.Image, picture: Image.Image, source: Sequence[float], target: Sequence[float],
          matrix: Matrix) -> None:  # fmt: skip
    x, y, width, height = source
    box = (
        max(0, round(x)),
        max(0, round(y)),
        min(picture.width, round(x + width)),
        min(picture.height, round(y + height)),
    )
    if box[0] >= box[2] or box[1] >= box[3] or target[2] <= 0 or target[3] <= 0:
        return
    part = picture if box == (0, 0, *picture.size) else picture.crop(box)
    a, b, c, d, e, f = matrix
    if b or d or a <= 0 or e <= 0:
        _turned(canvas, part, target, matrix)
        return
    left, top = round(a * target[0] + c), round(e * target[1] + f)
    right, bottom = round(a * (target[0] + target[2]) + c), round(e * (target[1] + target[3]) + f)
    size = right - left, bottom - top
    if min(size) <= 0 or left >= canvas.width or top >= canvas.height or right <= 0 or bottom <= 0:
        return
    if size != part.size:
        if max(size) > MAX_SIDE or size[0] * size[1] > MAX_CANVAS:
            raise Refused("large")
        part = part.resize(size, Image.Resampling.BICUBIC)
    if part.mode == "RGBA":
        below = canvas.crop((left, top, right, bottom))
        part = Image.alpha_composite(below, part)
    canvas.paste(part, (left, top))


def _turned(canvas: Image.Image, part: Image.Image, target: Sequence[float], matrix: Matrix) -> None:
    """Draw a turned, mirrored or skewed picture."""
    a, b, c, d, e, f = matrix
    across, down = target[2] / part.width, target[3] / part.height
    a, d, b, e, c, f = (
        a * across, d * across, b * down, e * down,
        a * target[0] + b * target[1] + c, d * target[0] + e * target[1] + f,
    )  # fmt: skip
    whole = a * e - b * d
    if abs(whole) < 1e-9:
        return
    back = (e / whole, -b / whole, (b * f - c * e) / whole, -d / whole, a / whole, (c * d - a * f) / whole)
    layer = part.convert("RGBA").transform(
        canvas.size, Image.Transform.AFFINE, back, Image.Resampling.BICUBIC
    )
    canvas.alpha_composite(layer)


def _lines(path: Any, matrix: Matrix) -> list[tuple[Points, bool]]:
    """Turn curves into short lines. Return every line with whether it is closed."""
    found: list[tuple[Points, bool]] = []
    points: Points = []
    for kind, *values in path[:10_000]:
        numbers = _numbers(values, len(values))
        ends = list(zip(numbers[::2], numbers[1::2], strict=False))
        if kind == "close":
            if points:
                found.append((points, True))
            points = []
        elif kind == "move":
            if len(points) > 1:
                found.append((points, False))
            points = ends[:1]
        elif kind == "line":
            points += ends[:1]
        elif kind in {"quad", "cubic"} and points:
            points += _curve([points[-1], *ends])
        elif kind == "arc":
            x, y, radius, start, sweep = numbers
            steps = 48
            points += [
                (
                    x + radius * math.cos(start + sweep * at / steps),
                    y + radius * math.sin(start + sweep * at / steps),
                )
                for at in range(steps + 1)
            ]
    if len(points) > 1:
        found.append((points, False))
    return [([_moved(matrix, x, y) for x, y in line], closed) for line, closed in found]


def _curve(ends: Points) -> Points:
    found = []
    for at in range(1, 25):
        points, share = ends, at / 24
        while len(points) > 1:
            points = [
                (x1 + (x2 - x1) * share, y1 + (y2 - y1) * share)
                for (x1, y1), (x2, y2) in itertools.pairwise(points)
            ]
        found.append(points[0])
    return found


def _paint(canvas: Image.Image, path: Any, colour: tuple[int, int, int, int], width: float | None,
           matrix: Matrix) -> None:  # fmt: skip
    layer = Image.new("RGBA", canvas.size)
    brush = ImageDraw.Draw(layer)
    size = 0 if width is None else max(1, min(1000, round(width * math.sqrt(abs(matrix[0] * matrix[4] - matrix[1] * matrix[3])))))  # fmt: skip
    for points, closed in _lines(path, matrix):
        if width is None:
            if len(points) > 2:
                brush.polygon(points, fill=colour)
        else:
            brush.line([*points, points[0]] if closed else points, fill=colour, width=size, joint="curve")
    canvas.alpha_composite(layer)


def _write(canvas: Image.Image, step: dict[str, Any], matrix: Matrix) -> None:
    x, y = _moved(matrix, *_numbers(step["at"], 2))
    size = max(4.0, min(500.0, _numbers([step["size"]], 1)[0] * abs(matrix[4] or 1)))
    layer = Image.new("RGBA", canvas.size)
    ImageDraw.Draw(layer).text(
        (x, y), str(step["text"])[:5000], fill=_colour(step["color"]), font=ImageFont.load_default(size),
        stroke_width=round(size / 40) if step.get("bold") else 0,
    )  # fmt: skip
    canvas.alpha_composite(layer)
