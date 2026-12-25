# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Draws the logo of Veil in any size, so that no picture files are needed.

The shapes are the ones of web/static/favicon.svg, on a square of 64 units: a rounded tile and
a V. scripts/make_icons.py uses this for the installers.
"""

from __future__ import annotations

import itertools
import math
import struct
import zlib
from collections.abc import Callable

Colour = tuple[int, int, int]
TILE: Colour = (0x0A, 0x61, 0x57)
MARK: Colour = (0xFF, 0xFF, 0xFF)
BADGE: Colour = (0xF5, 0x9E, 0x0B)
UNITS = 64.0
_RADIUS = 16.0
_POINTS = ((17.0, 18.0), (32.0, 47.0), (47.0, 18.0))
_STROKE = 3.5
_BADGE = (51.0, 13.0, 11.0)


def _tile(x: float, y: float) -> float:
    """Return the distance to the edge of the tile, negative inside."""
    dx, dy = abs(x - 32) - (32 - _RADIUS), abs(y - 32) - (32 - _RADIUS)
    return math.hypot(max(dx, 0.0), max(dy, 0.0)) + min(max(dx, dy), 0.0) - _RADIUS


def _mark(x: float, y: float) -> float:
    nearest = math.inf
    for (ax, ay), (bx, by) in itertools.pairwise(_POINTS):
        part = max(
            0.0, min(1.0, ((x - ax) * (bx - ax) + (y - ay) * (by - ay)) / ((bx - ax) ** 2 + (by - ay) ** 2))
        )
        nearest = min(nearest, math.hypot(x - ax - part * (bx - ax), y - ay - part * (by - ay)))
    return nearest - _STROKE


def _badge(x: float, y: float) -> float:
    return math.hypot(x - _BADGE[0], y - _BADGE[1]) - _BADGE[2]


def draw(
    size: int, *, badge: bool = False, template: bool = False, margin: float = 0.0, full: bool = False
) -> bytes:
    """Return RGBA pixels, row by row. ``template`` draws only the V in black, for the menu bar of macOS.

    ``full`` fills the whole square, for phones that cut out a shape of their own.
    """
    layers: list[tuple[Callable[[float, float], float], Colour]]
    layers = [(_mark, (0, 0, 0))] if template else [(_tile, TILE), (_mark, MARK)]
    if full:
        layers[0] = (lambda x, y: -UNITS, TILE)
    if badge:
        layers.append((_badge, (0, 0, 0) if template else BADGE))
    scale = UNITS / (size * (1 - 2 * margin))
    pixels = bytearray(size * size * 4)
    for row in range(size):
        y = (row + 0.5 - size * margin) * scale
        for column in range(size):
            x = (column + 0.5 - size * margin) * scale
            red = green = blue = alpha = 0.0
            for distance, colour in layers:
                # An edge covers a pixel partly, which makes it smooth.
                cover = max(0.0, min(1.0, 0.5 - distance(x, y) / scale))
                if cover:
                    red, green, blue = (
                        new * cover + old * (1 - cover)
                        for new, old in zip(colour, (red, green, blue), strict=True)
                    )
                    alpha = cover + alpha * (1 - cover)
            if alpha:
                start = (row * size + column) * 4
                straight = (min(255, round(part / alpha)) for part in (red, green, blue))
                pixels[start : start + 4] = bytes((*straight, round(alpha * 255)))
    return bytes(pixels)


def png(size: int, pixels: bytes) -> bytes:
    """Write RGBA pixels as a PNG file."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    rows = b"".join(b"\0" + pixels[row * size * 4 : (row + 1) * size * 4] for row in range(size))
    header = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(rows, 9))
        + chunk(b"IEND", b"")
    )
