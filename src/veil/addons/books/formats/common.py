# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What every format makes out of a file: texts in parts, pictures, and what the book says about itself."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from veil.core.text.blocks import Block, own_text, split, walk

MAX_FILE = 512 * 1024**2
MAX_TEXT = 48 * 1024**2  # Bytes of all texts of a book.
MAX_PART = 16 * 1024**2
MAX_PICTURE = 24 * 1024**2
MAX_PICTURES = 160 * 1024**2  # All pictures that are shown. Those after it are left out.
MAX_SECTIONS = 5000
SECTION = (
    60_000  # Characters. Longer parts are cut between two paragraphs, so that a phone draws them quickly.
)
MAX_CONTENTS = 5000

# The first bytes of the pictures that every browser shows. SVG is no picture here: it can hold scripts.
_KINDS = (
    (re.compile(rb"\xff\xd8\xff"), "jpg"), (re.compile(rb"\x89PNG\r\n\x1a\n"), "png"), (re.compile(rb"GIF8[79]a"), "gif"),
    (re.compile(rb"RIFF....WEBP", re.S), "webp"), (re.compile(rb"....ftyp(?:avif|avis)", re.S), "avif"),
)  # fmt: skip


def picture_kind(data: bytes) -> str:
    return next((kind for pattern, kind in _KINDS if pattern.match(data)), "")


@dataclass
class About:
    """What a book says about itself."""

    title: str = ""
    authors: list[str] = field(default_factory=list)
    series: str = ""
    place: float = 0  # Its number in the series.
    language: str = ""
    publisher: str = ""
    year: int = 0
    about: str = ""

    def public(self) -> dict[str, Any]:
        def line(text: str, most: int) -> str:
            return " ".join(text.replace("\0", "").split())[:most]

        return {
            "title": line(self.title, 300), "author": ", ".join(filter(None, (line(name, 100) for name in self.authors[:10]))),
            "series": line(self.series, 200), "place": min(max(self.place, 0), 100_000), "language": line(self.language, 20).lower(),
            "publisher": line(self.publisher, 200), "year": self.year if 0 < self.year < 3000 else 0, "about": self.about.strip()[:5000],
        }  # fmt: skip


@dataclass
class Section:
    """A part of a book that is shown at once. ``file`` is its name inside of the book."""

    blocks: list[Block]
    file: str = ""
    title: str = ""
    aside: bool = False  # Such as the notes at the end. Its headings are no chapters.


@dataclass
class Book:
    about: About = field(default_factory=About)
    sections: list[Section] = field(default_factory=list)
    contents: list[tuple[int, str, str]] = field(default_factory=list)  # Depth, title and address.
    pictures: Callable[[str], bytes] = lambda _key: b""
    cover: str = ""  # The key of the picture.


def year_of(text: str) -> int:
    found = re.search(r"(?<!\d)(1[0-9]{3}|20[0-9]{2})(?!\d)", text[:200])
    return int(found[1]) if found else 0


def number_of(text: str) -> float:
    try:
        value = float(text.strip()[:20])
    except ValueError:
        return 0
    return value if 0 <= value < 100_000 else 0


def prepared(book: Book) -> dict[str, Any]:
    """Cut the sections to a good size, and turn every link and entry of the contents into a place that is really there."""
    parts: list[Section] = []
    for section in book.sections:
        chapters = sum(1 for block in section.blocks if block["t"] == "page")

        def begins(block: Block, many: bool = chapters > 1) -> bool:
            return many and block["t"] == "page"

        for blocks in split(section.blocks, SECTION, begins):
            blocks = [block for block in blocks if block["t"] != "page"]
            if blocks and len(parts) < MAX_SECTIONS:
                parts.append(Section(blocks, section.file, aside=section.aside))
    first: dict[str, int] = {}
    names: dict[str, tuple[int, str]] = {}
    for at, section in enumerate(parts):
        first.setdefault(section.file, at)
        for block in walk(section.blocks):
            for name in block.get("ids", ()):
                names.setdefault(f"{section.file}#{name}", (at, name))

    def place(address: str) -> tuple[int, str] | None:
        file, _, name = address.partition("#")
        return names.get(address) or ((first[file], "") if file in first else None) if name else ((first[file], "") if file in first else None)  # fmt: skip

    wanted: set[tuple[int, str]] = set()
    for section in parts:
        for block in walk(section.blocks):
            for run in block.get("r", ()):
                if isinstance(run, dict) and (href := run.get("href")) and not href.startswith(("https://", "http://", "mailto:")):  # fmt: skip
                    del run["href"]
                    if target := place(href):
                        run["to"] = list(target)
                        wanted.add(target)
    contents = []
    for depth, title, address in book.contents[:MAX_CONTENTS]:
        title = " ".join(title.split())[:300]
        if title and (target := place(address)):
            contents.append([min(max(depth, 0), 5), title, *target])
            wanted.add(target)
    if not contents:
        contents = _from_headings(parts, wanted)
    for at, section in enumerate(parts):
        for block in walk(section.blocks):
            if "ids" in block:
                block["ids"] = [name for name in block["ids"] if (at, name) in wanted]
                if not block["ids"]:
                    del block["ids"]
    return {"about": book.about.public(), "sections": [section.blocks for section in parts], "contents": contents}  # fmt: skip


def _from_headings(parts: list[Section], wanted: set[tuple[int, str]]) -> list[list[Any]]:
    """A book without contents gets them from its headings."""
    found: list[list[Any]] = []
    for at, section in enumerate(parts):
        for number, block in enumerate([] if section.aside else section.blocks):
            title = " ".join(own_text(block).split())[:300] if block["t"] == "h" else ""
            if title and len(found) < MAX_CONTENTS:
                name = f"heading-{number}"
                block.setdefault("ids", []).append(name)
                wanted.add((at, name))
                found.append([block["n"] - 1, title, at, name])
    if found:
        least = min(entry[0] for entry in found)
        for entry in found:
            entry[0] = min(entry[0] - least, 5)
    return found
