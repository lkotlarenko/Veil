# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""MOBI and AZW: books for e-readers, in the older and in the newer way to write them.

Books that a shop has locked stay locked. Veil only says so.
"""

from __future__ import annotations

import re
import struct
from bisect import bisect_right
from typing import Any, BinaryIO

from veil.addons.books.formats.common import MAX_FILE, MAX_TEXT, About, Book, Section, year_of
from veil.addons.books.formats.packing import Huffman, unpack_palm
from veil.core.media.picture_worker import Refused
from veil.core.text.blocks import plain_text
from veil.core.text.css import Sheet
from veil.core.text.html_reader import HtmlReader, as_html

NONE = 0xFFFFFFFF
MAX_ENTRIES = 200_000
_OLD_LINK = re.compile(rb"filepos\s{0,5}=\s{0,5}[\"']?0{0,12}(\d{1,10})[\"']?")
_NEW_LINK = re.compile(rb"kindle:pos:fid:([0-9A-Va-v]{1,6}):off:([0-9A-Va-v]{1,10})")
_FLOW = re.compile(r"kindle:flow:([0-9A-Va-v]{1,6})")
_PICTURE = re.compile(r"(?:kindle:embed:([0-9A-Va-v]{1,6})|recindex:0{0,12}(\d{1,8})).{0,100}")
OUTSIDE = ("http://", "https://", "mailto:")


class Mobi:
    def __init__(self, file: BinaryIO) -> None:
        data = file.read(MAX_FILE + 1)
        if len(data) > MAX_FILE:
            raise Refused("large")
        if data[:3] == b"TPZ" or data[:8] == b"\xeaDRMION\xee" or data[:4] == b"CONT":
            raise Refused("format")
        if data[60:68] not in {b"BOOKMOBI", b"TEXtREAd"}:
            raise Refused("broken")
        self._data = data
        (count,) = struct.unpack_from(">H", data, 76)
        starts = [struct.unpack_from(">L", data, 78 + 8 * at)[0] for at in range(count)]
        self._places = [*starts, len(data)]
        self._head = self._record(0)
        self._packed, _, _, self._texts, _, locked = struct.unpack_from(">HHLHHH", self._head, 0)
        if locked:
            raise Refused("protected")
        self._modern = self._head[16:20] == b"MOBI"
        self._version = self._word(36) if self._modern else 0
        self._encoding = "utf-8" if self._modern and self._word(28) == 65001 else "cp1252"
        self._first_picture = self._word(108) if self._modern else NONE
        self._extra = self._facts()

    def _record(self, at: int) -> bytes:
        if not 0 <= at < len(self._places) - 1:
            return b""
        return self._data[self._places[at] : max(self._places[at], self._places[at + 1])]

    def _word(self, at: int) -> int:
        """A number in the first record. ``NONE`` stands for nothing."""
        size = struct.unpack_from(">L", self._head, 20)[0] if len(self._head) >= 24 else 0
        return (
            struct.unpack_from(">L", self._head, at)[0] if at + 4 <= min(16 + size, len(self._head)) else NONE
        )

    def _facts(self) -> dict[int, list[bytes]]:
        """What the book says about itself."""
        found: dict[int, list[bytes]] = {}
        if not self._modern or not self._word(128) & 0x40:
            return found
        at = 16 + self._word(20)
        if self._head[at : at + 4] != b"EXTH":
            return found
        (count,) = struct.unpack_from(">L", self._head, at + 8)
        at += 12
        for _ in range(min(count, 1000)):
            if at + 8 > len(self._head):
                break
            kind, size = struct.unpack_from(">LL", self._head, at)
            if size < 8:
                break
            found.setdefault(kind, []).append(self._head[at + 8 : at + size])
            at += size
        return found

    # --- The text ---

    def _text(self) -> bytes:
        unpack: Any
        if self._packed == 1:
            unpack = bytes
        elif self._packed == 2:
            unpack = unpack_palm
        elif self._packed == 17480:
            first, count = self._word(112), self._word(116)
            if first == NONE or not 1 < count < 2000:
                raise Refused("broken")
            unpack = Huffman([self._record(first + at) for at in range(count)]).unpack
        else:
            raise Refused("packed")
        flags = (
            struct.unpack_from(">H", self._head, 242)[0] if self._modern and self._word(240) != NONE else 0
        )
        parts, size = [], 0
        for at in range(1, self._texts + 1):
            part = unpack(self._trimmed(self._record(at), flags))
            size += len(part)
            if size > MAX_TEXT:
                raise Refused("large")
            parts.append(part)
        return b"".join(parts)

    @staticmethod
    def _trimmed(data: bytes, flags: int) -> bytes:
        """Cut off what other programs add behind each part of the text."""
        for _ in range((flags >> 1).bit_count()):
            size = 0
            for value in data[-4:]:
                size = (0 if value & 0x80 else size) << 7 | value & 0x7F
            data = data[: max(0, len(data) - size)] if size else data
        if flags & 1 and data:
            data = data[: -((data[-1] & 3) + 1)]
        return data

    def read(self) -> Book:
        text = self._text()
        book = Book(self._about(), pictures=self._picture)
        book.cover = self._cover()
        if self._version >= 8:
            self._read_new(text, book)
        else:
            self._read_old(text, book)
        if not any(section.blocks for section in book.sections):
            raise Refused("empty")
        return book

    def _blocks(self, html: bytes, file: str, sheet: Sheet | None = None) -> Section:
        def picture(address: str) -> str:
            match = _PICTURE.fullmatch(address)
            if match is None:
                return ""
            number = int(match[1], 32) if match[1] else int(match[2])
            return str(number) if self._picture(str(number)) else ""

        def link(address: str) -> str:
            return address[:2000] if address.lower().startswith(OUTSIDE) else address if address.startswith(("#", "p")) else ""  # fmt: skip

        told = HtmlReader(picture, lambda address: link(address) if not address.startswith("#") else f"{file}{address}", sheet).read(as_html(html.decode(self._encoding, "replace")))  # fmt: skip
        return Section(told.blocks, file, told.title)

    def _read_old(self, text: bytes, book: Book) -> None:
        """One long page. Its links name a byte in it, so a name is put there first."""
        contents = self._index_contents()
        places = {int(match[1]) for match in _OLD_LINK.finditer(text)} | {
            place for _, _, (place, _) in contents
        }
        marked = _with_names(text, {place: f"at-{place}" for place in places if place < len(text)})
        marked = _OLD_LINK.sub(rb'href="#at-\1"', marked)
        book.sections = [self._blocks(marked, "text")]
        book.contents = [(depth, title, f"text#at-{place}") for depth, title, (place, _) in contents]

    # --- The newer kind ---

    def _read_new(self, text: bytes, book: Book) -> None:
        flows = self._flows(text)
        sheets = {
            number: flow.decode(self._encoding, "replace") for number, flow in enumerate(flows) if number
        }
        text = flows[0]
        contents = self._index_contents()
        parts, fragments = self._parts(text)
        starts = [begin for begin, _ in parts]

        def target(fragment: int, offset: int) -> tuple[int, int] | None:
            if not 0 <= fragment < len(fragments):
                return None
            place = fragments[fragment] + offset
            number = bisect_right(starts, place) - 1
            return (number, place - starts[number]) if number >= 0 else None

        names: list[dict[int, str]] = [{} for _ in parts]
        wanted = {(int(match[1], 32), int(match[2], 32)) for match in _NEW_LINK.finditer(text)} | {place for _, _, place in contents}  # fmt: skip
        addresses = {}
        for fragment, offset in wanted:
            if (place := target(fragment, offset)) is not None:
                name = names[place[0]].setdefault(place[1], f"at-{place[1]}")
                addresses[fragment, offset] = f"p{place[0]}#{name}"
        for number, (_, html) in enumerate(parts):
            html = _with_names(
                html, {place: name for place, name in names[number].items() if place < len(html)}
            )
            html = _NEW_LINK.sub(lambda match: addresses.get((int(match[1], 32), int(match[2], 32)), "").encode(), html)  # fmt: skip
            sheet = Sheet()
            for match in list(_FLOW.finditer(html[:20_000].decode(self._encoding, "replace")))[:20]:
                sheet.read(sheets.get(int(match[1], 32), ""))
            section = self._blocks(html, f"p{number}", sheet)
            if section.blocks:
                book.sections.append(section)
        book.contents = [(depth, title, addresses.get(place, "")) for depth, title, place in contents]

    def _flows(self, text: bytes) -> list[bytes]:
        """The text and its style sheets lie behind each other."""
        record = self._record(self._word(192))
        if record[:4] != b"FDST":
            return [text]
        (count,) = struct.unpack_from(">L", record, 8)
        pairs = [struct.unpack_from(">LL", record, 12 + 8 * at) for at in range(min(count, 2000, (len(record) - 12) // 8))]  # fmt: skip
        return [text[begin:end] for begin, end in pairs] or [text]

    def _parts(self, text: bytes) -> tuple[list[tuple[int, bytes]], list[int]]:
        """Put the pieces of the pages together. Return where each page begins, its text, and where each piece begins.

        If the lists of pieces are damaged, the text is read as it lies there, so that nothing is lost.
        """
        try:
            frames = [(tags[1][0], *tags[6][:2]) for _, tags in self._index(self._word(252))]
            pieces = [(int(name), tags[6][1]) for name, tags in self._index(self._word(248))]
            parts, at = [], 0
            for count, begin, size in frames:
                html = text[begin : begin + size]
                place = begin + size
                for insert, long in pieces[at : at + count]:
                    if not 0 <= insert - begin <= len(html):
                        raise ValueError("outside")
                    html = html[: insert - begin] + text[place : place + long] + html[insert - begin :]
                    place += long
                at += count
                parts.append((begin, html))
            if parts:
                return parts, [insert for insert, _ in pieces]
        except (KeyError, IndexError, ValueError, struct.error):
            pass
        return [(0, text)], []

    # --- Lists in the file ---

    def _index(self, first: int) -> list[tuple[str, dict[int, list[int]]]]:
        """Read one of the lists: names, and numbers for each."""
        head = self._record(first)
        if first == NONE or head[:4] != b"INDX":
            return []
        size, count = struct.unpack_from(">L", head, 4)[0], struct.unpack_from(">L", head, 24)[0]
        if head[size : size + 4] != b"TAGX":
            return []
        end, controls = struct.unpack_from(">LL", head, size + 4)
        table = [tuple(head[at : at + 4]) for at in range(size + 12, size + min(end, 4000), 4)]
        entries: list[tuple[str, dict[int, list[int]]]] = []
        for number in range(1, min(count, 5000) + 1):
            record = self._record(first + number)
            if record[:4] != b"INDX":
                break
            places_at, many = struct.unpack_from(">L", record, 20)[0], struct.unpack_from(">L", record, 24)[0]
            places = [struct.unpack_from(">H", record, places_at + 4 + 2 * at)[0] for at in range(min(many, 100_000))]  # fmt: skip
            for begin in places:
                long = record[begin]
                name = record[begin + 1 : begin + 1 + long].decode("latin-1")
                entries.append((name, _tags(table, controls, record, begin + 1 + long)))
                if len(entries) > MAX_ENTRIES:
                    raise Refused("crowded")
        return entries

    def _index_contents(self) -> list[tuple[int, str, tuple[int, int]]]:
        """The contents, with places: a byte in the text, or a piece and a byte in it."""
        first = self._word(244)
        found = []
        try:
            entries = self._index(first)
            if not entries:
                return []
            head = self._record(first)
            count, texts = struct.unpack_from(">L", head, 24)[0], struct.unpack_from(">L", head, 52)[0]
            labels = [self._record(first + count + 1 + at) for at in range(min(texts, 100))]
            for _, tags in entries:
                place = tags.get(3, [0])[0]
                record = labels[place >> 16] if place >> 16 < len(labels) else b""
                size, at = _forward(record, place & 0xFFFF)
                title = record[at : at + size].decode(self._encoding, "replace")
                target = (
                    (tags[6][0], tags[6][1]) if 6 in tags and len(tags[6]) > 1 else (tags.get(1, [0])[0], 0)
                )
                found.append((tags.get(4, [0])[0], title, target))
        except (IndexError, struct.error):
            return []
        # The list goes level by level. For people, it goes along the book.
        return found if self._version >= 8 and not any(depth for depth, _, _ in found) else sorted(found, key=lambda entry: (entry[2], entry[0]))  # fmt: skip

    # --- Pictures and facts ---

    def _picture(self, key: str) -> bytes:
        number = int(key) if key.isdigit() else 0
        return (
            self._record(self._first_picture + number - 1) if number and self._first_picture != NONE else b""
        )

    def _cover(self) -> str:
        for value in self._extra.get(201, ()):
            if len(value) == 4 and (number := int.from_bytes(value, "big")) != NONE:
                return str(number + 1)
        for value in self._extra.get(129, ()):
            if match := _PICTURE.fullmatch(value.decode("latin-1")):
                return str(int(match[1], 32)) if match[1] else ""
        return ""

    def _about(self) -> About:
        def texts(kind: int) -> list[str]:
            return [text for value in self._extra.get(kind, ()) if (text := value.decode(self._encoding, "replace").strip())]  # fmt: skip

        name = b""
        if self._modern and self._word(84) != NONE:
            name = self._head[self._word(84) : self._word(84) + min(self._word(88), 1000)]
        title = next(iter(texts(503)), "") or name.decode(self._encoding, "replace")
        about = About(
            title=title or self._data[:32].split(b"\0")[0].decode("latin-1").replace("_", " "), publisher=next(iter(texts(101)), ""),
            language=next(iter(texts(524)), ""), year=year_of(next(iter(texts(106)), "")),
        )  # fmt: skip
        about.authors = [
            name.strip() for value in texts(100) for name in value.split(";" if ";" in value else "&")
        ]
        if note := next(iter(texts(103)), ""):
            about.about = plain_text(HtmlReader(lambda _: "", lambda _: "").read(note).blocks)
        return about


def _forward(data: bytes, at: int) -> tuple[int, int]:
    """Read a number that takes as many bytes as it needs. Return it and what comes after."""
    value = 0
    for step in range(5):
        byte = data[at + step]
        value = value << 7 | byte & 0x7F
        if byte & 0x80:
            return value, at + step + 1
    return value, at + 5


def _tags(table: list[tuple[int, ...]], controls: int, data: bytes, at: int) -> dict[int, list[int]]:
    """Read the numbers of one entry. The control bytes say which there are."""
    control, place = at, at + controls
    wanted: list[tuple[int, int, int]] = []  # The tag, how many numbers, or how many bytes they take.
    for tag, each, mask, ends in table:
        if ends == 1:
            control += 1
            continue
        value = data[control] & mask
        if not value:
            continue
        if value == mask and mask.bit_count() > 1:
            size, place = _forward(data, place)
            wanted.append((tag, 0, size))
        else:
            wanted.append(
                (tag, (1 if value == mask else value >> ((mask & -mask).bit_length() - 1)) * each, 0)
            )
    found: dict[int, list[int]] = {}
    for tag, count, size in wanted:
        values = found.setdefault(tag, [])
        end = place + size
        while len(values) < count or (size and place < end):
            value, place = _forward(data, place)
            values.append(value)
    return found


def _with_names(html: bytes, names: dict[int, str]) -> bytes:
    """Put names into a page, but never into the middle of a tag."""
    parts, last = [], 0
    for place in sorted(names):
        at = place
        opened = html.rfind(b"<", last, at)
        if opened >= 0 and html.find(b">", opened, at) < 0:
            at = opened
        parts += [html[last:at], f'<a id="{names[place]}"></a>'.encode()]
        last = at
    return b"".join([*parts, html[last:]])
