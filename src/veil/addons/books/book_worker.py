# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Opens books in a separate process. See core/workers.py for the protocol.

A book can be broken or made to attack the program that opens it, so this process gets little memory and little time.
It writes one kind of file: the prepared book, see prepared.py. Nothing in there is markup, a script or an address
that a page would load by itself.
"""

from __future__ import annotations

import io
import json
import os
import struct
import sys
from contextlib import closing
from pathlib import Path
from typing import IO, Any

# This file is started alone, without anything of Veil. Let it find the rest of the source.
sys.path.append(str(Path(__file__).resolve().parents[3]))

from PIL import Image

from veil.addons.books.formats.common import MAX_PICTURES, About, Book, picture_kind, prepared, year_of
from veil.addons.books.formats.pages import read_lines, read_outline
from veil.core.media.page_books import PdfBook, cover, look, measure, open_pages, page
from veil.core.media.picture_worker import FORMATS, MAX_PIXELS, Refused, open_plain, serve, shrink
from veil.core.text.blocks import length, walk

MAX_PACK = 256 * 1024**2
MAX_SHOWN = 2400  # Pictures in a text are never shown larger than this.
KEEP = 1024**2  # Smaller pictures stay as they are.
PAGES = {"pdf": "pdf", "cbz": "zip"}


def open_book(task: dict[str, Any]) -> Book:
    """Read a book that is a text."""
    kind, name = task["kind"], task["name"]
    with open_plain(task["path"]) as file:
        if kind == "epub":
            from veil.addons.books.formats.epub import Epub

            return _whole(Epub(file).read())
        if kind == "fb2":
            from veil.addons.books.formats.fb2 import Fb2

            return Fb2(file).read()
        if kind == "mobi":
            from veil.addons.books.formats.mobi import Mobi

            return Mobi(file).read()
        from veil.addons.books.formats.texts import read_text

        return read_text(file, kind, name)


def _whole(book: Book) -> Book:
    """The pictures of an EPUB are read from the file later, so take those that are needed while it is open."""
    wanted = {str(run["img"]) for section in book.sections for block in walk(section.blocks) for run in block.get("r", ()) if isinstance(run, dict) and "img" in run}  # fmt: skip
    wanted |= {str(block["src"]) for section in book.sections for block in walk(section.blocks) if block["t"] == "img"}  # fmt: skip
    room, have = MAX_PICTURES, {}
    for key in [*filter(None, [book.cover]), *sorted(wanted)]:
        try:
            data = book.pictures(key)
        except Refused:
            continue
        if len(data) <= room:
            room -= len(data)
            have[key] = data
    book.pictures = lambda key: have.get(key, b"")
    return book


def about(task: dict[str, Any]) -> bytes:
    """What a book says about itself, and whether it has a cover."""
    if task["kind"] in PAGES:
        pages = open_pages(PAGES[task["kind"]], task["path"])
        try:
            told = json.loads(look(pages, sizes=False))
            details = told["details"]
            found = About(title=details.get("title", ""), authors=[details.get("writers", "")], series=details.get("series", ""),
                          language=details.get("language", ""), about=details.get("about", ""))  # fmt: skip
            if isinstance(pages, PdfBook):
                found.year = year_of(pages.made())
            number = details.get("number") or details.get("volume") or ""
            found.place = float(number) if number.replace(".", "", 1).isdigit() and number.isascii() and len(number) < 8 else 0  # fmt: skip
            return json.dumps({"about": found.public(), "cover": True, "pages": told["pages"]}).encode()
        finally:
            pages.close()
    book = open_book(task)
    letters = sum(length(section.blocks) for section in book.sections)
    return json.dumps({"about": book.about.public(), "cover": bool(picture_kind(book.pictures(book.cover))), "letters": letters}).encode()  # fmt: skip


def cover_of(task: dict[str, Any]) -> bytes:
    if task["kind"] in PAGES:
        pages = open_pages(PAGES[task["kind"]], task["path"])
        try:
            told = json.loads(look(pages, sizes=False))
            return cover(pages, int(told["cover"]), int(task["edge"]))
        finally:
            pages.close()
    book = open_book(task)
    data = book.pictures(book.cover)
    if not picture_kind(data):
        raise Refused("missing")
    return shrink(io.BytesIO(data), int(task["edge"]), False)


class Pack:
    """Writes the prepared book: its parts one after the other, then the list of them, and then how long the list is."""

    def __init__(self, path: str) -> None:
        self._file: IO[bytes] = os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600), "wb")  # fmt: skip
        self._at = 0

    def close(self) -> None:
        self._file.close()

    def put(self, data: bytes) -> list[int]:
        if self._at + len(data) > MAX_PACK - 32 * 1024**2:
            raise Refused("large")
        self._file.write(data)
        place = [self._at, len(data)]
        self._at += len(data)
        return place

    def finish(self, listing: dict[str, Any]) -> None:
        data = json.dumps(listing, ensure_ascii=False, separators=(",", ":")).encode("utf-8", "replace")
        self._file.write(data + struct.pack(">Q", len(data)))


def _picture(data: bytes) -> tuple[bytes, str, int, int]:
    """Return a picture that every browser shows, in a good size. One that is broken is left out."""
    kind = picture_kind(data)
    try:
        with Image.open(io.BytesIO(data), formats=FORMATS) as image:
            width, height = image.size
            if width * height > MAX_PIXELS:
                return b"", "", 0, 0
        if kind and len(data) <= KEEP and max(width, height) <= MAX_SHOWN:
            return data, kind, width, height
        data = shrink(io.BytesIO(data), MAX_SHOWN, False)
        with Image.open(io.BytesIO(data), formats=["WEBP"]) as image:
            return data, "webp", *image.size
    except Exception:
        return b"", "", 0, 0


def prepare(task: dict[str, Any]) -> bytes:
    # The book comes first. If it is refused, nothing was written yet.
    book = None if task["kind"] in PAGES else open_book(task)
    with closing(Pack(task["into"])) as pack:
        pack.finish(_prepare_pages(task, pack) if book is None else _prepare_text(book, pack))
    return b"ok"


def _prepare_text(book: Book, pack: Pack) -> dict[str, Any]:
    told = prepared(book)
    pictures: dict[str, Any] = {}
    numbers: dict[
        str, str
    ] = {}  # Pages only get numbers for the pictures, and never a name from the inside of a book.

    def take(key: str) -> str:
        if key not in numbers:
            data, kind, width, height = _picture(book.pictures(key))
            numbers[key] = str(len(numbers) + 1) if data else ""
            if data:
                pictures[numbers[key]] = [*pack.put(data), kind, width, height]
        return numbers[key]

    sections = []
    for blocks in told["sections"]:
        _take_pictures(blocks, take, pictures)
        data = json.dumps(blocks, ensure_ascii=False, separators=(",", ":")).encode("utf-8", "replace")
        sections.append([*pack.put(data), length(blocks)])
    return {"text": True, "contents": told["contents"], "sections": sections, "pictures": pictures}


def _take_pictures(blocks: list[dict[str, Any]], take: Any, pictures: dict[str, Any]) -> None:
    for block in list(walk(blocks)):
        if block["t"] == "img":
            if number := take(block["src"]):
                block["src"], (block["w"], block["h"]) = number, pictures[number][3:5]
            else:  # Say at least what would be there.
                words = block.get("alt", "")
                names = {"ids": block["ids"]} if "ids" in block else {}
                block.clear()
                block.update({"t": "p", "r": [{"x": words, "i": 1}] if words else [], **names})
        for run in block.get("r", ()):
            if isinstance(run, dict) and "img" in run:
                if number := take(run["img"]):
                    run["img"], (run["w"], run["h"]) = number, pictures[number][3:5]
                else:
                    words = run.get("alt", "")
                    run.clear()
                    run["x"] = words


def _prepare_pages(task: dict[str, Any], pack: Pack) -> dict[str, Any]:
    pages = open_pages(PAGES[task["kind"]], task["path"])
    try:
        look(pages, sizes=False)  # Refuses files without pages, and with too many.
        sizes = [list(measure(pages, at)) for at in range(len(pages.pages))]
        sections, contents = [], []
        if isinstance(pages, PdfBook):
            contents = read_outline(pages.document)
            for at in range(len(pages.pages)):
                lines = read_lines(pages.document, at)
                data = json.dumps(lines, ensure_ascii=False, separators=(",", ":")).encode("utf-8", "replace")
                sections.append([*pack.put(data), sum(len(line[4]) for line in lines)])
        return {"text": False, "contents": contents, "sections": sections, "pictures": {}, "sizes": sizes}
    finally:
        pages.close()


def do(task: dict[str, Any]) -> bytes:
    if task["do"] == "page":
        pages = open_pages(PAGES[task["kind"]], task["path"])
        try:
            return page(pages, int(task["at"]), int(task["edge"]))
        finally:
            pages.close()
    return {"about": about, "cover": cover_of, "prepare": prepare}[task["do"]](task)


if __name__ == "__main__":
    serve(do, MAX_PACK)
