# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""How moving pictures are stored: finds the frames in GIF, WebP, PNG and AVIF. animated_writing.py makes new files.

Nothing here opens a picture. ``scan`` only walks from block to block and learns how large every frame is and how long
it is shown. So a small file that would need gigabytes is refused before anything is unpacked. The frames themselves
are opened one at a time by animated_worker.py, each as a small file of its own that is made here.
"""

from __future__ import annotations

import io
import struct
import zlib
from collections.abc import Iterator
from dataclasses import dataclass, replace
from typing import BinaryIO

MAX_FILE = 200 * 1000**2
MAX_FRAMES = 5000
MAX_CANVAS = 16_800_000  # Points of one frame, such as 4096 x 4096.
MAX_SIDE = 16383  # The longest that a WebP can have.
MAX_POINTS = 1_500_000_000  # Width x height x frames, such as 720 frames in Full HD.
MAX_LENGTH = 3600 * 1000  # Milliseconds for one round.
MAX_STEPS = 2_000_000  # Blocks in a file. A GIF needs one for every 255 bytes.
MAX_PROFILE = 1024 * 1024
MAX_HEAD = 16 * 1024**2  # The part of an AVIF that says where everything is.
# Browsers show pictures that ask for 10 milliseconds or less for 100. Everybody who makes them relies on that.
TOO_SHORT, INSTEAD = 10, 100
FOREVER = 0
KEEP, CLEAR, RESTORE = 0, 1, 2  # What happens to the place of a frame when its time is over.
PNG_START = b"\x89PNG\r\n\x1a\n"


class Unusable(Exception):
    """The file cannot be used. The text is a code for animated.py."""


@dataclass(frozen=True)
class Frame:
    """One stored frame. It often covers only the part of the picture that changes."""

    x: int
    y: int
    width: int
    height: int
    delay: int  # Milliseconds, as browsers show it.
    parts: tuple[tuple[int, int], ...]  # Where its data is in the file: place and length.
    after: int = KEEP
    over: bool = True  # Drawn over what is there, or in place of it.
    clear: int = -1  # GIF only: the colour that is see-through.

    @property
    def place(self) -> tuple[int, int, int, int]:
        return self.x, self.y, self.x + self.width, self.y + self.height


@dataclass(frozen=True)
class Animation:
    kind: str  # gif, webp, png or avif
    width: int
    height: int
    frames: tuple[Frame, ...]
    plays: int  # How often it is shown. 0 is for ever.
    see_through: bool  # Whether it can have see-through parts. Not sure without opening it.
    head: bytes = b""  # What every frame needs: the colours of a GIF, or the settings of a PNG.
    profile: bytes = b""

    @property
    def length(self) -> int:
        return sum(frame.delay for frame in self.frames)


def shown_for(milliseconds: float) -> int:
    whole = round(milliseconds)
    return INSTEAD if whole <= TOO_SHORT else whole


def check_size(width: int, height: int, frames: int) -> None:
    """Refuse what would need too much work. Called with what a file announces, before anything of it is opened."""
    if width < 1 or height < 1:
        raise Unusable("broken")
    if width > MAX_SIDE or height > MAX_SIDE or width * height > MAX_CANVAS:
        raise Unusable("large")
    if frames > MAX_FRAMES:
        raise Unusable("many")
    if width * height * frames > MAX_POINTS:
        raise Unusable("much")


class _Reader:
    """Reads a file from the beginning, and refuses to go further than it is long."""

    def __init__(self, file: BinaryIO) -> None:
        self.size = file.seek(0, io.SEEK_END)
        file.seek(0)
        self._file = file
        self._steps = 0

    @property
    def at(self) -> int:
        return self._file.tell()

    def check_file(self) -> None:
        """Called once it is clear that this is a moving picture. Others may be larger."""
        if self.size > MAX_FILE:
            raise Unusable("file")

    def step(self) -> None:
        self._steps += 1
        if self._steps > MAX_STEPS:
            raise Unusable("many")

    def take(self, count: int) -> bytes:
        data = self._file.read(count)
        if len(data) != count:
            raise Unusable("broken")
        return data

    def maybe(self, count: int) -> bytes:
        return self._file.read(count)

    def skip(self, count: int) -> None:
        self._file.seek(count, io.SEEK_CUR)

    def go(self, place: int) -> None:
        if not 0 <= place <= self.size:
            raise Unusable("broken")
        self._file.seek(place)

    def number(self) -> int:
        return int.from_bytes(self.take(2), "little")


class _Frames:
    """Collects frames and stops as soon as there are too many."""

    def __init__(self, width: int, height: int) -> None:
        self.width, self.height = width, height
        self.found: list[Frame] = []
        self._length = self._points = 0
        check_size(width, height, 1)

    def add(self, frame: Frame) -> None:
        self.found.append(frame)
        self._length += frame.delay
        check_size(self.width, self.height, len(self.found))
        # A GIF may announce a tiny picture and then bring large frames that lie outside of it.
        self._points += max(self.width * self.height, frame.width * frame.height)
        if self._points > MAX_POINTS:
            raise Unusable("much")
        if self._length > MAX_LENGTH:
            raise Unusable("long")


def scan(file: BinaryIO) -> Animation | None:
    """Return what a file contains, or None if it is no moving picture. Raises Unusable."""
    reader = _Reader(file)
    head = reader.maybe(32)
    reader.go(0)
    try:
        if head[:6] in {b"GIF87a", b"GIF89a"}:
            found = _scan_gif(reader)
        elif head[:8] == PNG_START:
            found = _scan_png(reader)
        elif head[:4] == b"RIFF" and head[8:12] == b"WEBP":
            found = _scan_webp(reader)
        elif head[4:8] == b"ftyp" and (head[8:12] == b"avis" or b"avis" in head[16:]):
            found = _scan_avif(reader)
        else:
            return None
    except (IndexError, struct.error, zlib.error, OverflowError) as exc:
        raise Unusable("broken") from exc
    if found is None or len(found.frames) < 2:
        return None
    reader.check_file()
    whole = (0, 0, found.width, found.height)
    holes = found.frames[0].place != whole or any(frame.after == CLEAR for frame in found.frames)
    return replace(found, see_through=found.see_through or holes)


# --- GIF ---


def _pass_blocks(reader: _Reader) -> None:
    while size := reader.take(1)[0]:
        reader.step()
        reader.skip(size)


def _scan_gif(reader: _Reader) -> Animation | None:
    reader.skip(6)
    width, height = reader.number(), reader.number()
    flags = reader.take(3)[0]
    colours = reader.take(3 << ((flags & 7) + 1)) if flags & 0x80 else b""
    frames: _Frames | None = None
    plays, delay, after, clear, see_through = 1, 0, KEEP, -1, False
    while kind := reader.maybe(1):
        reader.step()
        if kind == b"\0":  # Some programs leave an empty block between frames.
            continue
        if kind == b"!":
            label = reader.take(1)[0]
            if label == 0xF9:
                size = reader.take(1)[0]
                block = reader.take(size)
                if size < 4:
                    raise Unusable("broken")
                after = {2: CLEAR, 3: RESTORE}.get(block[0] >> 2 & 7, KEEP)
                clear = block[3] if block[0] & 1 else -1
                delay = int.from_bytes(block[1:3], "little") * 10
            elif label == 0xFF:
                size = reader.take(1)[0]
                name = reader.take(size)
                if name in {b"NETSCAPE2.0", b"ANIMEXTS1.0"}:
                    size = reader.take(1)[0]
                    block = reader.take(size)
                    if size >= 3 and block[0] == 1:
                        again = int.from_bytes(block[1:3], "little")
                        plays = again + 1 if again else FOREVER
                    if not size:
                        continue
                elif not size:
                    continue
            _pass_blocks(reader)
        elif kind == b",":
            begin = reader.at - 1
            x, y, wide, high = (reader.number() for _ in range(4))
            flags = reader.take(1)[0]
            if flags & 0x80:
                reader.skip(3 << ((flags & 7) + 1))
            reader.skip(1)
            if frames is None:  # Browsers make room for a first frame that is larger than announced.
                frames = _Frames(max(width, x + wide), max(height, y + high))
            check_size(wide, high, 1)
            _pass_blocks(reader)
            see_through |= clear >= 0
            part = ((begin, reader.at - begin),)
            frames.add(Frame(x, y, wide, high, shown_for(delay), part, after, True, clear))
            delay, after, clear = 0, KEEP, -1
        else:  # The end, or something that no browser reads either.
            break
    if frames is None or reader.at > reader.size:
        raise Unusable("broken")
    return Animation("gif", frames.width, frames.height, tuple(frames.found), plays, see_through, colours)


# --- PNG ---


def _scan_png(reader: _Reader) -> Animation | None:
    reader.skip(8)
    frames: _Frames | None = None
    announced = plays = number = 0
    head = colours = clear = profile = b""
    waiting: Frame | None = None
    parts: list[tuple[int, int]] = []

    def finish() -> None:
        if waiting is not None and frames is not None:
            if not parts:
                raise Unusable("broken")
            frames.add(replace(waiting, parts=tuple(parts)))
            parts.clear()

    while True:
        reader.step()
        size, kind = struct.unpack(">I4s", reader.take(8))
        begin = reader.at
        if size > reader.size - begin - 4:
            raise Unusable("broken")
        if (kind == b"IHDR") == bool(head):
            raise Unusable("broken")
        if kind == b"IDAT" and not announced:
            return None  # An ordinary picture. The rest does not matter.
        data = reader.take(size)
        if reader.take(4) != struct.pack(">I", zlib.crc32(kind + data)) and (announced or kind == b"acTL"):
            raise Unusable("broken")
        if kind == b"IHDR":
            width, height = struct.unpack_from(">II", data)
            head = data[8:13]
        elif kind == b"acTL":
            announced, plays = struct.unpack(">II", data)
            reader.check_file()
            frames = _Frames(width, height)
            check_size(width, height, announced)
        elif kind == b"PLTE":
            colours = data
        elif kind == b"tRNS":
            clear = data
        elif kind == b"iCCP":
            profile = _unpacked_profile(data)
        elif kind == b"fcTL" and frames is not None:
            finish()
            order, wide, high, x, y, above, below, after, blend = struct.unpack(">IIIIIHHBB", data)
            if order != number or x + wide > width or y + high > height or after > 2 or blend > 1:
                raise Unusable("broken")
            check_size(wide, high, 1)
            number += 1
            time = above * 1000 / (below or 100)
            waiting = Frame(x, y, wide, high, shown_for(time), (), after, bool(blend))
        elif kind == b"IDAT" and waiting is not None:
            if (waiting.width, waiting.height) != (width, height):
                raise Unusable("broken")
            parts.append((begin, size))
        elif kind == b"fdAT":
            if waiting is None or size < 4 or data[:4] != struct.pack(">I", number):
                raise Unusable("broken")
            number += 1
            parts.append((begin + 4, size - 4))
        elif kind == b"IEND":
            finish()
            break
    if frames is None:
        return None
    if len(frames.found) != announced:
        raise Unusable("broken")
    see_through = head[1] in {4, 6} or bool(clear)
    needed = head + b"".join(
        png_chunk(name, data) for name, data in ((b"PLTE", colours), (b"tRNS", clear)) if data
    )
    return Animation("png", width, height, tuple(frames.found), plays, see_through, needed, profile)


def _unpacked_profile(data: bytes) -> bytes:
    _name, _, packed = data.partition(b"\0")
    engine = zlib.decompressobj()
    profile = engine.decompress(packed[1:], MAX_PROFILE)
    return b"" if engine.unconsumed_tail or not engine.eof else profile


def png_chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


# --- WebP ---


def webp_size(kind: bytes, data: bytes) -> tuple[int, int]:
    """The size that the first bytes of the picture itself say."""
    if kind == b"VP8L":
        bits = int.from_bytes(data[1:5], "little")
        return (bits & 0x3FFF) + 1, (bits >> 14 & 0x3FFF) + 1
    width, height = struct.unpack_from("<HH", data, 6)
    return width & 0x3FFF, height & 0x3FFF


def _scan_webp(reader: _Reader) -> Animation | None:
    reader.skip(4)
    end = 8 + int.from_bytes(reader.take(4), "little")
    reader.skip(4)
    kind, size = struct.unpack("<4sI", reader.take(8))
    if kind != b"VP8X" or size < 10:
        return None
    data = reader.take(10)
    if not data[0] & 2:
        return None
    if end > reader.size:
        raise Unusable("broken")
    width, height = (int.from_bytes(data[at : at + 3], "little") + 1 for at in (4, 7))
    reader.skip(size - 10 + (size & 1))
    frames, plays, profile = _Frames(width, height), FOREVER, b""
    while reader.at + 8 <= end:
        reader.step()
        kind, size = struct.unpack("<4sI", reader.take(8))
        begin = reader.at
        if size > end - begin:
            raise Unusable("broken")
        if kind == b"ANIM":
            plays = struct.unpack("<IH", reader.take(6))[1]
        elif kind == b"ICCP" and size <= MAX_PROFILE:
            profile = reader.take(size)
        elif kind == b"ANMF":
            frames.add(_webp_frame(reader, begin + size, width, height))
        reader.go(min(begin + size + (size & 1), reader.size))
    return Animation("webp", width, height, tuple(frames.found), plays, bool(data[0] & 0x10), b"", profile)


def _webp_frame(reader: _Reader, end: int, width: int, height: int) -> Frame:
    head = reader.take(16)
    x, y, wide, high, delay = (int.from_bytes(head[at : at + 3], "little") for at in (0, 3, 6, 9, 12))
    x, y, wide, high = 2 * x, 2 * y, wide + 1, high + 1
    if x + wide > width or y + high > height:
        raise Unusable("broken")
    parts: list[tuple[int, int]] = []
    while reader.at + 8 <= end:
        reader.step()
        begin = reader.at
        kind, size = struct.unpack("<4sI", reader.take(8))
        if size > end - begin - 8:
            raise Unusable("broken")
        if kind == b"ALPH" and not parts:
            parts.append((begin, 8 + size + (size & 1)))
        elif kind in {b"VP8 ", b"VP8L"}:
            if webp_size(kind, reader.take(min(size, 10))) != (wide, high):
                raise Unusable("broken")
            parts.append((begin, 8 + size))
            after = CLEAR if head[15] & 1 else KEEP
            return Frame(x, y, wide, high, shown_for(delay), tuple(parts), after, not head[15] & 2)
        reader.go(min(begin + 8 + size + (size & 1), end))
    raise Unusable("broken")


# --- AVIF ---


def _boxes(data: bytes, begin: int, end: int) -> Iterator[tuple[bytes, int, int]]:
    while begin + 8 <= end:
        size, kind = struct.unpack_from(">I4s", data, begin)
        inside = begin + 8
        if size == 1:
            size = struct.unpack_from(">Q", data, inside)[0]
            inside += 8
        size = size or end - begin
        if size < inside - begin or begin + size > end:
            raise Unusable("broken")
        yield kind, inside, begin + size
        begin += size


def _find(data: bytes, begin: int, end: int, *path: bytes) -> tuple[int, int] | None:
    for kind, inside, stop in _boxes(data, begin, end):
        if kind == path[0]:
            return _find(data, inside, stop, *path[1:]) if path[1:] else (inside, stop)
    return None


def _scan_avif(reader: _Reader) -> Animation | None:
    """An AVIF with several pictures is a small film. Only its list of times is read here."""
    found = None
    while reader.at + 8 <= reader.size:
        reader.step()
        begin = reader.at
        size, kind = struct.unpack(">I4s", reader.take(8))
        if size == 1:
            size = struct.unpack(">Q", reader.take(8))[0]
        size = size or reader.size - begin
        if size < 8 or begin + size > reader.size:
            raise Unusable("broken")
        if kind == b"moov" and found is None:
            if size > MAX_HEAD:
                raise Unusable("many")
            found = _avif_film(reader.take(begin + size - reader.at))
        reader.go(begin + size)  # To the end, because a file that is cut off has no frames there.
    return found


def _avif_film(data: bytes) -> Animation | None:
    for kind, begin, end in _boxes(data, 0, len(data)):
        handler = _find(data, begin, end, b"mdia", b"hdlr") if kind == b"trak" else None
        if handler is None or data[handler[0] + 8 : handler[0] + 12] != b"pict":
            continue
        track = _find(data, begin, end, b"tkhd")
        clock = _find(data, begin, end, b"mdia", b"mdhd")
        times = _find(data, begin, end, b"mdia", b"minf", b"stbl", b"stts")
        if not track or not clock or not times:
            raise Unusable("broken")
        width, height = (side >> 16 for side in struct.unpack_from(">II", data, track[1] - 8))
        frames = _Frames(width, height)
        scale = struct.unpack_from(">I", data, clock[0] + (20 if data[clock[0]] else 12))[0] or 1
        entries = struct.unpack_from(">I", data, times[0] + 4)[0]
        for number in range(min(entries, MAX_FRAMES + 1)):
            count, length = struct.unpack_from(">II", data, times[0] + 8 + 8 * number)
            check_size(width, height, len(frames.found) + count)
            for _ in range(count):
                frames.add(Frame(0, 0, width, height, shown_for(length * 1000 / scale), (), KEEP, False))
        return Animation(
            "avif", width, height, tuple(frames.found), _avif_plays(data, begin, end, track[0]), True
        )
    return None


def _avif_plays(data: bytes, begin: int, end: int, track: int) -> int:
    """A film that is longer than its only part repeats it."""
    edits = _find(data, begin, end, b"edts", b"elst")
    if edits is None or not data[edits[0] + 3] & 1:
        return 1 if edits else FOREVER
    wide = ">Q" if data[edits[0]] else ">I"
    whole = struct.unpack_from(wide, data, track + (28 if data[track] else 20))[0]
    part = struct.unpack_from(wide, data, edits[0] + 8)[0]
    if whole >= (1 << 8 * struct.calcsize(wide)) - 1 or not part:
        return FOREVER
    return max(1, min(round(whole / part), 65535))
