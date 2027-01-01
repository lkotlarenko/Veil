# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Example files."""

from __future__ import annotations

import random
import struct
import zlib
from pathlib import Path


def picture(number: int, width: int = 48, height: int = 36) -> bytes:
    """A small PNG with its own colour."""
    red, green, blue = (number * 47) % 200 + 30, (number * 83) % 200 + 30, (number * 29) % 200 + 30
    rows = b"".join(
        b"\0" + bytes(value for x in range(width) for value in (red, (green + x + y) % 256, blue))
        for y in range(height)
    )
    return _png(width, height, rows)


def noise(path: Path, side: int) -> Path:
    """A PNG of random points, which every other format makes much smaller."""
    dice = random.Random(side)  # noqa: S311 - only a picture
    path.write_bytes(_png(side, side, b"".join(b"\0" + dice.randbytes(side * 3) for _ in range(side))))
    return path


def _png(width: int, height: int, rows: bytes) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )
