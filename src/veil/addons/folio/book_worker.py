# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Opens comics and books in a separate process. See core/workers.py for the protocol.

A book can be broken or made to attack the program that opens it. So nothing is ever unpacked to the
disk: names inside of a book are only text, and every page is read with a limit. A page is
answered as the picture that lies in the book, or as a smaller copy.
"""

from __future__ import annotations

import io
import json
import os
import stat
import sys
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any, BinaryIO

# This file is started alone, without anything of Veil. Let it find the rest of the source.
sys.path.append(str(Path(__file__).resolve().parents[3]))

from PIL import Image

from veil.addons.folio.drawing import draw
from veil.addons.folio.drawing import measure as measure_picture
from veil.addons.folio.names import is_picture
from veil.core.media.picture_worker import FORMATS, MAX_PIXELS, Refused, open_plain, serve, shrink
from veil.core.naming import natural
from veil.core.xml import BadXml, read_xml

PLAIN = {"JPEG", "PNG", "WEBP", "GIF", "AVIF"}  # Every browser shows these.
MAX_PAGES = 5000
MAX_ENTRIES = 20_000
MAX_PAGE = 64 * 1024**2
MAX_DETAILS = 1024**2
HEAD = 256 * 1024
COVER = 320
PDF_EDGE = 2200
LARGEST_EDGE = 6000
TEXTS = {
    "Series": "series", "Title": "title", "Number": "number", "Volume": "volume", "Summary": "about",
    "Writer": "writers", "Penciller": "artists", "Genre": "genres", "Tags": "tags", "Web": "link",
    "LanguageISO": "language", "Manga": "manga", "AgeRating": "rating",
}  # fmt: skip


class ZipBook:
    def __init__(self, path: str) -> None:
        self._file = open_plain(path)
        self._archive = zipfile.ZipFile(self._file)
        entries = self._archive.infolist()
        if len(entries) > MAX_ENTRIES:
            raise Refused("crowded")
        names = [entry.filename.replace("\\", "/") for entry in entries]
        found = [(natural(name), at) for at, name in enumerate(names) if is_picture(name)]
        self.pages = [entries[at] for _, at in sorted(found)][: MAX_PAGES + 1]
        self._details = next(
            (
                entry
                for entry, name in zip(entries, names, strict=True)
                if PurePosixPath(name).name == "ComicInfo.xml"
            ),
            None,
        )

    def open(self, at: int) -> BinaryIO:
        return self._open(self.pages[at], MAX_PAGE)

    def _open(self, entry: zipfile.ZipInfo, limit: int) -> BinaryIO:
        """Read one part. What it announces about its size is not trusted."""
        if entry.flag_bits & 1:
            raise Refused("locked")
        if entry.compress_type not in {zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED}:
            raise Refused("packed")
        with self._archive.open(entry) as part:
            data = part.read(limit + 1)
        if len(data) > limit:
            raise Refused("large")
        return io.BytesIO(data)

    def details(self) -> bytes:
        return self._open(self._details, MAX_DETAILS).read() if self._details else b""

    def close(self) -> None:
        self._archive.close()
        self._file.close()


class FolderBook:
    """A folder with pictures. Links are left out, so nothing outside of it is ever read."""

    def __init__(self, path: str) -> None:
        self._folder = path
        with os.scandir(path) as entries:
            names = [entry.name for entry in entries if entry.is_file(follow_symlinks=False)]
        self.pages = sorted((name for name in names if is_picture(name)), key=natural)[: MAX_PAGES + 1]
        self._names = names

    def open(self, at: int) -> BinaryIO:
        return self._open(self.pages[at], MAX_PAGE)

    def _open(self, name: str, limit: int) -> BinaryIO:
        with open_plain(os.path.join(self._folder, name)) as file:  # noqa: PTH118 - no other use of paths here
            info = os.fstat(file.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
                raise Refused("large")
            return io.BytesIO(file.read(limit))

    def details(self) -> bytes:
        return self._open("ComicInfo.xml", MAX_DETAILS).read() if "ComicInfo.xml" in self._names else b""

    def close(self) -> None:
        pass


class PdfBook:
    """The pages of a PDF, drawn as pictures. Scripts, forms and links in it do nothing."""

    def __init__(self, path: str) -> None:
        import pypdfium2

        self._file = open_plain(path)
        try:
            self._document = pypdfium2.PdfDocument(self._file)
        except pypdfium2.PdfiumError as exc:
            self._file.close()
            raise Refused("locked" if "assword" in str(exc) else "broken") from exc
        self.pages = range(min(len(self._document), MAX_PAGES + 1))

    def size(self, at: int) -> tuple[int, int]:
        width, height = self._document.get_page_size(at)
        scale = PDF_EDGE / max(width, height, 1)
        return max(1, round(width * scale)), max(1, round(height * scale))

    def draw(self, at: int, edge: int, form: str = "JPEG") -> bytes:
        page = self._document[at]
        width, height = page.get_size()
        scale = min(edge / max(width, height, 1), 20)
        picture = page.render(scale=scale, may_draw_forms=False).to_pil().convert("RGB")
        result = io.BytesIO()
        if form == "JPEG":
            picture.save(result, form, quality=90, subsampling=0)
        else:
            picture.save(result, form, quality=80, method=3)
        return result.getvalue()

    def about(self) -> dict[str, str]:
        found = self._document.get_metadata_dict(skip_empty=True)
        texts = {"title": found.get("Title", ""), "writers": found.get("Author", "")}
        return {name: str(value)[:500] for name, value in texts.items() if value}

    def close(self) -> None:
        self._document.close()
        self._file.close()


Book = ZipBook | FolderBook | PdfBook
KINDS: dict[str, type[Book]] = {"zip": ZipBook, "images": FolderBook, "pdf": PdfBook}


def read_details(data: bytes) -> tuple[dict[str, str], int]:
    """Read ComicInfo.xml. Return its texts and which page is the cover."""
    try:
        root = read_xml(data)
    except BadXml:
        return {}, 0
    texts, cover = {}, 0
    for part in root:
        name = TEXTS.get(part.tag)
        if name and part.text and part.text.strip():
            texts[name] = part.text.strip()[: 10_000 if name == "about" else 500]
    for page in root.iterfind("Pages/Page"):
        number = page.get("Image", "")
        if page.get("Type") == "FrontCover" and number.isascii() and number.isdigit() and len(number) < 6:
            cover = int(number)
            break
    return texts, cover


def measure(book: Book, at: int) -> tuple[int, int]:
    """Return the width and height of a page, or zeros if it cannot be read."""
    if isinstance(book, PdfBook):
        return book.size(at)
    try:
        file = book.open(at)
        for data in (file.read(HEAD), None):  # The beginning is mostly enough.
            try:
                with Image.open(file if data is None else io.BytesIO(data), formats=FORMATS) as image:
                    turned = (
                        image.getexif().get(0x0112, 1) in {5, 6, 7, 8} if image.format == "JPEG" else False
                    )
                    return image.size[::-1] if turned else image.size
            except Exception:
                file.seek(0)
    except Exception:
        return 0, 0  # The page itself says later what is wrong.
    return 0, 0


def look(book: Book, sizes: bool) -> bytes:
    if not book.pages:
        raise Refused("empty")
    if len(book.pages) > MAX_PAGES:
        raise Refused("crowded")
    answer: dict[str, Any] = {"pages": len(book.pages)}
    if sizes:
        answer["sizes"] = [measure(book, at) for at in range(len(book.pages))]
    elif isinstance(book, PdfBook):
        answer.update(details=book.about(), cover=0)
    else:
        try:
            answer["details"], answer["cover"] = read_details(book.details())
        except Refused:
            answer["details"], answer["cover"] = {}, 0
    return json.dumps(answer).encode()


def page(book: Book, at: int, edge: int) -> bytes:
    if not 0 <= at < len(book.pages):
        raise Refused("missing")
    if isinstance(book, PdfBook):
        return book.draw(at, min(edge, LARGEST_EDGE) or PDF_EDGE)
    return fit(book.open(at), edge)


def fit(file: BinaryIO, edge: int) -> bytes:
    """Return a picture as it is, if a browser can show it and it is small enough. Otherwise a copy."""
    with Image.open(file, formats=FORMATS) as image:
        form, pixels = image.format, image.size[0] * image.size[1]
        if pixels > MAX_PIXELS:
            raise Refused("large")
        if form in PLAIN and (not edge or max(image.size) <= edge or getattr(image, "is_animated", False)):
            file.seek(0)
            return file.read()
    file.seek(0)
    return shrink(file, edge or LARGEST_EDGE, False)


def cover(book: Book, at: int) -> bytes:
    at = at if 0 <= at < len(book.pages) else 0
    if isinstance(book, PdfBook):
        return book.draw(at, COVER * 2, "WEBP")
    return shrink(book.open(at), COVER, True)


def do(task: dict[str, Any]) -> bytes:
    if task["do"] == "shrink":  # A picture from the internet that was already saved.
        with open_plain(task["path"]) as file:
            return shrink(file, COVER, True)
    if task["do"] == "measure":  # Pictures that an extension works with.
        return json.dumps(measure_picture(task["path"])).encode()
    if task["do"] == "draw":
        return draw(int(task["width"]), int(task["height"]), task["steps"], task["paths"], bool(task["last"]))
    if task.get("kind") == "picture":  # A page from the internet.
        with open_plain(task["path"]) as file:
            return fit(io.BytesIO(file.read(MAX_PAGE)), int(task["edge"]))
    try:
        book = KINDS[task["kind"]](task["path"])
    except (zipfile.BadZipFile, EOFError, NotImplementedError) as exc:
        raise Refused("broken") from exc
    try:
        if task["do"] == "look":
            return look(book, bool(task["sizes"]))
        return (
            page(book, int(task["at"]), int(task["edge"]))
            if task["do"] == "page"
            else cover(book, int(task["at"]))
        )
    finally:
        book.close()


if __name__ == "__main__":
    serve(do)
