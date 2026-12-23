# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""How a photo becomes a page. The browser does the work, and Veil remembers how, so that it can be changed later."""

from __future__ import annotations

import json
import math
from typing import Any

from veil.core.errors import Problem

LOOKS = ("colour", "grey", "black", "photo")


def read_recipe(text: str) -> str:
    """Check a recipe and return it in its shortest form."""
    try:
        given = json.loads(text)
        corners = [[_place(value) for value in corner] for corner in given["corners"]]
        look, turn = given["look"], given["turn"]
        good = len(corners) == 4 and all(len(corner) == 2 for corner in corners) and look in LOOKS
        if not good or type(turn) is not int or not 0 <= turn <= 3:
            raise ValueError
    except (KeyError, TypeError, ValueError, RecursionError):
        raise Problem("Veil could not read this request.") from None
    return json.dumps({"corners": corners, "look": look, "turn": turn}, separators=(",", ":"))


def _place(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError
    number = float(value) if abs(value) <= 1 else math.inf
    if not 0 <= number <= 1:
        raise ValueError
    return round(number, 5)
