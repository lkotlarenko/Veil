# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Changes single ranges of colours, such as only the blue ones, and leaves grey alone."""

from __future__ import annotations

from veil.addons.editor.recipe import HUES

# The name of a range with its hue, saturation and brightness, each from -100 to 100.
Hues = tuple[tuple[str, int, int, int], ...]
MOST_DEGREES = 30  # How far the slider for the hue turns a colour.
_MIDDLES = tuple(HUES.items())


def _light(red: float, green: float, blue: float) -> float:
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def _hue(red: float, green: float, blue: float, high: float, chroma: float) -> float:
    if high == red:
        return 60 * ((green - blue) / chroma % 6)
    if high == green:
        return 60 * ((blue - red) / chroma + 2)
    return 60 * ((red - green) / chroma + 4)


def share(hue: float) -> dict[str, float]:
    """Return how much each range counts for a hue. All together are always 1."""
    for number, (name, middle) in enumerate(_MIDDLES):
        after, end = _MIDDLES[(number + 1) % len(_MIDDLES)]
        end = end or 360
        if middle <= hue < end:
            part = (hue - middle) / (end - middle)
            part = part * part * (3 - 2 * part)
            return {name: 1 - part, after: part}
    return {_MIDDLES[0][0]: 1.0}


def _pure(hue: float, low: float, chroma: float) -> tuple[float, float, float]:
    """Return the colour with this hue that has the same strength."""
    found = []
    for start in (5, 3, 1):  # Red, green and blue.
        place = (start + hue / 60) % 6
        found.append(low + chroma * (1 - max(0.0, min(place, 4 - place, 1.0))))
    return found[0], found[1], found[2]


def change_hues(red: float, green: float, blue: float, hues: Hues) -> tuple[float, float, float]:
    high, low = max(red, green, blue), min(red, green, blue)
    chroma = high - low
    if chroma <= 0:
        return red, green, blue
    hue = _hue(red, green, blue, high, chroma)
    parts = share(hue)
    turn = strength = brightness = 0.0
    for name, by_hue, by_strength, by_light in hues:
        if part := parts.get(name, 0.0):
            turn += part * by_hue / 100
            strength += part * by_strength / 100
            brightness += part * by_light / 100
    light = _light(red, green, blue)
    if turn:
        red, green, blue = _pure((hue + turn * MOST_DEGREES) % 360, low, chroma)
    # The turned colour may look brighter or darker, so its brightness is put right.
    middle = _light(red, green, blue)
    brightness *= min(1.0, 2.5 * chroma) ** 2  # Nearly grey places have no range that they belong to.
    wanted = light * 2**brightness if brightness < 0 else 1 - (1 - light) * 2**-brightness
    factor = 1 + strength
    # The other sliders count with powers, so every part has to stay between 0 and 1.
    red, green, blue = (min(1.0, max(0.0, wanted + (part - middle) * factor)) for part in (red, green, blue))
    return red, green, blue
