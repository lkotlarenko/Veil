# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""An edit recipe: everything that is done to a picture, as a small piece of JSON.

The page sends recipes, presets store them, and ``draw.py`` follows them. A recipe
only holds what differs from ``PLAIN``. This file decides what a valid one is.

A recipe of an older Veil gives the same result as before. New parts are off by default, so the version
only changes if something old gets another meaning.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Callable, Mapping
from typing import Any

from veil.core.amounts import is_number
from veil.core.errors import Problem
from veil.core.i18n import t

VERSION = 1
# The lowest value of each slider. The highest is always 100, and 0 changes nothing.
COLOURS = {
    "exposure": -100, "contrast": -100, "highlights": -100, "shadows": -100, "fade": 0,
    "warmth": -100, "saturation": -100, "vibrance": -100, "tint": -100,
}  # fmt: skip
SLIDERS = {**COLOURS, "sharpen": 0, "clarity": -100, "structure": -100}
EFFECTS = {"vignette": -100, "grain": 0}
_AMOUNTS = {**SLIDERS, **EFFECTS}
# Where each range of colours has its middle, in degrees. Between two of them, both count a little.
HUES = {
    "red": 0, "orange": 30, "yellow": 60, "green": 120, "aqua": 180, "blue": 225, "purple": 275, "magenta": 320,
}  # fmt: skip
HIDES = ("cover", "pixels", "blur")
MAX_HIDDEN = 20
SMALLEST_HIDDEN = 0.004  # Of each side.
NOTE_COLOURS = ("red", "orange", "yellow", "green", "blue", "black", "white")
MAX_NOTES = 30
MAX_THICK = 10
PLACES = tuple(
    f"{row}-{column}" for row in ("top", "middle", "bottom") for column in ("left", "centre", "right")
)
MAX_ANGLE = 45.0
MAX_EDGE = 16383
MAX_TEXT = 80
SMALLEST_PART = 0.02  # Of each side, when cropping.
PLAIN: dict[str, Any] = {
    "turn": 0, "mirror": False, "angle": 0.0, "crop": None, "ratio": None, "size": [0, 0],
    **dict.fromkeys(_AMOUNTS, 0), "hues": None, "hide": [], "notes": [], "mark": None,
}  # fmt: skip
# What belongs to one picture only. The rest can be a preset.
SHAPE = ("turn", "mirror", "angle", "crop", "hide", "notes")


def wrong_edits() -> Problem:
    return Problem("Veil does not understand these edits. Please load the page again.")


def number_between(value: object, lowest: float, highest: float) -> float:
    if not is_number(value):
        raise wrong_edits()
    return min(max(value, lowest), highest)


def _whole(value: object, lowest: int, highest: int) -> int:
    return round(number_between(value, lowest, highest))


def _list(value: object, length: int) -> list[Any]:
    if not isinstance(value, list) or len(value) != length:
        raise wrong_edits()
    return value


def _turn(value: object) -> int:
    if isinstance(value, bool) or value not in (0, 90, 180, 270):
        raise wrong_edits()
    return int(value)


def _mirror(value: object) -> bool:
    if not isinstance(value, bool):
        raise wrong_edits()
    return value


def _crop(value: object) -> list[float] | None:
    """Left, top, width and height as parts of the picture, all from 0 to 1."""
    return None if value is None else _box(value, SMALLEST_PART)


def _box(value: object, smallest: float) -> list[float]:
    left, top, width, height = _list(value, 4)
    width, height = (number_between(side, smallest, 1) for side in (width, height))
    return [
        round(part, 5)
        for part in (number_between(left, 0, 1 - width), number_between(top, 0, 1 - height), width, height)
    ]


def _ratio(value: object) -> list[int] | None:
    return None if value is None else [_whole(side, 1, 100) for side in _list(value, 2)]


def _size(value: object) -> list[int]:
    """The largest width and height of the result. 0 means any."""
    return [_whole(side, 0, MAX_EDGE) for side in _list(value, 2)]


def clean_text(value: object) -> str:
    """One line without anything that cannot be seen."""
    if not isinstance(value, str):
        raise wrong_edits()
    if len(value) > MAX_TEXT * 4:
        raise Problem(t("The text can have up to {most} characters.", most=MAX_TEXT))
    text = " ".join("".join(" " if unicodedata.category(char)[0] in "CZ" else char for char in value).split())
    if len(text) > MAX_TEXT:
        raise Problem(t("The text can have up to {most} characters.", most=MAX_TEXT))
    return text


def _mark(value: object) -> dict[str, Any] | None:
    """A text or a picture on top. ``size`` is a part of the picture's width in per cent."""
    if value is None:
        return None
    if not isinstance(value, dict) or value.get("place") not in PLACES:
        raise wrong_edits()
    mark = {
        "place": value["place"],
        "size": _whole(value.get("size"), 5, 100),
        "opacity": _whole(value.get("opacity"), 5, 100),
    }
    if value.get("kind") == "text" and value.get("colour") in ("light", "dark"):
        text = clean_text(value.get("text"))
        return {"kind": "text", "text": text, "colour": value["colour"], **mark} if text else None
    ref, name = value.get("ref"), value.get("name")
    if value.get("kind") != "picture" or not isinstance(ref, str) or not isinstance(name, str):
        raise wrong_edits()
    if not 0 < len(ref) <= 200:
        raise wrong_edits()
    return {"kind": "picture", "ref": ref, "name": name[:200], **mark}


def _hues(value: object) -> dict[str, list[int]] | None:
    """Hue, saturation and brightness of some ranges of colours. Those that stay as they are are left out."""
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) - set(HUES):
        raise wrong_edits()
    found = {
        name: [_whole(part, -100, 100) for part in _list(value[name], 3)] for name in HUES if name in value
    }
    return {name: parts for name, parts in found.items() if any(parts)} or None


def _hide(value: object) -> list[dict[str, Any]]:
    """Places that nobody shall see. They belong to the original, before it is turned or cropped."""
    if not isinstance(value, list):
        raise wrong_edits()
    if len(value) > MAX_HIDDEN:
        raise Problem(t("You can hide up to {most} places in a picture.", most=MAX_HIDDEN))
    found = []
    for item in value:
        if not isinstance(item, dict) or set(item) != {"kind", "box"} or item["kind"] not in HIDES:
            raise wrong_edits()
        found.append({"kind": item["kind"], "box": _box(item["box"], SMALLEST_HIDDEN)})
    return found


def _note(value: object) -> dict[str, Any] | None:
    """An arrow, a box or a text. Without words, there is no text."""
    if not isinstance(value, dict) or value.get("colour") not in NOTE_COLOURS:
        raise wrong_edits()
    kind, colour = value.get("kind"), value["colour"]
    if kind == "text" and isinstance(value.get("plate"), bool):
        text = clean_text(value.get("text"))
        note = {"kind": kind, "colour": colour, "plate": value["plate"], "text": text}
        return {**note, "box": _box(value.get("box"), SMALLEST_HIDDEN)} if text else None
    thick = _whole(value.get("thick"), 1, MAX_THICK)
    if kind == "arrow":
        line = [round(number_between(part, 0, 1), 5) for part in _list(value.get("line"), 4)]
        return {"kind": kind, "colour": colour, "thick": thick, "line": line}
    if kind != "box":
        raise wrong_edits()
    return {"kind": kind, "colour": colour, "thick": thick, "box": _box(value.get("box"), SMALLEST_HIDDEN)}


def _notes(value: object) -> list[dict[str, Any]]:
    """What is drawn on top. Like the hidden places, it belongs to the original."""
    if not isinstance(value, list):
        raise wrong_edits()
    if len(value) > MAX_NOTES:
        raise Problem(t("A picture can have up to {most} arrows, boxes and texts.", most=MAX_NOTES))
    return [note for note in map(_note, value) if note]


_CHECKS: dict[str, Callable[[object], Any]] = {
    "turn": _turn,
    "mirror": _mirror,
    "angle": lambda value: round(number_between(value, -MAX_ANGLE, MAX_ANGLE), 1),
    "crop": _crop,
    "ratio": _ratio,
    "size": _size,
    "hues": _hues,
    "hide": _hide,
    "notes": _notes,
    "mark": _mark,
}


def clean(data: object) -> dict[str, Any]:
    """Check a recipe from outside and return its known parts. Unknown ones are refused."""
    if not isinstance(data, Mapping):
        raise wrong_edits()
    if data.get("version", VERSION) != VERSION:
        raise Problem("These edits were made with a newer version of Veil.")
    recipe: dict[str, Any] = {}
    for key, value in data.items():
        if key in _AMOUNTS:
            recipe[key] = _whole(value, _AMOUNTS[key], 100)
        elif key in _CHECKS:
            recipe[key] = _CHECKS[key](value)
        elif key != "version":
            raise wrong_edits()
    return recipe


def check_part(key: str, value: object) -> Any:
    """Check a single edit, for films."""
    return _CHECKS[key](value)


def look_of(recipe: Mapping[str, Any]) -> dict[str, Any]:
    """Return what other pictures can use, too, without what changes nothing."""
    return {key: value for key, value in recipe.items() if key not in SHAPE and value != PLAIN[key]}
