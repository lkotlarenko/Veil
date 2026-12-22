# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Finds a font that has all letters of a text.

Pillow brings one with the letters of English. For everything else, Veil uses the
fonts of the system. It only looks at these known places, and never at a name from outside.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PIL import ImageFont

_PLACES = (
    # Windows
    "C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/msyh.ttc",
    "C:/Windows/Fonts/YuGothM.ttc", "C:/Windows/Fonts/malgun.ttf", "C:/Windows/Fonts/Nirmala.ttc",
    "C:/Windows/Fonts/Nirmala.ttf", "C:/Windows/Fonts/LeelawUI.ttf", "C:/Windows/Fonts/seguisym.ttf",
    # macOS
    "/System/Library/Fonts/Supplemental/Arial.ttf", "/System/Library/Fonts/Helvetica.ttc",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf", "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc", "/System/Library/Fonts/AppleSDGothicNeo.ttc",
    # Linux
    "/usr/share/fonts/noto/NotoSans-Regular.ttf", "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
    "/usr/share/fonts/google-noto/NotoSans-Regular.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/TTF/DejaVuSans.ttf", "/usr/share/fonts/dejavu-sans-fonts/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/usr/share/fonts/liberation/LiberationSans-Regular.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/google-noto-cjk/NotoSansCJK-Regular.ttc",
)  # fmt: skip
_UNKNOWN = "\uffff"  # No font has this one, so it shows the sign for missing letters.


class MissingLetters(ValueError):
    """No font of this computer can draw the text."""


def _open(place: str, size: float) -> ImageFont.FreeTypeFont | None:
    if not place:
        font = ImageFont.load_default(size)
        return font if isinstance(font, ImageFont.FreeTypeFont) else None
    if not Path(place).is_file():
        return None
    try:
        return ImageFont.truetype(place, size)
    except OSError:
        return None


@lru_cache(maxsize=64)
def _place_for(text: str) -> str:
    """Return the file of the first font that knows every letter, or an empty text for Pillow's own."""
    letters = {letter for letter in text if not letter.isspace()}
    for place in ("", *_PLACES):
        font = _open(place, 40)
        if font is None:
            continue
        missing = bytes(font.getmask(_UNKNOWN))
        if not any(bytes(font.getmask(letter)) == missing for letter in letters):
            return place
    raise MissingLetters


def font_for(text: str, size: float) -> ImageFont.FreeTypeFont:
    font = _open(_place_for(text), size)
    if font is None:
        raise MissingLetters
    return font
