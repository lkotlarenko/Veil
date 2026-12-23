# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Opens, draws and writes PDFs in a separate process. See core/workers.py for the protocol.

A PDF can be broken or made to attack the program that opens it, so this process gets little memory, little time and
no right to write more than announced. A new PDF is made in two steps: PDFium copies the pages, and then
cleaning.py takes out everything that nobody sees. The result is opened again before it counts.
"""

from __future__ import annotations

import io
import json
import mmap
import os
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, BinaryIO

# This file is started alone, without anything of Veil. Let it find the rest of the source.
sys.path.append(str(Path(__file__).resolve().parents[3]))

import pypdfium2 as pdfium
import pypdfium2.raw as raw
from PIL import Image

from veil.addons.pdf.cleaning import clean, clean_jpeg, filters, unpack
from veil.addons.pdf.objects import Name, Objects, Value
from veil.core.media.picture_worker import (
    FORMATS,
    MAX_PIXELS,
    Refused,
    encode,
    on_paper,
    open_plain,
    open_upright,
    serve,
    shrink,
)

MAX_PAGES = 3000
MAX_FILE = 1024**3
MAX_EDGE = 20_000.0  # Points. The largest page that the format knows has 14,400.
LARGEST_PICTURE = 10_000
SMALLEST_PICTURE = 32  # Smaller ones are lines and dots, which only get worse.
WORTH_IT = 0.9
PAPERS = {"a4": (595.28, 841.89), "letter": (612.0, 792.0)}  # Points.
PICTURE_POINTS = 841.89  # The longer side of a page that is as large as its picture.


@contextmanager
def opened(path: str) -> Iterator[pdfium.PdfDocument]:
    with open_plain(path) as file:
        try:
            document = pdfium.PdfDocument(file)
        except pdfium.PdfiumError as exc:
            raise Refused("locked" if "assword" in str(exc) else "broken") from exc
        try:
            if not len(document):
                raise Refused("empty")
            if len(document) > MAX_PAGES:
                raise Refused("crowded")
            yield document
        finally:
            document.close()


def is_protected(document: pdfium.PdfDocument) -> bool:
    return bool(raw.FPDF_GetSecurityHandlerRevision(document) != -1)


def for_changes(document: pdfium.PdfDocument) -> pdfium.PdfDocument:
    """A PDF that opens but is encrypted has rules by its author. Veil does not get around them."""
    if is_protected(document):
        raise Refused("protected")
    return document


def look(path: str) -> bytes:
    with opened(path) as document:
        sizes = []
        for at in range(len(document)):
            width, height = document.get_page_size(at)
            sizes.append([round(min(width, MAX_EDGE), 1), round(min(height, MAX_EDGE), 1)])
        details = {
            name: str(value)[:300] for name, value in document.get_metadata_dict(skip_empty=True).items()
        }
        answer = {"pages": len(document), "sizes": sizes, "details": details, "protected": is_protected(document),
                  "form": document.get_formtype() != raw.FORMTYPE_NONE}  # fmt: skip
        return json.dumps(answer).encode()


def draw(path: str, at: int, edge: int, form: str, quality: int, dots: int) -> bytes:
    """Draw a page. ``edge`` is its longer side, or ``dots`` the number for each inch."""
    with opened(path) as document:
        if not 0 <= at < len(document):
            raise Refused("missing")
        if dots:
            for_changes(document)
        if document.get_formtype() != raw.FORMTYPE_NONE:
            document.init_forms()  # Otherwise, what somebody wrote into a form would be missing.
        page = document[at]
        longer = max(*page.get_size(), 1)
        scale = min(dots / 72 if dots else edge / longer, LARGEST_PICTURE / longer)
        picture = page.render(scale=scale, may_draw_forms=True).to_pil().convert("RGB")
        if form == "WEBP":
            result = io.BytesIO()
            picture.save(result, form, quality=quality, method=2)
            return result.getvalue()
        return encode(picture, form, quality, {"dpi": (dots, dots)} if dots else {})


def small(path: str, edge: int) -> bytes:
    """A small copy of a picture that becomes a page."""
    with open_plain(path) as file:
        return shrink(file, edge, False)


class Limited:
    """Takes what PDFium writes, up to a limit."""

    def __init__(self, file: BinaryIO, limit: int) -> None:
        self._file = file
        self._left = limit
        self.full = False

    def write(self, data: Any) -> int:
        """PDFium calls this and cannot take an exception, so that what is too much is only left out."""
        self._left -= len(data)
        self.full = self.full or self._left < 0
        return len(data) if self.full else self._file.write(data)


@contextmanager
def new_file(path: str, limit: int) -> Iterator[Limited]:
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    with os.fdopen(os.open(path, flags, 0o600), "wb") as file:
        target = Limited(file, limit)
        try:
            yield target
        except (OSError, pdfium.PdfiumError) as exc:
            if target.full:
                raise Refused("large") from exc
            raise
    if target.full:
        raise Refused("large")


# --- Putting pages together ---


def join(
    out: str, sources: list[dict[str, Any]], pages: list[list[int]], paper: dict[str, Any], limit: int
) -> bytes:
    """Write a new PDF. A page is the number of its source, its place there and how far it is turned."""
    result = pdfium.PdfDocument.new()
    order: list[int] = [0] * len(pages)
    try:
        for number, source in enumerate(sources):
            wanted = [index for index, page in enumerate(pages) if page[0] == number]
            for index, place in zip(wanted, range(len(result), len(result) + len(wanted)), strict=True):
                order[index] = place
            if source["kind"] == "image":
                for _ in wanted:
                    add_picture(result, source["path"], paper)
                continue
            with opened(source["path"]) as document:
                for_changes(document)
                places = [pages[index][1] for index in wanted]
                if any(not 0 <= place < len(document) for place in places):
                    raise Refused("missing")
                settle_forms(document, places)
                result.import_pages(document, places)
        if len(result) != len(pages):
            raise Refused("broken")
        if order != sorted(order):
            moved = (raw.c_int * len(order))(*order)
            if not raw.FPDF_MovePages(result, moved, len(order), 0):
                raise Refused("broken")
        for index, (_, _, turn) in enumerate(pages):
            if turn % 360:
                page = result[index]
                page.set_rotation((page.get_rotation() + turn) % 360)
                page.close()
        with new_file(out, limit) as target:
            result.save(target)
    finally:
        result.close()
    return b"done"


def settle_forms(document: pdfium.PdfDocument, places: list[int]) -> None:
    """Draw filled-in fields onto their pages. A form does not survive the copy, but what is written in it does."""
    if document.get_formtype() == raw.FORMTYPE_NONE:
        return
    document.init_forms()
    for place in places:
        page = document[place]
        page.flatten()
        page.close()


def add_picture(result: pdfium.PdfDocument, path: str, paper: dict[str, Any]) -> None:
    data = page_picture(path)
    image = pdfium.PdfImage.new(result)
    image.load_jpeg(io.BytesIO(data), inline=True)
    width, height = image.get_px_size()
    size = PAPERS.get(paper["size"])
    margin = float(paper["margin"])
    if size is None:
        scale = PICTURE_POINTS / max(width, height)
        size = max(width * scale, 3) + 2 * margin, max(height * scale, 3) + 2 * margin
    elif width > height:
        size = size[1], size[0]
    scale = min((size[0] - 2 * margin) / width, (size[1] - 2 * margin) / height)
    page = result.new_page(*size)
    matrix = pdfium.PdfMatrix().scale(width * scale, height * scale)
    image.set_matrix(matrix.translate((size[0] - width * scale) / 2, (size[1] - height * scale) / 2))
    page.insert_obj(image)
    page.gen_content()
    page.close()


def page_picture(path: str) -> bytes:
    """Return a picture as a JPEG for a page. One that already fits is not written again, so it stays as good as it is."""
    with (
        open_plain(path) as file,
        Image.open(file, formats=FORMATS) as image,
    ):
        fits = (
            image.format == "JPEG" and image.mode in {"L", "RGB"} and image.getexif().get(0x0112, 1) == 1
            and image.size[0] * image.size[1] <= MAX_PIXELS
        )  # fmt: skip
        if fits:
            image.load()
            file.seek(0)
            return clean_jpeg(file.read())
    picture, _, extra = open_upright(path)
    return encode(on_paper(picture), "JPEG", 92, extra)


# --- Making it clean and small ---


@contextmanager
def mapped(path: str) -> Iterator[Objects]:
    with open_plain(path) as file, mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ) as data:
        yield Objects(data)


def pictures(path: str) -> bytes:
    """Return the numbers of the pictures that may become smaller."""
    with mapped(path) as objects:
        used = objects.used()
        return json.dumps([number for number in used if can_shrink(objects, number)]).encode()


def can_shrink(objects: Objects, number: int) -> bool:
    value = objects.values[number]
    if not objects.is_stream(number) or not isinstance(value, dict) or value.get(b"Subtype") != b"Image":
        return False
    if (
        value.get(b"BitsPerComponent") != b"8"
        or value.get(b"ImageMask") == b"true"
        or isinstance(objects.resolve(value.get(b"Mask")), list)
    ):
        return False
    mask = objects.resolve(value.get(b"SMask"))
    if b"Decode" in value or (isinstance(mask, dict) and b"Matte" in mask):
        return False
    width, height = _number(value.get(b"Width")), _number(value.get(b"Height"))
    return (
        min(width, height) >= SMALLEST_PICTURE and width * height <= MAX_PIXELS
        and filters(objects, value) in ([b"DCTDecode"], [b"FlateDecode"])
        and channels(objects, value.get(b"ColorSpace")) in {1, 3}
    )  # fmt: skip


def _number(value: Value) -> int:
    return int(value) if isinstance(value, bytes) and value.isdigit() else 0


def channels(objects: Objects, space: Value) -> int:
    space = objects.resolve(space)
    if isinstance(space, Name):
        return {b"DeviceGray": 1, b"DeviceRGB": 3}.get(bytes(space), 0)
    if isinstance(space, list) and len(space) == 2 and space[0] == b"ICCBased":
        profile = objects.resolve(space[1])
        return _number(profile.get(b"N")) if isinstance(profile, dict) else 0
    return 0


def shrink_picture(path: str, number: int, edge: int, quality: int) -> bytes:
    """Return a smaller JPEG for a picture, or ``-`` if it is better left as it is."""
    with mapped(path) as objects:
        if number not in objects.values or not can_shrink(objects, number):
            raise Refused("missing")
        value = objects.values[number]
        size = _number(value[b"Width"]), _number(value[b"Height"])
        mode = "L" if channels(objects, value[b"ColorSpace"]) == 1 else "RGB"
        data = objects.stream(number)
        picture: Image.Image
        if filters(objects, value) == [b"DCTDecode"]:
            picture = Image.open(io.BytesIO(data), formats=["JPEG"])
            if picture.size != size or picture.mode != mode:
                return b"-"
            picture.draft(mode, (min(edge, size[0]) * 2, min(edge, size[1]) * 2))
        else:
            unpacked = plain_pixels(objects, value, data, size, mode)
            if unpacked is None:
                return b"-"
            picture = unpacked
        scale = min(1.0, edge / max(size))
        new = max(1, round(size[0] * scale)), max(1, round(size[1] * scale))
        smaller = picture.convert(mode)
        if smaller.size != new:
            smaller = smaller.resize(new, Image.Resampling.LANCZOS)
        result = encode(smaller, "JPEG", quality, {})
        return result if len(result) < len(data) * WORTH_IT else b"-"


def plain_pixels(
    objects: Objects, value: dict[bytes, Value], data: bytes, size: tuple[int, int], mode: str
) -> Image.Image | None:
    """Unpack a picture that is not a JPEG. Its lines may be stored like those of a PNG."""
    parameters = objects.resolve(value.get(b"DecodeParms")) or {}
    if isinstance(parameters, list):
        parameters = objects.resolve(parameters[0]) if len(parameters) == 1 else None
    if not isinstance(parameters, dict):
        return None
    line = size[0] * len(mode)
    predictor = _number(parameters.get(b"Predictor", b"1"))
    pixels = unpack(data)
    if predictor == 1:
        return (
            Image.frombytes(mode, size, pixels[: line * size[1]]) if len(pixels) >= line * size[1] else None
        )
    fits = (
        _number(parameters.get(b"Colors", b"1")) == len(mode)
        and _number(parameters.get(b"Columns", b"1")) == size[0]
    )
    if predictor < 10 or not fits or len(pixels) < (line + 1) * size[1]:
        return None
    return Image.open(io.BytesIO(as_png(data, size, mode)), formats=["PNG"])


def as_png(data: bytes, size: tuple[int, int], mode: str) -> bytes:
    import zlib

    def part(name: bytes, content: bytes) -> bytes:
        return (
            len(content).to_bytes(4, "big") + name + content + zlib.crc32(name + content).to_bytes(4, "big")
        )

    head = (
        size[0].to_bytes(4, "big") + size[1].to_bytes(4, "big") + bytes([8, 0 if mode == "L" else 2, 0, 0, 0])
    )
    return b"\x89PNG\r\n\x1a\n" + part(b"IHDR", head) + part(b"IDAT", data) + part(b"IEND", b"")


def finish(path: str, out: str, comments: bool, smaller: dict[str, str], limit: int) -> bytes:
    """Write the clean file. ``smaller`` has the files with new pictures, by the number of the old ones."""
    with mapped(path) as objects:
        for number, name in smaller.items():
            put_picture(objects, int(number), name)
        found = clean(objects, comments=comments)
        with new_file(out, limit) as target:
            objects.write(target.write)
    check(path, out)
    return json.dumps(found).encode()


def put_picture(objects: Objects, number: int, name: str) -> None:
    if number not in objects.values or not can_shrink(objects, number):
        raise Refused("missing")
    with open_plain(name) as file:
        data = file.read()
    with Image.open(io.BytesIO(data), formats=["JPEG"]) as picture:
        width, height = picture.size
    value = objects.values[number]
    value.pop(b"DecodeParms", None)
    value |= {b"Filter": Name(b"DCTDecode"), b"Width": b"%d" % width, b"Height": b"%d" % height}
    objects.replace(number, data)


def check(before: str, after: str) -> None:
    """Open the new file. It has the same pages, and a second cleaning finds nothing."""
    with opened(before) as old, opened(after) as new:
        if len(old) != len(new) or any(
            old.get_page_size(at) != new.get_page_size(at) for at in range(len(old))
        ):
            raise Refused("broken")
    with mapped(after) as objects:
        left = clean(objects)
        if any(left[name] for name in left if name != "comments"):
            raise Refused("unclean")


def do(task: dict[str, Any]) -> bytes:
    kind = task["do"]
    work: dict[str, Callable[[], bytes]] = {
        "look": lambda: look(task["path"]),
        "draw": lambda: draw(task["path"], int(task["at"]), int(task["edge"]), task["form"], int(task["quality"]), int(task["dots"])),
        "small": lambda: small(task["path"], int(task["edge"])),
        "join": lambda: join(task["out"], task["sources"], task["pages"], task["paper"], int(task["limit"])),
        "pictures": lambda: pictures(task["path"]),
        "shrink": lambda: shrink_picture(task["path"], int(task["number"]), int(task["edge"]), int(task["quality"])),
        "finish": lambda: finish(task["path"], task["out"], bool(task["comments"]), task["smaller"], int(task["limit"])),
    }  # fmt: skip
    return work[kind]()


if __name__ == "__main__":
    serve(do, MAX_FILE)
