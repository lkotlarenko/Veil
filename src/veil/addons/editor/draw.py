# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Follows a recipe. The preview and the finished file both come from ``render``.

All places and sizes are parts of the picture, so that a small copy gives the same
result as the full picture. The order is: hide, turn, straighten, crop, resize, colours,
clarity, vignette, sharpen, grain, notes, watermark.
"""

from __future__ import annotations

import math
from functools import lru_cache
from typing import Any

from PIL import Image, ImageDraw, ImageFilter

from veil.addons.editor.effects import add_grain, add_light
from veil.addons.editor.hiding import hide
from veil.addons.editor.hues import Hues, change_hues
from veil.addons.editor.notes import add_notes
from veil.addons.editor.recipe import COLOURS
from veil.addons.editor.shape import frame, result_size, upright_size
from veil.core.media.fonts import font_for

STEPS = 33  # Points of the colour table in each direction.
SHARP_RADIUS = 0.0006  # Of the longer side.
MARGIN = 0.03  # Between watermark and edge, as a part of the shorter side.
MAX_MARK_HEIGHT = 0.5
MAX_FONT = 2000
INKS = {"light": ((255, 255, 255), (0, 0, 0)), "dark": ((0, 0, 0), (255, 255, 255))}
_TURNS = {
    90: Image.Transpose.ROTATE_270, 180: Image.Transpose.ROTATE_180, 270: Image.Transpose.ROTATE_90,
}  # Pillow counts the other way round.  # fmt: skip


def cut(
    picture: Image.Image, full: tuple[int, int], recipe: dict[str, Any], size: tuple[int, int]
) -> Image.Image:
    """Turn, straighten, crop and resize. ``picture`` may be a smaller copy of one with the size ``full``."""
    if recipe["mirror"]:
        picture = picture.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    if recipe["turn"]:
        picture = picture.transpose(_TURNS[recipe["turn"]])
    width, height = upright_size(*full, recipe)
    across, down = picture.width / width, picture.height / height
    left, top, part_width, part_height = frame(width, height, recipe)
    if recipe["angle"]:
        angle = math.radians(recipe["angle"])
        cos, sin = math.cos(angle), math.sin(angle)
        middle_x, middle_y = width / 2, height / 2
        # As many pixels as the copy has there. Making it smaller afterwards is smoother.
        own = max(size[0], round(part_width * across)), max(size[1], round(part_height * down))
        step_x, step_y = part_width / own[0], part_height / own[1]
        start_x, start_y = left - middle_x, top - middle_y
        picture = picture.transform(
            own, Image.Transform.AFFINE,
            (
                cos * step_x * across, sin * step_y * across, (middle_x + cos * start_x + sin * start_y) * across,
                -sin * step_x * down, cos * step_y * down, (middle_y - sin * start_x + cos * start_y) * down,
            ),
            Image.Resampling.BICUBIC,
        )  # fmt: skip
        return picture if picture.size == size else picture.resize(size, Image.Resampling.LANCZOS)
    left, top = min(round(left), width - round(part_width)), min(round(top), height - round(part_height))
    if picture.size == (width, height) and size == (round(part_width), round(part_height)):
        return picture.crop((int(left), int(top), int(left) + size[0], int(top) + size[1]))
    box = (
        max(0.0, left * across), max(0.0, top * down),
        min(picture.width, (left + part_width) * across), min(picture.height, (top + part_height) * down),
    )  # fmt: skip
    return picture.resize(size, Image.Resampling.LANCZOS, box=box)


def tone(value: float, exposure: float, contrast: float, fade: float) -> float:
    """Change the brightness of one colour. All numbers go from 0 to 1, or from -1 to 1."""
    if exposure > 0:
        value = 1 - (1 - value) ** 2 ** (1.6 * exposure)  # White stays white and keeps its details.
    elif exposure < 0:
        value *= 2 ** (1.4 * exposure)
    if contrast > 0:
        curve = value**3 * (value * (value * 6 - 15) + 10)
        value += contrast * (curve - value)
    elif contrast < 0:
        value = 0.5 + (value - 0.5) * (1 + 0.7 * contrast)
    return value * (1 - 0.18 * fade) + 0.11 * fade


def colour(red: float, green: float, blue: float, change: dict[str, float]) -> tuple[float, float, float]:
    """Return the new colour for one old one."""
    warmth = change["warmth"]
    red, blue = min(1.0, red * (1 + 0.16 * warmth)), min(1.0, blue * (1 - 0.2 * warmth))
    if tint := change["tint"]:  # From green to magenta.
        red, green, blue = (
            min(1.0, part * (1 + by * tint)) for part, by in ((red, 0.07), (green, -0.14), (blue, 0.07))
        )
    red, green, blue = (
        tone(value, change["exposure"], change["contrast"], change["fade"]) for value in (red, green, blue)
    )
    light = 0.2126 * red + 0.7152 * green + 0.0722 * blue
    if light > 0:
        shadows, highlights = change["shadows"], change["highlights"]
        new = light + shadows * (2.4 if shadows > 0 else 0.9) * light * (1 - light) ** 3
        new += highlights * (0.9 if highlights > 0 else 2.2) * (1 - new) * new**3
        red, green, blue = red * new / light, green * new / light, blue * new / light
        light = new
    strength = max(red, green, blue) - min(red, green, blue)
    vibrance = change["vibrance"]
    # Vibrance leaves colours alone that are strong already.
    factor = (1 + change["saturation"]) * (
        1 + vibrance * max(0.0, 1 - strength) * (0.9 if vibrance > 0 else 0.7)
    )
    return light + (red - light) * factor, light + (green - light) * factor, light + (blue - light) * factor


@lru_cache(maxsize=1)
def _points(hues: Hues) -> tuple[tuple[float, float, float], ...]:
    """The colours of the table before the common changes. One set is kept while another slider moves."""
    steps = [step / (STEPS - 1) for step in range(STEPS)]
    plain = ((red, green, blue) for blue in steps for green in steps for red in steps)
    # First the ranges of colours, because they are about the colours that the photo has.
    return tuple(change_hues(*point, hues) if hues else point for point in plain)


@lru_cache(maxsize=8)
def _table(values: tuple[int, ...], hues: Hues) -> ImageFilter.Color3DLUT:
    change = {name: value / 100 for name, value in zip(COLOURS, values, strict=True)}
    table: list[float] = []
    for point in _points(hues):
        table.extend(min(1.0, max(0.0, part)) for part in colour(*point, change))
    return ImageFilter.Color3DLUT(STEPS, table)


def recolour(picture: Image.Image, recipe: dict[str, Any]) -> Image.Image:
    values = tuple(recipe[name] for name in COLOURS)
    hues = tuple((name, *parts) for name, parts in (recipe["hues"] or {}).items())
    return picture.filter(_table(values, hues)) if any(values) or hues else picture


def sharpen(picture: Image.Image, strength: int) -> Image.Image:
    if not strength:
        return picture
    radius = max(0.3, SHARP_RADIUS * max(picture.size))
    result = picture.convert("RGB").filter(ImageFilter.UnsharpMask(radius, round(strength * 1.8), 2))
    if picture.mode == "RGBA":  # The edges of see-through parts stay as they are.
        result.putalpha(picture.getchannel("A"))
    return result


def _text_mark(mark: dict[str, Any], width: int, height: int) -> Image.Image:
    text = mark["text"]
    measure = font_for(text, 100).getbbox(text, stroke_width=3)
    scale = min(
        width / max(1, measure[2] - measure[0]), height / max(1, measure[3] - measure[1]), MAX_FONT / 100
    )
    font = font_for(text, max(1.0, 100 * scale))
    edge = 3 * scale
    box = font.getbbox(text, stroke_width=edge)
    size = max(1, math.ceil(box[2] - box[0])), max(1, math.ceil(box[3] - box[1]))
    ink, outline = INKS[mark["colour"]]
    letters, around = Image.new("L", size), Image.new("L", size)
    ImageDraw.Draw(around).text((-box[0], -box[1]), text, 110, font, stroke_width=edge)
    ImageDraw.Draw(letters).text((-box[0], -box[1]), text, 255, font)
    result = Image.new("RGBA", size, (*outline, 0))
    result.putalpha(around)  # A soft edge keeps the text readable everywhere.
    top = Image.new("RGBA", size, (*ink, 0))
    top.putalpha(letters)
    return Image.alpha_composite(result, top)


def add_mark(picture: Image.Image, mark: dict[str, Any], stamp: Image.Image | None) -> Image.Image:
    """Put a text or another picture on top. It never gets larger than the picture."""
    margin = MARGIN * min(picture.size)
    room = max(1.0, picture.width - 2 * margin), max(1.0, (picture.height - 2 * margin) * MAX_MARK_HEIGHT)
    width, height = max(1, round(room[0] * mark["size"] / 100)), max(1, round(room[1]))
    if mark["kind"] == "text":
        top = _text_mark(mark, width, height)
    else:
        if stamp is None:
            return picture
        scale = min(width / stamp.width, height / stamp.height)
        size = max(1, round(stamp.width * scale)), max(1, round(stamp.height * scale))
        top = stamp.convert("RGBA").resize(size, Image.Resampling.LANCZOS)
    if mark["opacity"] < 100:
        top.putalpha(top.getchannel("A").point(lambda value: value * mark["opacity"] / 100))
    row, column = mark["place"].split("-")
    free_x, free_y = picture.width - top.width, picture.height - top.height
    left = {"left": margin, "centre": free_x / 2, "right": free_x - margin}[column]
    upper = {"top": margin, "middle": free_y / 2, "bottom": free_y - margin}[row]
    place = min(max(0, round(left)), max(0, free_x)), min(max(0, round(upper)), max(0, free_y))
    if picture.mode == "RGBA":
        layer = Image.new("RGBA", picture.size)
        layer.paste(top, place)
        return Image.alpha_composite(picture, layer)
    result = picture.copy()
    result.paste(top, place, top)
    return result


def render(picture: Image.Image, full: tuple[int, int], recipe: dict[str, Any], stamp: Image.Image | None = None,
           edge: int = 0) -> Image.Image:  # fmt: skip
    """Return the edited picture. With ``edge``, make the same picture smaller."""
    size = result_size(*full, recipe)
    if edge and max(size) > edge:
        scale = edge / max(size)
        size = max(1, round(size[0] * scale)), max(1, round(size[1] * scale))
    if recipe["hide"]:
        picture = hide(picture, recipe["hide"])
    result = recolour(cut(picture, full, recipe, size), recipe)
    add_light(result, recipe)
    result = sharpen(result, recipe["sharpen"])
    add_grain(result, recipe["grain"])
    if recipe["notes"]:
        if result is picture:  # Nothing else was changed, and the original may be used again.
            result = result.copy()
        add_notes(result, full, recipe)
    return add_mark(result, recipe["mark"], stamp) if recipe["mark"] else result
