# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The two ways in which texts are packed inside of MOBI files."""

from __future__ import annotations

import struct

from veil.core.media.picture_worker import Refused

MAX_RECORD = 1024**2  # An honest one unpacks to 4096 bytes.
MAX_NESTED = 32


def unpack_palm(data: bytes) -> bytes:
    """The simple way: letters, spaces with a letter, and repetitions of what was there before."""
    out = bytearray()
    at = 0
    while at < len(data):
        code = data[at]
        at += 1
        if 1 <= code <= 8:
            out += data[at : at + code]
            at += code
        elif code < 0x80:
            out.append(code)
        elif code >= 0xC0:
            out += bytes((0x20, code ^ 0x80))
        elif at < len(data):
            both = (code << 8) | data[at]
            at += 1
            back, count = (both >> 3) & 0x7FF, (both & 7) + 3
            if not 0 < back <= len(out):
                raise Refused("broken")
            for _ in range(count):
                out.append(out[-back])
    return bytes(out)


class Huffman:
    """The other way: a dictionary of phrases, whose numbers are short if they are used a lot."""

    def __init__(self, records: list[bytes]) -> None:
        codes, *books = records
        if codes[:4] != b"HUFF":
            raise Refused("broken")
        quick, slow = struct.unpack_from(">LL", codes, 8)
        self._quick = []
        for value in struct.unpack_from(">256L", codes, quick):
            size = value & 0x1F
            if not size:
                raise Refused("broken")
            self._quick.append((size, value & 0x80, (((value >> 8) + 1) << (32 - size)) - 1))
        limits = struct.unpack_from(">64L", codes, slow)
        self._least = [0, *(limits[2 * at] << (31 - at) for at in range(32))]
        self._most = [0, *(((limits[2 * at + 1] + 1) << (31 - at)) - 1 for at in range(32))]
        self._phrases: list[tuple[bytes, bool] | None] = []
        for book in books:
            if book[:4] != b"CDIC":
                raise Refused("broken")
            total, bits = struct.unpack_from(">LL", book, 8)
            count = min(1 << min(bits, 16), total - len(self._phrases))
            for (offset,) in struct.iter_unpack(">H", book[16 : 16 + 2 * max(count, 0)]):
                (size,) = struct.unpack_from(">H", book, 16 + offset)
                self._phrases.append((book[18 + offset : 18 + offset + (size & 0x7FFF)], bool(size & 0x8000)))

    def unpack(self, data: bytes, depth: int = 0) -> bytes:
        if depth > MAX_NESTED:
            raise Refused("broken")
        out = bytearray()
        left = len(data) * 8
        whole = int.from_bytes(data, "big") << 32
        place = left  # Of the next 32 bits, from the end.
        while left > 0:
            code = (whole >> place) & 0xFFFFFFFF
            size, ends, most = self._quick[code >> 24]
            if not ends:
                while size < 32 and code < self._least[size]:
                    size += 1
                most = self._most[size]
            place -= size
            left -= size
            if left < 0:
                break
            number = (most - code) >> (32 - size)
            phrase = self._phrases[number] if 0 <= number < len(self._phrases) else None
            if phrase is None:  # Also a phrase that contains itself.
                raise Refused("broken")
            words, plain = phrase
            if not plain:
                self._phrases[number] = None
                words = self.unpack(words, depth + 1)
                self._phrases[number] = (words, True)
            out += words
            if len(out) > MAX_RECORD:
                raise Refused("large")
        return bytes(out)
