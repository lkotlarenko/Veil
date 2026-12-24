# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Moving pictures for the tests: honest ones made by Pillow, and dishonest ones made byte by byte."""

from __future__ import annotations

import io
import struct
import zlib
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops, ImageDraw

DELAYS = (70, 30, 120, 500, 40, 90, 200, 330, 110, 60)
ENDINGS = {"GIF": "gif", "WEBP": "webp", "PNG": "png", "AVIF": "avif"}


def drawn(count: int = len(DELAYS), size: tuple[int, int] = (121, 80), *, clear: bool = True) -> list[Image.Image]:  # fmt: skip
    """A ball that rolls and a bar that grows. With ``clear``, nothing is behind them."""
    frames = []
    for number in range(count):
        frame = Image.new("RGBA", size, (0, 0, 0, 0) if clear else (240, 240, 200, 255))
        pen = ImageDraw.Draw(frame)
        left = number * 7 % size[0]
        pen.ellipse(
            (left, 10, left + size[0] // 4, 10 + size[1] // 2), fill=(200, number * 20 % 256, 30, 255)
        )
        pen.rectangle((0, size[1] - 9, size[0] * (number + 1) // count, size[1]), fill=(0, 0, 200, 255))
        frames.append(frame)
    return frames


def moving(form: str = "GIF", frames: list[Image.Image] | None = None, delays: Any = None, plays: int = 0, **options: Any) -> bytes:  # fmt: skip
    """Return a moving picture as other programs write it."""
    frames = frames or drawn()
    lossless: dict[str, Any] = {"lossless": True} if form == "WEBP" else {}
    if form == "GIF":
        loop: dict[str, Any] = {} if plays == 1 else {"loop": max(0, plays - 1)}
        lossless = (
            {"disposal": 2} if any(frame.getchannel("A").getextrema()[0] == 0 for frame in frames) else {}
        )
    else:
        loop = {} if form == "AVIF" else {"loop": plays}
    times = list(delays if delays is not None else DELAYS[: len(frames)])
    file = io.BytesIO()
    frames[0].save(file, form, save_all=True, append_images=frames[1:], duration=times, **{**loop, **lossless, **options})  # fmt: skip
    return file.getvalue()


def pictures_in(data: bytes | Path) -> tuple[list[Image.Image], list[int]]:
    """Every frame and its time as Pillow reads them, which is a second opinion to the code of Veil."""
    with Image.open(io.BytesIO(data) if isinstance(data, bytes) else data) as image:
        frames, times = [], []
        for number in range(getattr(image, "n_frames", 1)):
            image.seek(number)
            image.load()
            frames.append(image.convert("RGBA"))
            times.append(round(image.info.get("duration", 0)))
        return frames, times


def difference(first: list[Image.Image], second: list[Image.Image]) -> int:
    """The largest difference of any colour in any frame. Colours of see-through points do not count."""
    assert len(first) == len(second)
    largest = 0
    for one, other in zip(first, second, strict=True):
        assert one.size == other.size
        shown = [Image.composite(item, Image.new("RGBA", item.size), item.getchannel("A")) for item in (one, other)]  # fmt: skip
        largest = max(largest, *(int(high) for _low, high in ImageChops.difference(*shown).getextrema()))  # type: ignore[misc]
    return largest


# --- Byte by byte ---


def gif(width: int, height: int, frames: list[bytes], *, head: bytes = b"") -> bytes:
    """A GIF with a table of two colours."""
    size = struct.pack("<HH", width, height)
    return b"GIF89a" + size + b"\x80\0\0" + b"\0\0\0\xff\xff\xff" + head + b"".join(frames) + b";"


def gif_frame(x: int = 0, y: int = 0, width: int = 1, height: int = 1, delay: int = 10, *, after: int = 1,
              clear: int = -1, data: bytes = b"\x02\x02\x44\x01\0") -> bytes:  # fmt: skip
    """One frame. The data is a single point unless it says otherwise."""
    marks = after << 2 | (clear >= 0)
    control = struct.pack("<BBBBHBB", 0x21, 0xF9, 4, marks, delay, max(0, clear), 0)
    return control + b"," + struct.pack("<HHHHB", x, y, width, height, 0) + data


def chunk(kind: bytes, data: bytes, *, right: bool = True) -> bytes:
    check = zlib.crc32(kind + data) ^ (not right)
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", check)


def png(width: int, height: int, announced: int, chunks: list[bytes], *, pixels: bytes = b"") -> bytes:
    """A moving PNG with one byte for each point."""
    head = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    first = chunk(b"IDAT", pixels or zlib.compress(b"\0" * (width + 1) * height))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"acTL", struct.pack(">II", announced, 0)) + control(0, width, height) + first + b"".join(chunks) + chunk(b"IEND", b"")  # fmt: skip


def control(order: int, width: int, height: int, x: int = 0, y: int = 0, after: int = 0, blend: int = 0) -> bytes:  # fmt: skip
    return chunk(b"fcTL", struct.pack(">IIIIIHHBB", order, width, height, x, y, 10, 100, after, blend))


def more(order: int, width: int, height: int) -> bytes:
    return chunk(b"fdAT", struct.pack(">I", order) + zlib.compress(b"\0" * (width + 1) * height))


def webp(width: int, height: int, frames: list[bytes], *, size: int | None = None) -> bytes:
    head = b"\x12\0\0\0" + (width - 1).to_bytes(3, "little") + (height - 1).to_bytes(3, "little")
    inside = b"WEBP" + riff(b"VP8X", head) + riff(b"ANIM", bytes(6)) + b"".join(frames)
    return b"RIFF" + (len(inside) if size is None else size).to_bytes(4, "little") + inside


def riff(kind: bytes, data: bytes) -> bytes:
    return kind + len(data).to_bytes(4, "little") + data + b"\0" * (len(data) & 1)


def webp_frame(x: int, y: int, width: int, height: int, *, inside: tuple[int, int] | None = None) -> bytes:
    """A frame that says a size, around a picture of one point that may say another one."""
    file = io.BytesIO()
    Image.new("RGBA", (1, 1), (9, 9, 9, 9)).save(file, "WEBP", lossless=True)
    data = bytearray(file.getvalue()[20:])
    wide, high = inside or (width, height)
    data[1:5] = ((wide - 1) | (high - 1) << 14 | 1 << 28).to_bytes(4, "little")
    place = b"".join(value.to_bytes(3, "little") for value in (x // 2, y // 2, width - 1, height - 1, 100))
    return riff(b"ANMF", place + b"\0" + riff(b"VP8L", bytes(data)))
