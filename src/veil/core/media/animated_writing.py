# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Puts single frames together to a moving GIF, WebP or PNG, one after the other, without keeping any of them.

Pillow and FFmpeg can do this too, but Pillow first collects all frames in the memory, and both change times in some
cases. Here every frame gets exactly the time it should have.
"""

from __future__ import annotations

import io
import struct
import zlib
from typing import BinaryIO

from veil.core.media.animated_files import (
    CLEAR,
    KEEP,
    PNG_START,
    RESTORE,
    Animation,
    Frame,
    Unusable,
    png_chunk,
    webp_size,
)


def riff(kind: bytes, data: bytes) -> bytes:
    return kind + len(data).to_bytes(4, "little") + data + b"\0" * (len(data) & 1)


def three_bytes(value: int) -> bytes:
    return value.to_bytes(3, "little")


# --- One frame as a file of its own ---


def still(file: BinaryIO, animation: Animation, frame: Frame) -> bytes:
    """Return a small file with nothing but this frame. Its size is the one that was checked."""
    pieces = []
    for place, length in frame.parts:
        file.seek(place)
        pieces.append(file.read(length))
    data = b"".join(pieces)
    if animation.kind == "gif":
        colours = animation.head
        flags = 0x80 | (len(colours) // 3).bit_length() - 2 if colours else 0
        size = struct.pack("<HH", frame.width, frame.height)
        clear = bytes((0x21, 0xF9, 4, 1, 0, 0, frame.clear, 0)) if frame.clear >= 0 else b""
        return b"".join((b"GIF89a", size, bytes((flags, 0, 0)), colours, clear, b",\0\0\0\0", data[5:], b";"))
    if animation.kind == "png":
        head = struct.pack(">II", frame.width, frame.height) + animation.head[:5]
        return b"".join(
            (
                PNG_START,
                png_chunk(b"IHDR", head),
                animation.head[5:],
                png_chunk(b"IDAT", data),
                png_chunk(b"IEND", b""),
            )
        )
    if animation.kind == "webp":
        if data[:4] == b"ALPH":
            data = (
                riff(b"VP8X", b"\x10\0\0\0" + three_bytes(frame.width - 1) + three_bytes(frame.height - 1))
                + data
            )
        return riff(b"RIFF", b"WEBP" + data + b"\0" * (len(data) & 1))
    raise Unusable("broken")


# --- New files ---


class Writer:
    """Puts frames into a new file, one after the other. ``add`` gets each as a complete small file of the same kind.

    ``size`` counts what is written, so that nobody has to look at the disk.
    """

    def __init__(self, file: BinaryIO, width: int, height: int, plays: int, profile: bytes = b"") -> None:
        self.file, self.width, self.height, self.plays, self.profile = file, width, height, plays, profile
        self.count = self.size = 0

    def put(self, data: bytes) -> None:
        self.file.write(data)
        self.size += len(data)

    def add(self, data: bytes, x: int, y: int, delay: int, after: int = KEEP) -> None:
        raise NotImplementedError

    def end(self) -> None:
        raise NotImplementedError


class GifWriter(Writer):
    def add(self, data: bytes, x: int, y: int, delay: int, after: int = KEEP) -> None:
        if not self.count:
            self.put(b"GIF89a" + struct.pack("<HH", self.width, self.height) + b"\0\0\0")
            if self.plays != 1:
                again = min(self.plays - 1, 65535) if self.plays else 0
                self.put(b"!\xff\x0bNETSCAPE2.0\x03\x01" + struct.pack("<H", again) + b"\0")
        flags, at = data[10], 13
        colours = b""
        if flags & 0x80:
            at += 3 << ((flags & 7) + 1)
            colours = data[13:at]
        clear = -1
        while (
            data[at] == 0x21
        ):  # The only thing that matters in front of the picture is the see-through colour.
            if data[at + 1] == 0xF9 and data[at + 3] & 1:
                clear = data[at + 6]
            at += 2
            while data[at]:
                at += data[at] + 1
            at += 1
        wide_high, local = data[at + 5 : at + 9], data[at + 9]
        rest = data[at + 10 : -1]
        if not local & 0x80:
            local = local & 0x40 | flags & 0x87
            rest = colours + rest
        marks = {KEEP: 1, CLEAR: 2, RESTORE: 3}[after] << 2 | (clear >= 0)
        self.put(struct.pack("<BBBBHBB", 0x21, 0xF9, 4, marks, min(delay // 10, 65535), max(clear, 0), 0))
        self.put(b"," + struct.pack("<HH", x, y) + wide_high + bytes((local,)) + rest)
        self.count += 1

    def end(self) -> None:
        self.put(b";")


class PngWriter(Writer):
    """All frames need the same kind of colours. The number of frames is written at the end, when it is known."""

    _order = 0

    def add(self, data: bytes, x: int, y: int, delay: int, after: int = KEEP) -> None:
        chunks: list[tuple[bytes, bytes]] = []
        at = 8
        while at < len(data):
            size, kind = struct.unpack_from(">I4s", data, at)
            chunks.append((kind, data[at + 8 : at + 8 + size]))
            at += 12 + size
        head = chunks[0][1]
        if not self.count:
            self.put(
                PNG_START + png_chunk(b"IHDR", head) + png_chunk(b"acTL", struct.pack(">II", 1, self.plays))
            )
            if self.profile:
                self.put(png_chunk(b"iCCP", b"ICC profile\0\0" + zlib.compress(self.profile)))
        self.put(png_chunk(b"fcTL", struct.pack(">I", self._order) + head[:8] + struct.pack(">IIHHBB", x, y, min(delay, 65535), 1000, after, 0)))  # fmt: skip
        self._order += 1
        for kind, content in chunks:
            if kind != b"IDAT":
                continue
            if self.count:
                self.put(png_chunk(b"fdAT", struct.pack(">I", self._order) + content))
                self._order += 1
            else:
                self.put(png_chunk(b"IDAT", content))
        self.count += 1

    def end(self) -> None:
        self.put(png_chunk(b"IEND", b""))
        self.file.seek(8 + 25)
        self.file.write(png_chunk(b"acTL", struct.pack(">II", self.count, self.plays)))
        self.file.seek(0, io.SEEK_END)


class WebpWriter(Writer):
    _see_through = False

    def add(self, data: bytes, x: int, y: int, delay: int, after: int = KEEP) -> None:
        if not self.count:
            self.put(b"\0" * 30)  # The beginning follows at the end, when the size is known.
            if self.profile:
                self.put(riff(b"ICCP", self.profile))
            self.put(riff(b"ANIM", struct.pack("<IH", 0, min(self.plays, 65535))))
        parts, at = [], 12
        width = height = 0
        while at + 8 <= len(data):
            kind, size = struct.unpack_from("<4sI", data, at)
            stop = at + 8 + size + (size & 1)
            if kind in {b"ALPH", b"VP8 ", b"VP8L"}:
                parts.append(data[at:stop])
                self._see_through |= kind == b"ALPH" or (kind == b"VP8L" and bool(data[at + 12] & 0x10))
            if kind in {b"VP8 ", b"VP8L"}:
                width, height = webp_size(kind, data[at + 8 : at + 18])
            at = stop
        head = b"".join(
            three_bytes(value) for value in (x // 2, y // 2, width - 1, height - 1, min(delay, 0xFFFFFF))
        )
        self.put(riff(b"ANMF", head + bytes((2 | (after == CLEAR),)) + b"".join(parts)))
        self.count += 1

    def end(self) -> None:
        flags = 2 | 0x10 * self._see_through | 0x20 * bool(self.profile)
        head = bytes((flags, 0, 0, 0)) + three_bytes(self.width - 1) + three_bytes(self.height - 1)
        self.file.seek(0)
        self.file.write(b"RIFF" + (self.size - 8).to_bytes(4, "little") + b"WEBP" + riff(b"VP8X", head))
        self.file.seek(0, io.SEEK_END)


WRITERS: dict[str, type[Writer]] = {"gif": GifWriter, "png": PngWriter, "webp": WebpWriter}
