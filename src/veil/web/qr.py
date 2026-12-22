# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Draws QR codes on this computer. No other service sees the link."""

from __future__ import annotations

from typing import Any

import segno


def qr_code(text: str) -> dict[str, Any]:
    """Return the size and an SVG path of the dark squares, without a border."""
    matrix = segno.make(text, error="m", micro=False).matrix
    path = []
    for y, row in enumerate(matrix):
        x = 0
        while x < len(row):
            start = x
            while x < len(row) and row[x]:
                x += 1
            if x > start:
                path.append(f"M{start} {y}h{x - start}v1h-{x - start}z")
            x += 1
    return {"size": len(matrix), "path": "".join(path)}
