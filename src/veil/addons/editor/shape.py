# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Works out which part of a picture is used and how large the result gets.

This needs no image library, so Veil itself can use it. Pictures are only opened in separate processes.
"""

from __future__ import annotations

import math
from typing import Any


def frame(width: int, height: int, recipe: dict[str, Any]) -> tuple[float, float, float, float]:
    """Return the used part of an upright picture: left, top, width and height in pixels.

    A straightened picture loses its corners, so its frame is smaller and lies in the middle.
    """
    angle = math.radians(abs(recipe["angle"]))
    cos, sin = math.cos(angle), math.sin(angle)
    scale = min(width / (width * cos + height * sin), height / (width * sin + height * cos))
    full_width, full_height = width * scale, height * scale
    left, top, part_width, part_height = recipe["crop"] or (0.0, 0.0, 1.0, 1.0)
    if recipe["ratio"] and not recipe["crop"]:
        wanted = recipe["ratio"][0] / recipe["ratio"][1]
        part_width = min(1.0, full_height * wanted / full_width)
        part_height = min(1.0, full_width / wanted / full_height)
        left, top = (1 - part_width) / 2, (1 - part_height) / 2
    return (
        (width - full_width) / 2 + left * full_width, (height - full_height) / 2 + top * full_height,
        part_width * full_width, part_height * full_height,
    )  # fmt: skip


def upright_size(width: int, height: int, recipe: dict[str, Any]) -> tuple[int, int]:
    return (height, width) if recipe["turn"] in (90, 270) else (width, height)


def result_size(width: int, height: int, recipe: dict[str, Any]) -> tuple[int, int]:
    """Return the size of the finished file. ``width`` and ``height`` are those of the original."""
    _left, _top, part_width, part_height = frame(*upright_size(width, height, recipe), recipe)
    size = max(1, round(part_width)), max(1, round(part_height))
    limits = [limit / side for limit, side in zip(recipe["size"], size, strict=True) if limit]
    scale = min([1.0, *limits])
    return max(1, round(size[0] * scale)), max(1, round(size[1] * scale))
