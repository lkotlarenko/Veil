# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""FB2: one XML file with the text and all pictures."""

from __future__ import annotations

import base64
import binascii
import zipfile
import zlib
from typing import Any, BinaryIO
from xml.etree.ElementTree import Element

from veil.addons.books.formats.common import MAX_FILE, MAX_PICTURE, About, Book, Section, number_of, year_of
from veil.addons.books.formats.epub import found, local, text_of
from veil.core.media.picture_worker import Refused, read_whole
from veil.core.text.blocks import MAX_DEPTH, Block, Run, plain_text
from veil.core.xml import BadXml, read_xml

MAX_XML = 160 * 1024**2
MAX_PARTS = 1_500_000
LOOKS = {"strong": "b", "emphasis": "i", "strikethrough": "s", "sup": "sup", "sub": "sub", "code": "code"}


def unpacked(file: BinaryIO) -> bytes:
    """FB2 files are often packed as the only file in a ZIP."""
    head = file.read(4)
    file.seek(0)
    if not head.startswith(b"PK"):
        data = read_whole(file, MAX_XML)
    else:
        try:
            with zipfile.ZipFile(file) as archive:
                entry = next((item for item in archive.infolist() if item.filename.lower().endswith(".fb2")), None)  # fmt: skip
                if entry is None:
                    raise Refused("broken")
                if entry.flag_bits & 1:
                    raise Refused("locked")
                with archive.open(entry) as part:
                    data = part.read(MAX_XML + 1)
        except (zipfile.BadZipFile, zlib.error, NotImplementedError, EOFError) as exc:
            raise Refused("broken") from exc
    if len(data) > min(MAX_XML, MAX_FILE):
        raise Refused("large")
    return data


class Fb2:
    def __init__(self, file: BinaryIO) -> None:
        try:
            self._root = read_xml(unpacked(file), parts=MAX_PARTS)
        except BadXml as exc:
            raise Refused("broken") from exc
        self._pictures = {item.get("id", ""): item for item in self._root if local(item) == "binary"}

    def read(self) -> Book:
        book = Book(self._about(), pictures=self._picture)
        info = next(iter(found(self._root, "title-info")), None)
        page = next(iter(found(info, "coverpage")), None) if info is not None else None
        image = next(iter(found(page, "image")), None) if page is not None else None
        book.cover = self._address(image).lstrip("#") if image is not None else ""
        for number, body in enumerate(item for item in self._root if local(item) == "body"):
            intro: list[Block] = []
            for item in body:
                if local(item) == "section" and len(book.sections) < 5000:
                    if intro:
                        book.sections.append(Section(intro, f"b{number}"))
                        intro = []
                    blocks: list[Block] = []
                    self._fill(blocks, item, 1 if not number else 2)
                    if blocks:
                        # Notes at the end are many short sections. They stay together.
                        if number and book.sections and book.sections[-1].file == "notes":
                            book.sections[-1].blocks += blocks
                        else:
                            book.sections.append(
                                Section(
                                    blocks,
                                    "notes" if number else f"s{len(book.sections)}",
                                    aside=bool(number),
                                )
                            )
                else:
                    self._block(intro, item, 0)
            if intro:
                book.sections.append(Section(intro, f"b{number}"))
        if not book.sections:
            raise Refused("empty")
        # In this format, a name counts in the whole book.
        places = {name: section.file for section in book.sections for block in _all(section.blocks) for name in block.get("ids", ())}  # fmt: skip
        for section in book.sections:
            for block in _all(section.blocks):
                for run in block.get("r", ()):
                    if isinstance(run, dict) and run.get("href", "").startswith("#"):
                        run["href"] = f"{places.get(run['href'][1:], '')}{run['href']}"
        return book

    def _picture(self, key: str) -> bytes:
        item = self._pictures.get(key)
        text = (item.text or "") if item is not None else ""
        if len(text) > MAX_PICTURE * 3 // 2:
            return b""
        try:
            return base64.b64decode(text)
        except (binascii.Error, ValueError):
            return b""

    @staticmethod
    def _address(element: Element) -> str:
        return next((value for key, value in element.attrib.items() if key.endswith("href")), "")

    def _about(self) -> About:
        info = next(iter(found(self._root, "title-info")), None)
        if info is None:
            return About()

        def first(root: Element, name: str) -> str:
            return text_of(next(iter(found(root, name)), None))

        authors = []
        for item in info:
            if local(item) == "author":
                parts = [first(item, name) for name in ("first-name", "middle-name", "last-name")]
                authors.append(" ".join(filter(None, parts)) or first(item, "nickname"))
        about = About(title=first(info, "book-title"), authors=authors, language=first(info, "lang"))
        published = next(iter(found(self._root, "publish-info")), None)
        if published is not None:
            about.publisher, about.year = first(published, "publisher"), year_of(first(published, "year"))
        about.year = about.year or year_of(first(info, "date"))
        if (series := next(iter(found(info, "sequence")), None)) is not None:
            about.series, about.place = series.get("name", ""), number_of(series.get("number", ""))
        if (note := next(iter(found(info, "annotation")), None)) is not None:
            blocks: list[Block] = []
            for item in note:
                self._block(blocks, item, 0)
            about.about = plain_text(blocks)
        return about

    # --- Texts ---

    def _fill(self, blocks: list[Block], element: Element, level: int, depth: int = 0) -> None:
        begin = len(blocks)
        for item in element:
            if local(item) == "section" and depth < 40:
                self._fill(blocks, item, level + 1, depth + 1)
            else:
                self._block(blocks, item, level)
        if (name := element.get("id")) and len(blocks) > begin:
            blocks[begin].setdefault("ids", []).append(name[:200])

    def _block(self, blocks: list[Block], element: Element, level: int, depth: int = 0) -> None:
        name = local(element)
        block: Block | None = None
        if name == "title":
            for item in element:
                if local(item) == "p" and (runs := self._runs(item)):
                    blocks.append({"t": "h", "n": min(max(level, 1), 6), "r": runs})
            return
        if name in {"p", "subtitle", "text-author", "v"}:
            runs = self._runs(element)
            if len(runs) == 1 and isinstance(runs[0], dict) and "img" in runs[0]:
                block = {"t": "img", "src": runs[0]["img"]}
            elif runs:
                block = {"t": "p", "r": runs}
                if name == "subtitle":
                    block = {"t": "h", "n": min(max(level + 1, 2), 6), "r": runs}
                elif name == "text-author":
                    block["al"] = "right"
        elif name == "empty-line":
            block = (
                {"t": "hr"}
                if blocks and blocks[-1]["t"] == "p" and blocks[-1].get("al") == "center"
                else None
            )
        elif name == "image":
            key = self._address(element).lstrip("#")
            if key in self._pictures:
                block = {"t": "img", "src": key}
        elif name in {"cite", "epigraph", "poem", "annotation"} and depth < MAX_DEPTH:
            block = {"t": "quote", "b": []}
            for item in element:
                self._block(block["b"], item, level, depth + 1)
            block = block if block["b"] else None
        elif name == "stanza":
            lines: list[Run] = []
            for item in element:
                if runs := self._runs(item):
                    lines += [*([{"br": 1}] if lines else []), *runs]
            block = {"t": "p", "r": lines} if lines else None
        elif name == "table":
            rows = []
            for row in element:
                cells = [{"b": [{"t": "p", "r": runs}] if (runs := self._runs(cell)) else [], **({"h": 1} if local(cell) == "th" else {})} for cell in list(row)[:100]]  # fmt: skip
                if cells:
                    rows.append(cells)
            block = {"t": "table", "rows": rows} if rows else None
        if block is not None:
            if identity := element.get("id"):
                block["ids"] = [identity[:200]]
            blocks.append(block)

    def _runs(self, element: Element) -> list[Run]:
        runs: list[Run] = []

        def add(text: str | None, look: dict[str, Any]) -> None:
            text = " ".join(f"·{text}·".split())[1:-1].replace("\0", "") if text else ""
            if text:
                runs.append({"x": text, **look} if look else text)

        def go(item: Element, look: dict[str, Any], depth: int) -> None:
            add(item.text, look)
            for inside in item:
                name = local(inside)
                if name == "image":
                    if (key := self._address(inside).lstrip("#")) in self._pictures:
                        runs.append({"img": key})
                elif depth < 30:
                    more = dict(look)
                    if name in LOOKS:
                        more[LOOKS[name]] = 1
                    elif name == "a" and (href := self._address(inside)):
                        if href.startswith(("#", "http://", "https://")):
                            more["href"] = href[:2000]
                        if inside.get("type") == "note":
                            more["sup"] = 1
                    go(inside, more, depth + 1)
                add(inside.tail, look)

        go(element, {}, 0)
        return runs if any(run.strip() if isinstance(run, str) else run.get("x", "").strip() or run.get("img") for run in runs) else []  # fmt: skip


def _all(blocks: list[Block]) -> Any:
    from veil.core.text.blocks import walk

    return walk(blocks)
