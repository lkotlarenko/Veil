# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Example files."""

from __future__ import annotations

import struct
import zlib


def picture(number: int, width: int = 48, height: int = 36) -> bytes:
    """A small PNG with its own colour."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    red, green, blue = (number * 47) % 200 + 30, (number * 83) % 200 + 30, (number * 29) % 200 + 30
    rows = b"".join(
        b"\0" + bytes(value for x in range(width) for value in (red, (green + x + y) % 256, blue))
        for y in range(height)
    )
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )
