# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The colours of formatted texts. A text only knows their names, so that each theme shows them in a way people can read."""

from __future__ import annotations

import colorsys
import re

# On white paper, such as in files for other programs.
INKS = {
    "red": "b3362b", "orange": "a85400", "yellow": "856800", "green": "2b7743", "teal": "0c7a70",
    "blue": "2866ab", "purple": "7549b3", "pink": "b02f7b", "gray": "5f6d6a",
}  # fmt: skip
PAINTS = {"yellow": "fbe88a", "green": "c2ecc0", "blue": "c3ddfb", "pink": "fbcfe2", "purple": "dfd2fa"}
_NAMED = {
    "red": "ff0000", "darkred": "800000", "maroon": "800000", "orange": "ffa500", "yellow": "ffff00", "darkyellow": "808000", "olive": "808000",
    "green": "008000", "lime": "00ff00", "darkgreen": "008000", "teal": "008080", "cyan": "00ffff", "aqua": "00ffff", "darkcyan": "008080", "blue": "0000ff",
    "navy": "000080", "darkblue": "000080", "purple": "800080", "violet": "ee82ee", "magenta": "ff00ff", "fuchsia": "ff00ff", "darkmagenta": "800080",
    "pink": "ffc0cb", "gray": "808080", "grey": "808080", "darkgray": "a9a9a9", "lightgray": "d3d3d3", "silver": "c0c0c0", "black": "000000", "white": "ffffff",
}  # fmt: skip
_HEX = re.compile(r"#?([0-9a-fA-F]{6}|[0-9a-fA-F]{3})")
_RGB = re.compile(r"rgba?\(\s*(\d{1,3})[\s,]+(\d{1,3})[\s,]+(\d{1,3})(?:[\s,/]+([\d.]{1,8})%?)?\s*\)")
_HUES = ((18, "red"), (45, "orange"), (70, "yellow"), (165, "green"), (195, "teal"), (255, "blue"), (290, "purple"), (342, "pink"), (361, "red"))  # fmt: skip


def _parts(text: str) -> tuple[float, float, float] | None:
    text = text.strip().lower()[:60]
    text = _NAMED.get(text, text)
    if found := _HEX.fullmatch(text):
        code = found[1] if len(found[1]) == 6 else "".join(2 * sign for sign in found[1])
        return int(code[:2], 16) / 255, int(code[2:4], 16) / 255, int(code[4:], 16) / 255
    if (found := _RGB.fullmatch(text)) and float(found[4] or 1) > 0:
        return min(1, int(found[1]) / 255), min(1, int(found[2]) / 255), min(1, int(found[3]) / 255)
    return None


def ink_name(text: str) -> str:
    """The name of the colour that comes closest, or an empty text for black, white and what is no colour."""
    if (parts := _parts(text)) is None:
        return ""
    hue, light, strong = colorsys.rgb_to_hls(*parts)
    if strong < 0.12:
        return "gray" if 0.25 < light < 0.8 else ""
    if light < 0.08 or light > 0.97:
        return ""
    return next(name for end, name in _HUES if hue * 360 < end)


def paint_name(text: str) -> str:
    """The same for what lies behind a text. White is none."""
    if (parts := _parts(text)) is None:
        return ""
    _, light, strong = colorsys.rgb_to_hls(*parts)
    if light > 0.97 or light < 0.08 or strong < 0.12:
        return ""
    return {"red": "pink", "orange": "yellow", "teal": "blue"}.get(name := ink_name(text), name)
