# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tells whether something from a page or a file is a number that can be calculated with."""

from __future__ import annotations

from typing import TypeGuard

FAR = 1e300


def is_number(value: object) -> TypeGuard[int | float]:
    """Return whether this is a usual number.

    JSON also knows whole numbers with hundreds of digits, which end in an error as soon as they meet a fraction,
    and Python reads "NaN" and "Infinity" from it. Yes and no count as numbers in Python, but not here.
    """
    return isinstance(value, int | float) and not isinstance(value, bool) and -FAR <= value <= FAR
