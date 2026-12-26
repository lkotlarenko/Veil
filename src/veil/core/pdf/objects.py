# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Reads and writes the objects of a PDF that PDFium has just saved.

PDFium writes every object plainly, one after another, with a simple table. This is a reader for that form only:
everything else is refused. The content of the file stays on the disk, and only the descriptions are in memory.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable, Iterator
from typing import Any, Protocol

MAX_OBJECTS = 1_000_000
MAX_DEPTH = 80
MAX_TEXT = 32 * 1024**2  # Of one description without its stream.
_TOKEN = re.compile(
    rb"[\x00\t\n\f\r ]*(?:(<<)|(>>)|(\[)|(\])|/([^\x00\t\n\f\r ()<>\[\]{}/%]*)|(\d+)[\x00\t\n\f\r ]+(\d+)[\x00\t\n\f\r ]+R(?![^\x00\t\n\f\r ()<>\[\]{}/%])"
    rb"|(<[0-9A-Fa-f\x00\t\n\f\r ]*>)|(\()|([^\x00\t\n\f\r ()<>\[\]{}/%]+))"
)
_TEXT = re.compile(rb"[^()\\]*(?:\\.[^()\\]*)*", re.DOTALL)
_ESCAPE = re.compile(rb"#([0-9A-Fa-f]{2})")


class Unreadable(ValueError):
    """The file does not have the expected form."""


class Name(bytes):
    """A name such as ``/Type``, without the slash and with its escapes resolved."""


class Ref(int):
    """The number of another object."""


# A value is a dict, a list, a Name, a Ref, or the bytes of a number, a text or a word such as ``true``.
Value = Any


class Data(Protocol):
    """The bytes of the file, usually mapped from the disk."""

    def __getitem__(self, part: slice, /) -> bytes: ...

    def __len__(self) -> int: ...

    def find(self, sub: bytes, start: int = ..., end: int = ..., /) -> int: ...

    def rfind(self, sub: bytes, start: int = ..., end: int = ..., /) -> int: ...


def parse(text: bytes, at: int = 0, depth: int = 0) -> tuple[Value, int]:
    """Read one value. Return it with the place behind it."""
    if depth > MAX_DEPTH:
        raise Unreadable("too deep")
    found = _TOKEN.match(text, at)
    if found is None:
        raise Unreadable("no value")
    at = found.end()
    kind = found.lastindex
    if kind == 1:
        entries: dict[bytes, Value] = {}
        while True:
            found = _TOKEN.match(text, at)
            if found is None:
                raise Unreadable("open dictionary")
            if found.lastindex == 2:
                return entries, found.end()
            if found.lastindex != 5:
                raise Unreadable("no key")
            entries[_plain(found[5])], at = parse(text, found.end(), depth + 1)
    if kind == 3:
        items: list[Value] = []
        while True:
            found = _TOKEN.match(text, at)
            if found is None:
                raise Unreadable("open list")
            if found.lastindex == 4:
                return items, found.end()
            item, at = parse(text, at, depth + 1)
            items.append(item)
    if kind == 5:
        return Name(_plain(found[5])), at
    if kind == 7:
        return Ref(found[6]), at
    if kind in (8, 10):
        return found[0].strip(b"\0\t\n\f\r "), at
    if kind == 9:
        end = _end_of_text(text, at)
        return text[at - 1 : end], end
    raise Unreadable("unexpected end")


def _plain(name: bytes) -> bytes:
    return _ESCAPE.sub(lambda found: bytes([int(found[1], 16)]), name) if b"#" in name else bytes(name)


def _end_of_text(text: bytes, at: int) -> int:
    """Find the end of a text in brackets. Brackets inside of it come in pairs or are marked."""
    level = 1
    while True:
        found = _TEXT.match(text, at)
        at = found.end() if found else at
        sign = text[at : at + 1]
        if sign == b"(":
            level += 1
        elif sign == b")":
            level -= 1
        else:
            raise Unreadable("open text")
        at += 1
        if not level:
            return at


def show(value: Value) -> bytes:
    """Write a value the way it is written in a file."""
    if isinstance(value, dict):
        return b"<<" + b"".join(_name(key) + b" " + show(item) for key, item in value.items()) + b">>"
    if isinstance(value, list):
        return b"[" + b" ".join(show(item) for item in value) + b"]"
    if isinstance(value, Name):
        return _name(value)
    if isinstance(value, Ref):
        return b"%d 0 R" % value
    return bytes(value)


def _name(name: bytes) -> bytes:
    return b"/" + b"".join(
        bytes([sign]) if 33 <= sign <= 126 and sign not in b"()<>[]{}/%#" else b"#%02X" % sign
        for sign in name
    )


class Objects:
    """All objects of a file that PDFium saved."""

    def __init__(self, data: Data) -> None:
        self._data = data
        self.root = Ref(0)
        self._places: dict[int, int] = {}
        self._streams: dict[int, tuple[int, int]] = {}
        self._changed: dict[int, bytes] = {}
        self.values: dict[int, Value] = {}
        self._read_table()
        for number, place in self._places.items():
            self.values[number] = self._read(number, place)

    def _read_table(self) -> None:
        data = self._data
        tail = max(0, len(data) - 2048)
        mark = data.rfind(b"startxref", tail)
        if mark < 0:
            raise Unreadable("no table")
        try:
            start = int(data[mark + 9 : mark + 40].split()[0])
        except (IndexError, ValueError):
            raise Unreadable("no table") from None
        trailer = data.find(b"trailer", start)
        if data[start : start + 4] != b"xref" or trailer < 0:
            raise Unreadable("no table")
        if trailer - start > MAX_OBJECTS * 21:
            raise Unreadable("too many objects")
        words = data[start + 4 : trailer].split()
        at = 0
        while at + 1 < len(words):
            first, count = int(words[at]), int(words[at + 1])
            at += 2
            if at + count * 3 > len(words):
                raise Unreadable("short table")
            for number in range(first, first + count):
                if words[at + 2] == b"n":
                    self._places[number] = int(words[at])
                at += 3
        value, _ = parse(data[trailer + 7 : mark])
        if not isinstance(value, dict) or not isinstance(value.get(b"Root"), Ref):
            raise Unreadable("no root")
        if b"Encrypt" in value:
            raise Unreadable("encrypted")
        self.root = value[b"Root"]

    def _read(self, number: int, place: int) -> Value:
        data = self._data
        head = data[place : place + 32].split(None, 3)
        if len(head) < 3 or head[0] != b"%d" % number or not head[2].startswith(b"obj"):
            raise Unreadable("wrong place")
        start = data.find(b"obj", place) + 3
        size = 4096
        while True:  # Most descriptions are short, so a small part is enough.
            part = data[start : start + size]
            try:
                value, end = parse(part)
                if end + 16 <= len(part) or start + size >= len(data):
                    break
            except Unreadable:
                if start + size >= len(data) or size >= MAX_TEXT:
                    raise
            size *= 8
        rest = part[end : end + 16].lstrip(b"\r\n \t")
        if rest.startswith(b"stream"):
            if not isinstance(value, dict):
                raise Unreadable("stream without description")
            try:
                length = int(value.get(b"Length", b""))
            except (TypeError, ValueError):
                raise Unreadable("stream without length") from None
            begin = data.find(b"stream", start + end) + 6
            begin += 2 if data[begin : begin + 2] == b"\r\n" else 1
            if length < 0 or begin + length > len(data):
                raise Unreadable("stream too long")
            if not data[begin + length : begin + length + 16].lstrip(b"\r\n").startswith(b"endstream"):
                raise Unreadable("stream without end")
            self._streams[number] = begin, length
        elif not rest.startswith(b"endobj"):
            raise Unreadable("object without end")
        return value

    # --- Streams ---

    def is_stream(self, number: int) -> bool:
        return number in self._streams or number in self._changed

    def size(self, number: int) -> int:
        return len(self._changed[number]) if number in self._changed else self._streams[number][1]

    def stream(self, number: int) -> bytes:
        if number in self._changed:
            return self._changed[number]
        begin, length = self._streams[number]
        return self._data[begin : begin + length]

    def replace(self, number: int, data: bytes) -> None:
        """Give an object another stream. Its description has to be changed by the caller."""
        self._changed[number] = data

    def resolve(self, value: Value) -> Value:
        """Follow a reference. An unknown one is nothing."""
        for _ in range(8):
            if not isinstance(value, Ref):
                return value
            value = self.values.get(value)
        return None

    # --- Writing ---

    def used(self) -> list[int]:
        """The numbers of all objects that belong to the document, beginning with the root."""
        seen = {int(self.root)}
        order = [int(self.root)]
        for number in order:
            for ref in references(self.values.get(number)):
                if int(ref) not in seen and int(ref) in self.values:
                    seen.add(int(ref))
                    order.append(int(ref))
        return order

    def write(self, output: Callable[[bytes], object]) -> int:
        """Write only what belongs to the document, and equal streams only once. Return the size."""
        order = self.used()
        same: dict[bytes, int] = {}
        new: dict[int, int] = {}
        kept: list[int] = []
        for number in order:
            if self.is_stream(number):
                sign = hashlib.sha256(show(self.values[number]) + b"\0" + self.stream(number)).digest()
                if sign in same:
                    new[number] = same[sign]
                    continue
                same[sign] = len(kept) + 1
            kept.append(number)
            new[number] = len(kept)
        size, places = 0, []

        def put(data: bytes) -> None:
            nonlocal size
            output(data)
            size += len(data)

        put(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")
        for index, number in enumerate(kept, 1):
            places.append(size)
            value = _renumbered(self.values[number], new)
            if self.is_stream(number):
                data = self.stream(number)
                value = {**value, b"Length": b"%d" % len(data)}
                put(b"%d 0 obj\n" % index + show(value) + b"\nstream\n")
                put(data)
                put(b"\nendstream\nendobj\n")
            else:
                put(b"%d 0 obj\n" % index + show(value) + b"\nendobj\n")
        table = size
        put(b"xref\n0 %d\n0000000000 65535 f \n" % (len(kept) + 1))
        put(b"".join(b"%010d 00000 n \n" % place for place in places))
        put(
            b"trailer\n<</Size %d/Root %d 0 R>>\nstartxref\n%d\n%%%%EOF\n"
            % (len(kept) + 1, new[self.root], table)
        )
        return size


def references(value: Value) -> Iterator[Ref]:
    waiting = [value]
    while waiting:
        item = waiting.pop()
        if isinstance(item, Ref):
            yield item
        elif isinstance(item, dict):
            waiting.extend(item.values())
        elif isinstance(item, list):
            waiting.extend(item)


def _renumbered(value: Value, new: dict[int, int]) -> Value:
    if isinstance(value, Ref):
        return Ref(new[value]) if value in new else b"null"
    if isinstance(value, dict):
        return {key: _renumbered(item, new) for key, item in value.items()}
    if isinstance(value, list):
        return [_renumbered(item, new) for item in value]
    return value
