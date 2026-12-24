# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Takes everything out of a picture file that is not the picture, without encoding it again.

Files of pictures are chains of parts. Only parts from the lists here are copied: what is needed to show the
picture or its movement, and its colours. Everything else is left out, also what nobody knows and what comes
after the end. This file reads strange bytes, so it runs in the helper process of the pictures.
"""

from __future__ import annotations

import struct
import zlib
from collections.abc import Iterator
from dataclasses import dataclass


class Strange(ValueError):
    """The file is not built as it should be."""


@dataclass(frozen=True)
class Notes:
    """What a new file says about itself. Empty parts are left out."""

    exif: bytes = b""  # Without the word in front that some formats have.
    xmp: bytes = b""
    texts: tuple[tuple[str, str], ...] = ()  # For PNG.
    comment: str = ""  # For GIF.


# --- JPEG ---

_JPEG_EXIF, _JPEG_XMP = b"Exif\0\0", b"http://ns.adobe.com/xap/1.0/\0"
MOST_SEGMENT = 65533
_ALONE = {0x01, *range(0xD0, 0xD8)}  # Markers without a length.


def _segment(marker: int, data: bytes) -> bytes:
    if len(data) > MOST_SEGMENT:
        raise Strange("too long")
    return bytes((0xFF, marker)) + struct.pack(">H", len(data) + 2) + data


def _keeps_jpeg(marker: int, data: bytes) -> bytes:
    """Return a part as it may stay, or nothing."""
    if marker == 0xE0:  # The beginning of a JFIF file, without its small picture.
        return _segment(marker, data[:12] + b"\0\0") if data[:5] == b"JFIF\0" and len(data) >= 14 else b""
    if marker == 0xE2:  # The colours. The same place is used for more pictures and depth.
        return _segment(marker, data) if data[:12] == b"ICC_PROFILE\0" else b""
    if marker == 0xEE:  # How colours are stored.
        return _segment(marker, data[:12]) if data[:5] == b"Adobe" and len(data) >= 12 else b""
    if marker >= 0xE0:  # All other notes, comments and whatever comes in the future.
        return b""
    return _segment(marker, data)


def _end_of_scan(data: bytes, at: int) -> int:
    """Return where the next real marker is after the compressed part of a picture."""
    while (at := data.find(b"\xff", at)) >= 0 and at + 1 < len(data):
        if data[at + 1] != 0 and data[at + 1] != 0xFF and not 0xD0 <= data[at + 1] <= 0xD7:
            return at
        at += 1 if data[at + 1] == 0xFF else 2
    raise Strange("no end")


def clean_jpeg(data: bytes, notes: Notes) -> bytes:
    if data[:2] != b"\xff\xd8":
        raise Strange("no JPEG")
    head, found = [b"\xff\xd8"], list[bytes]()
    at, scans = 2, 0
    while True:
        while data[at : at + 1] == b"\xff" and data[at + 1 : at + 2] == b"\xff":
            at += 1
        if len(data) < at + 2 or data[at] != 0xFF:
            raise Strange("no marker")
        marker, at = data[at + 1], at + 2
        if marker == 0xD9:
            break
        if marker in _ALONE:
            continue
        if marker in {0x00, 0xD8} or len(data) < at + 2:
            raise Strange("no part")
        length = struct.unpack(">H", data[at : at + 2])[0]
        body = data[at + 2 : at + length]
        if length < 2 or len(body) != length - 2:
            raise Strange("too short")
        at += length
        kept = _keeps_jpeg(marker, body)
        if marker == 0xE0 and not found and len(head) == 1 and kept:
            head.append(kept)
        else:
            found.append(kept)
        if marker == 0xDA:
            scans += 1
            end = _end_of_scan(data, at)
            found.append(data[at:end])
            at = end
    if not scans:
        raise Strange("no picture")
    if notes.exif:
        head.append(_segment(0xE1, _JPEG_EXIF + notes.exif))
    if notes.xmp:
        head.append(_segment(0xE1, _JPEG_XMP + notes.xmp))
    return b"".join([*head, *found, b"\xff\xd9"])


# --- PNG and moving PNG ---

_PNG = b"\x89PNG\r\n\x1a\n"
_PNG_KEEPS = {
    b"IHDR", b"PLTE", b"IDAT", b"IEND", b"tRNS", b"gAMA", b"cHRM", b"sRGB", b"iCCP", b"sBIT", b"bKGD", b"hIST",
    b"pHYs", b"sPLT", b"cICP", b"mDCV", b"mDCv", b"cLLI", b"cLLi", b"acTL", b"fcTL", b"fdAT",
}  # fmt: skip


def _chunk(name: bytes, body: bytes) -> bytes:
    return struct.pack(">I", len(body)) + name + body + struct.pack(">I", zlib.crc32(name + body))


def _png_text(name: str, text: str) -> bytes:
    return _chunk(b"iTXt", name.encode("latin-1")[:79] + b"\0\0\0\0\0" + text.encode())


def clean_png(data: bytes, notes: Notes) -> bytes:
    if data[:8] != _PNG:
        raise Strange("no PNG")
    result, at = [_PNG], 8
    while True:
        if len(data) < at + 12:
            raise Strange("too short")
        length, name = struct.unpack(">I", data[at : at + 4])[0], data[at + 4 : at + 8]
        end = at + 12 + length
        if end > len(data) or (at == 8) != (name == b"IHDR"):
            raise Strange("too short")
        if name == b"IEND":
            break
        if name in _PNG_KEEPS:
            result.append(data[at:end])
        if name == b"IHDR":
            result += [_png_text(title, text) for title, text in notes.texts]
            if notes.xmp:
                result.append(_png_text("XML:com.adobe.xmp", notes.xmp.decode()))
            if notes.exif:
                result.append(_chunk(b"eXIf", notes.exif))
        at = end
    return b"".join([*result, _chunk(b"IEND", b"")])


# --- WebP ---

_WEBP_FRAME = {b"ALPH", b"VP8 ", b"VP8L"}
_WEBP_KEEPS = {*_WEBP_FRAME, b"VP8X", b"ICCP", b"ANIM", b"ANMF"}


def _riff(name: bytes, body: bytes) -> bytes:
    return name + struct.pack("<I", len(body)) + body + b"\0" * (len(body) % 2)


def _riff_parts(data: bytes) -> Iterator[tuple[bytes, bytes]]:
    at = 0
    while at + 8 <= len(data):
        name, length = data[at : at + 4], struct.unpack("<I", data[at + 4 : at + 8])[0]
        body = data[at + 8 : at + 8 + length]
        if len(body) != length:
            raise Strange("too short")
        yield name, body
        at += 8 + length + length % 2


def clean_webp(data: bytes, notes: Notes, size: tuple[int, int], see_through: bool) -> bytes:
    """``size`` and ``see_through`` are needed for simple files, which have no place for notes at first."""
    if data[:4] != b"RIFF" or data[8:12] != b"WEBP" or len(data) < 12:
        raise Strange("no WebP")
    inside = data[12 : 8 + struct.unpack("<I", data[4:8])[0]]  # Nothing after the end.
    parts = []
    for name, body in _riff_parts(inside):
        if name == b"ANMF":  # A single picture of a moving one has parts of its own.
            body = body[:16] + b"".join(
                _riff(*part) for part in _riff_parts(body[16:]) if part[0] in _WEBP_FRAME
            )
        if name in _WEBP_KEEPS:
            parts.append((name, body))
    if not any(name in _WEBP_FRAME | {b"ANMF"} for name, _body in parts):
        raise Strange("no picture")
    if parts[0][0] != b"VP8X" and (notes.exif or notes.xmp):
        width, height = size
        flags = (0x10 if see_through else 0) | (0x20 if any(name == b"ICCP" for name, _ in parts) else 0)
        ends = struct.pack("<I", width - 1)[:3] + struct.pack("<I", height - 1)[:3]
        parts.insert(0, (b"VP8X", bytes((flags, 0, 0, 0)) + ends))
    if parts[0][0] == b"VP8X":
        body = parts[0][1]
        if len(body) < 10:
            raise Strange("too short")
        flags = body[0] & ~0x0C | (0x08 if notes.exif else 0) | (0x04 if notes.xmp else 0)
        parts[0] = (b"VP8X", bytes((flags,)) + body[1:10])
        parts += [(b"EXIF", notes.exif)] if notes.exif else []
        parts += [(b"XMP ", notes.xmp)] if notes.xmp else []
    body = b"WEBP" + b"".join(_riff(*part) for part in parts)
    return b"RIFF" + struct.pack("<I", len(body)) + body


# --- GIF ---

_GIF_KEEPS = {b"NETSCAPE2.0", b"ANIMEXTS1.0"}  # How often the movement is repeated.


def _blocks(data: bytes, at: int) -> int:
    """Return where a chain of small blocks ends."""
    while True:
        if at >= len(data):
            raise Strange("too short")
        length = data[at]
        at += 1 + length
        if not length:
            return at


def clean_gif(data: bytes, notes: Notes) -> bytes:
    if data[:6] not in {b"GIF87a", b"GIF89a"} or len(data) < 13:
        raise Strange("no GIF")
    at = 13 + (3 << ((data[10] & 7) + 1) if data[10] & 0x80 else 0)
    result, pictures = [b"GIF89a", data[6:at]], 0
    text = notes.comment.encode()
    if text:
        pieces = [text[start : start + 255] for start in range(0, len(text), 255)]
        result.append(b"\x21\xfe" + b"".join(bytes((len(piece),)) + piece for piece in pieces) + b"\0")
    while True:
        kind = data[at : at + 1]
        if kind == b"\x3b":
            break
        if kind == b"\x21":
            end = _blocks(data, at + 2)
            label = data[at + 1 : at + 2]
            if label == b"\xf9":  # Times and see-through places.
                result.append(data[at:end])
            elif (
                label == b"\xff"
                and data[at + 3 : at + 14] in _GIF_KEEPS
                and data[at + 14 : at + 15] == b"\x03"
            ):
                result.append(data[at : at + 18] + b"\0")
        elif kind == b"\x2c" and len(data) > at + 10:
            table = 3 << ((data[at + 9] & 7) + 1) if data[at + 9] & 0x80 else 0
            end = _blocks(data, at + 11 + table)
            result.append(data[at:end])
            pictures += 1
        else:
            raise Strange("no part")
        at = end
    if not pictures:
        raise Strange("no picture")
    return b"".join([*result, b"\x3b"])
