# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Finds a font that has all letters of a text.

Pillow brings one with the letters of English. For everything else, Veil uses the
fonts of the system. It only looks at these known places, and never at a name from outside.
"""

from __future__ import annotations

import unicodedata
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
# The kinds of letters for documents. All of these have the same widths, so a text gets the same lines on every system.
_WINDOWS = {"sans": "arial", "serif": "times", "mono": "cour"}
_MAC = {"sans": "Arial", "serif": "Times New Roman", "mono": "Courier New"}
_LINUX = {"sans": "LiberationSans", "serif": "LiberationSerif", "mono": "LiberationMono"}
_LINUX_FOLDERS = ("liberation", "truetype/liberation", "truetype/liberation2", "TTF", "liberation-sans", "liberation-serif", "liberation-mono", "liberation-fonts")  # fmt: skip
_OTHERS = {
    "sans": ("noto/NotoSans-{}.ttf", "truetype/noto/NotoSans-{}.ttf", "google-noto/NotoSans-{}.ttf"),
    "serif": ("noto/NotoSerif-{}.ttf", "truetype/noto/NotoSerif-{}.ttf", "google-noto/NotoSerif-{}.ttf"),
    "mono": ("noto/NotoSansMono-{}.ttf", "truetype/dejavu/DejaVuSansMono.ttf", "TTF/DejaVuSansMono.ttf", "dejavu-sans-mono-fonts/DejaVuSansMono.ttf"),
}  # fmt: skip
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


def places_for(face: str, bold: bool = False, italic: bool = False) -> list[str]:
    """The files of this computer with one kind of letters, the best one first. After them come those for other scripts."""
    look = ("Bold" if bold else "") + ("Italic" if italic else "") or "Regular"
    ending = {"Regular": "", "Bold": "bd", "Italic": "i", "BoldItalic": "bi"}[look]
    named = {"Regular": "", "Bold": " Bold", "Italic": " Italic", "BoldItalic": " Bold Italic"}[look]
    root = "/usr/share/fonts"
    places = [f"C:/Windows/Fonts/{_WINDOWS[face]}{ending}.ttf", f"/System/Library/Fonts/Supplemental/{_MAC[face]}{named}.ttf"]  # fmt: skip
    places += [f"{root}/{folder}/{_LINUX[face]}-{look}.ttf" for folder in _LINUX_FOLDERS]
    places += [f"{root}/{place.format(look)}" for place in _OTHERS[face]]
    return [place for place in dict.fromkeys([*places, *_PLACES]) if Path(place).is_file()]


def place_for_script(letter: str) -> str:
    """The file for a script that has a font of its own on Linux, such as Bengali. The name comes from the letter alone."""
    script = unicodedata.name(letter, "").partition(" ")[0].capitalize()
    if not script.isascii() or not script.isalpha():
        return ""
    places = (f"/usr/share/fonts/{folder}/NotoSans{script}-Regular.ttf" for folder in ("noto", "truetype/noto", "google-noto"))  # fmt: skip
    return next((place for place in places if Path(place).is_file()), "")


# Pictures of faces and things in colour, and the only size that the font has.
_COLOURED = (
    ("C:/Windows/Fonts/seguiemj.ttf", 128),
    ("/System/Library/Fonts/Apple Color Emoji.ttc", 160),
    ("/usr/share/fonts/noto/NotoColorEmoji.ttf", 109),
    ("/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf", 109),
    ("/usr/share/fonts/google-noto-color-emoji-fonts/NotoColorEmoji.ttf", 109),
)


def coloured() -> tuple[ImageFont.FreeTypeFont, int] | None:
    for place, size in _COLOURED:
        if (font := _open(place, size)) is not None:
            return font, size
    return None


class Letters:
    """The letters of one font: which it has, and how wide they are for a size of 1."""

    _SIZE = 1000

    def __init__(self, place: str) -> None:
        self.place = place
        self._known: dict[str, bool] = {}
        self._widths: dict[str, float] = {}
        small, large = _open(place, 40), _open(place, self._SIZE)
        if small is None or large is None:
            raise MissingLetters
        self._small, self._large = small, large
        self._missing = bytes(self._small.getmask(_UNKNOWN))

    def has(self, letter: str) -> bool:
        if letter not in self._known:
            self._known[letter] = letter.isspace() or bytes(self._small.getmask(letter)) != self._missing
        return self._known[letter]

    def width(self, text: str) -> float:
        """Letters are placed one after the other, so pairs that would move together do not count."""
        for letter in set(text).difference(self._widths):
            self._widths[letter] = self._large.getlength(letter) / self._SIZE
        return sum(map(self._widths.__getitem__, text))
