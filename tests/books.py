# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Makes books for the tests. Every one is written here, so no book of somebody else is part of Veil."""

from __future__ import annotations

import base64
import io
import struct
import zipfile
from collections.abc import Callable, Mapping, Sequence

from tests.files import picture

CONTAINER = '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="OPS/book.opf"/></rootfiles></container>'
CHAPTERS = (
    ("one.xhtml", "The harbour", "<p>Once there was a <i>small</i> harbour.</p><p id='boat'>A <b>boat</b> came in.</p><p><img src='../img/map.png' alt='A map'/></p>"),
    ("two.xhtml", "The storm", "<p class='c'>Wind and rain.</p><p>Back to <a href='one.xhtml#boat'>the boat</a>, or <a href='https://example.org/'>out</a>.</p>"),
)  # fmt: skip


def zipped(parts: Mapping[str, bytes | str]) -> bytes:
    whole = io.BytesIO()
    with zipfile.ZipFile(whole, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in parts.items():
            archive.writestr(name, data)
    return whole.getvalue()


def page(title: str, body: str, head: str = "") -> str:
    return f'<?xml version="1.0"?><html xmlns="http://www.w3.org/1999/xhtml"><head><title>{title}</title><link rel="stylesheet" href="../look.css"/>{head}</head><body><h1>{title}</h1>{body}</body></html>'


def epub(
    title: str = "The Harbour", author: str = "Ada Example", chapters: Sequence[tuple[str, str, str]] = CHAPTERS, *, meta: str = "", new: bool = True,
    more: Mapping[str, bytes | str] | None = None,
) -> bytes:  # fmt: skip
    """``new`` says in which of the two ways the contents are written."""
    items = "".join(f'<item id="c{at}" href="text/{name}" media-type="application/xhtml+xml"/>' for at, (name, _, _) in enumerate(chapters))  # fmt: skip
    spine = "".join(f'<itemref idref="c{at}"/>' for at in range(len(chapters)))
    links = "".join(f'<li><a href="text/{name}">{name_of}</a></li>' for name, name_of, _ in chapters)
    points = "".join(f'<navPoint><navLabel><text>{name_of}</text></navLabel><content src="text/{name}"/></navPoint>' for name, name_of, _ in chapters)  # fmt: skip
    contents = (
        {"OPS/nav.xhtml": f'<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"><body><nav epub:type="toc"><ol>{links}</ol></nav></body></html>'}
        if new
        else {"OPS/toc.ncx": f'<?xml version="1.0"?><!DOCTYPE ncx PUBLIC "-//NISO//DTD ncx 2005-1//EN" "http://www.daisy.org/z3986/2005/ncx-2005-1.dtd"><ncx xmlns="http://www.daisy.org/z3986/2005/ncx/"><navMap>{points}</navMap></ncx>'}
    )  # fmt: skip
    listed = '<item id="nav" href="nav.xhtml" properties="nav" media-type="application/xhtml+xml"/>' if new else '<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>'  # fmt: skip
    package = (
        '<package xmlns="http://www.idpf.org/2007/opf"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
        f"<dc:title>{title}</dc:title><dc:creator>{author}</dc:creator><dc:language>en</dc:language><dc:date>1912-04-01</dc:date>"
        f'<dc:description>&lt;p&gt;About a &lt;b&gt;harbour&lt;/b&gt;.&lt;/p&gt;</dc:description>{meta}</metadata><manifest>{items}{listed}<item id="look" href="look.css" media-type="text/css"/>'
        f'<item id="front" href="img/front.png" media-type="image/png" properties="cover-image"/><item id="map" href="img/map.png" media-type="image/png"/></manifest><spine{"" if new else " toc=" + chr(34) + "ncx" + chr(34)}>{spine}</spine></package>'
    )
    return zipped({
        "mimetype": "application/epub+zip", "META-INF/container.xml": CONTAINER, "OPS/book.opf": package, "OPS/look.css": ".c { text-align: center }",
        "OPS/img/front.png": picture(7, 60, 90), "OPS/img/map.png": picture(8, 80, 40), **contents,
        **{f"OPS/text/{name}": page(name_of, body) for name, name_of, body in chapters}, **(more or {}),
    })  # fmt: skip


def fb2(
    title: str = "The Lake", body: str = "", *, start: str = '<?xml version="1.0" encoding="utf-8"?>'
) -> bytes:
    body = body or (
        '<section id="s1"><title><p>First day</p></title><p>We saw a <emphasis>lake</emphasis><a l:href="#n1" type="note">1</a>.</p><p><image l:href="#pic"/></p>'
        "<poem><stanza><v>Blue water</v><v>and wind</v></stanza></poem></section><section><title><p>Second day</p></title><p>We went home.</p></section>"
    )
    return (
        f'{start}<FictionBook xmlns="http://www.gribuser.ru/xml/fictionbook/2.0" xmlns:l="http://www.w3.org/1999/xlink"><description><title-info><genre>prose</genre>'
        f"<author><first-name>Leo</first-name><last-name>Sample</last-name></author><book-title>{title}</book-title><annotation><p>Two days at a lake.</p></annotation>"
        '<date>1899</date><coverpage><image l:href="#pic"/></coverpage><lang>en</lang><sequence name="Waters" number="2"/></title-info></description>'
        f'<body>{body}</body><body name="notes"><section id="n1"><title><p>1</p></title><p>A small one.</p></section></body>'
        f'<binary id="pic" content-type="image/png">{base64.b64encode(picture(9, 50, 70)).decode()}</binary></FictionBook>'
    ).encode()


# --- MOBI ---


def _number(value: int) -> bytes:
    """A number that takes as many bytes as it needs. The last one has a mark."""
    parts = [value & 0x7F | 0x80]
    while value := value >> 7:
        parts.insert(0, value & 0x7F)
    return bytes(parts)


def _index(tags: Sequence[tuple[int, int]], entries: Sequence[tuple[str, Mapping[int, Sequence[int]]]], texts: int = 0) -> list[bytes]:  # fmt: skip
    """Write a list. Each entry has all ``tags``, with so many numbers each."""
    masks = [1 << at for at in range(len(tags))]
    table = b"".join(bytes((tag, count, mask, 0)) for (tag, count), mask in zip(tags, masks, strict=True)) + bytes((0, 0, 0, 1))  # fmt: skip
    body, places = b"", []
    for name, values in entries:
        places.append(192 + len(body))
        body += bytes([len(name)]) + name.encode() + bytes([sum(masks)]) + b"".join(_number(value) for tag, _ in tags for value in values[tag])  # fmt: skip
    head = bytearray(192)
    head[:4] = b"INDX"
    struct.pack_into(">L", head, 4, 192)
    struct.pack_into(">L", head, 24, 1)
    struct.pack_into(">L", head, 52, texts)
    record = bytearray(192)
    record[:4] = b"INDX"
    struct.pack_into(">L", record, 20, 192 + len(body))
    struct.pack_into(">L", record, 24, len(entries))
    return [
        bytes(head) + b"TAGX" + struct.pack(">LL", 12 + len(table), 1) + table,
        bytes(record) + body + b"IDXT" + b"".join(struct.pack(">H", place) for place in places),
    ]


def pack_palm(data: bytes) -> bytes:
    """Pack without looking for repetitions, but with one that is always right: a run of the same letter."""
    out, at = bytearray(), 0
    while at < len(data):
        same = 1
        while at + same < len(data) and data[at + same] == data[at] and same < 11:
            same += 1
        if data[at] == 0x20 and at + 1 < len(data) and 0x40 <= data[at + 1] < 0x80:
            out.append(data[at + 1] | 0x80)
            at += 2
        elif same >= 4 and 9 <= data[at] < 0x80:
            out.append(data[at])
            out += struct.pack(">H", 0x8000 | 1 << 3 | same - 4)
            at += same
        elif 9 <= data[at] < 0x80 or not data[at]:
            out.append(data[at])
            at += 1
        else:
            out += bytes((1, data[at]))
            at += 1
    return bytes(out)


def huffman(phrases: Mapping[int, tuple[bytes, bool]] | None = None) -> list[bytes]:
    """The simplest dictionary: every byte stands for a phrase, which is this byte itself unless ``phrases`` says more."""
    # All codes have 8 bits. The number of a phrase is the distance to the largest code.
    quick = b"".join(struct.pack(">L", 0xFF << 8 | 0x80 | 8) for _ in range(256))
    limits = struct.pack(">64L", *([0] * 64))
    words = [(phrases or {}).get(255 - at, (bytes([255 - at]), True)) for at in range(256)]
    body, places = b"", []
    for data, plain in words:
        places.append(2 * 256 + len(body))
        body += struct.pack(">H", len(data) | (0x8000 if plain else 0)) + data
    return [
        b"HUFF" + struct.pack(">LLL", 24, 24, 24 + 1024) + bytes(8) + quick + limits,
        b"CDIC"
        + struct.pack(">LLL", 16, 256, 8)
        + b"".join(struct.pack(">H", place) for place in places)
        + body,
    ]


def mobi(
    text: bytes, *, version: int = 6, packed: int = 2, locked: int = 0, pictures: Sequence[bytes] = (), contents: Sequence[tuple[str, int]] = (),
    title: str = "The Hill", dictionary: Sequence[bytes] = (), parts: Sequence[tuple[bytes, Sequence[tuple[int, bytes]]]] = (), sheet: bytes = b"",
) -> bytes:  # fmt: skip
    """``parts`` are the pages of the newer kind: a frame, and pieces with their place in it."""
    records: list[bytes] = []
    frames: list[tuple[str, dict[int, list[int]]]] = []
    pieces: list[tuple[str, dict[int, list[int]]]] = []
    if version >= 8:
        text = b""
        for number, (frame, inside) in enumerate(parts):
            begin = len(text)
            frames.append((f"SKEL{number:010}", {1: [len(inside)], 6: [begin, len(frame)]}))
            text += frame
            for place, piece in inside:
                pieces.append((f"{begin + place:010}", {2: [0], 3: [number], 4: [len(pieces)], 6: [0, len(piece)]}))  # fmt: skip
                text += piece
        flows = [(0, len(text)), (len(text), len(text) + len(sheet))]
        text += sheet
    pack: Callable[[bytes], bytes] = pack_palm if packed == 2 else bytes
    records += [pack(text[at : at + 4096]) for at in range(0, len(text), 4096)]
    count = len(records)
    places: dict[int, int] = {}

    def put(at: int, found: Sequence[bytes]) -> None:
        places[at] = len(records) + 1
        records.extend(found)

    if packed == 17480:
        put(112, dictionary or huffman())
        places[116] = len(dictionary) or 2
    if contents:
        labels = b""
        entries: list[tuple[str, dict[int, list[int]]]] = []
        for name, place in contents:
            target = {6: [place, 0]} if version >= 8 else {1: [place]}
            entries.append((f"{len(entries):03}", {**target, 3: [len(labels)], 4: [0]}))
            labels += _number(len(name.encode())) + name.encode()
        put(244, [*_index([(6, 2) if version >= 8 else (1, 1), (3, 1), (4, 1)], entries, 1), labels])
    if version >= 8:
        put(248, _index([(2, 1), (3, 1), (4, 1), (6, 2)], pieces))
        put(252, _index([(1, 1), (6, 2)], frames))
        put(192, [b"FDST" + struct.pack(">LL", 12, len(flows)) + b"".join(struct.pack(">LL", *flow) for flow in flows)])  # fmt: skip
    if pictures:
        put(108, pictures)
    facts = [(100, b"Ida Muster"), (101, b"Example House"), (103, b"<p>Up and down.</p>"), (106, b"1920-01-02"), (524, b"de"), *([(201, bytes(4))] if pictures else [])]  # fmt: skip
    extra = b"".join(struct.pack(">LL", kind, 8 + len(data)) + data for kind, data in facts)
    extra = b"EXTH" + struct.pack(">LL", 12 + len(extra), len(facts)) + extra
    size = 264 if version >= 8 else 232
    head = bytearray(b"\xff" * (16 + size))
    struct.pack_into(">HHLHHHH", head, 0, packed, 0, len(text), count, 4096, locked, 0)
    struct.pack_into(">4sLLLL", head, 16, b"MOBI", size, 2, 65001, 1)
    struct.pack_into(">L", head, 36, version)
    struct.pack_into(">LL", head, 84, 16 + size + len(extra), len(title.encode()))
    struct.pack_into(">L", head, 128, 0x40)
    struct.pack_into(">L", head, 240, 0)
    for at, value in places.items():
        struct.pack_into(">L", head, at, value)
    records.insert(0, bytes(head) + extra + title.encode())
    start = 78 + 8 * len(records) + 2
    listing, body = b"", b""
    for number, record in enumerate(records):
        listing += struct.pack(">LL", start + len(body), number)
        body += record
    return b"The_Hill".ljust(32, b"\0") + bytes(28) + b"BOOKMOBI" + bytes(8) + struct.pack(">H", len(records)) + listing + b"\0\0" + body  # fmt: skip


WORDS = "The harbour lay still in the grey light, and nobody spoke while the boats came home. Somebody had left a lamp in the window above the stairs. “Did you hear the bell?” she asked. It was the third time that week, and the tide was already turning."


def novel(title: str = "The Long Tide", author: str = "Ada Example", *, chapters: int = 6, paragraphs: int = 40, meta: str = "") -> bytes:  # fmt: skip
    """A book that is long enough to turn pages in it. Each paragraph starts with its own number."""
    parts = [
        (f"c{at}.xhtml", f"Chapter {at}", "".join(f"<p>{at}.{number} {WORDS}</p>" for number in range(1, paragraphs + 1)))
        for at in range(1, chapters + 1)
    ]  # fmt: skip
    return epub(title, author, parts, meta=meta)
