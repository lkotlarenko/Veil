# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Opens files of other programs, and writes documents and PDFs, in a separate process. See core/workers.py for the protocol.

A file of a stranger can be broken or made to attack the program that opens it. So this process gets little memory and
little time, and what it says about a file is checked again like something that a browser sent.
"""

from __future__ import annotations

import io
import json
import os
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

# This file is started alone, without anything of Veil. Let it find the rest of the source.
sys.path.append(str(Path(__file__).resolve().parents[3]))

import pypdfium2 as pdfium
import pypdfium2.raw as raw
from PIL import Image, ImageOps

from veil.addons.docs import compose
from veil.addons.docs.formats.common import Document, Look, Picture
from veil.core.media.picture_worker import (
    FORMATS,
    MAX_PIXELS,
    Refused,
    encode,
    on_paper,
    open_plain,
    serve,
    skip_empty_frames,
)
from veil.core.pdf import pdf_worker
from veil.core.pdf.cleaning import clean, unpack
from veil.core.pdf.objects import Name, Objects, Ref
from veil.core.text.blocks import Block, walk

MAX_FILE = 1024**3
EDGE = 4000  # The longest side of a picture in a document.
MAX_KEPT = 12 * 1000**2  # A larger picture becomes a JPG.
_FLAGS = raw.FPDF_NO_INCREMENTAL | raw.FPDF_SUBSET_NEW_FONTS


# --- Pictures ---


def picture(data: bytes) -> tuple[str, bytes, int, int]:
    """Write a picture again, so that only the picture itself is left. Of a moving one, the first part is taken."""
    try:
        with Image.open(io.BytesIO(data), formats=FORMATS) as image:
            if image.size[0] * image.size[1] > MAX_PIXELS:
                raise Refused("large")
            skip_empty_frames(image)
            sharp = image.format in {"PNG", "GIF", "BMP"}
            upright = ImageOps.exif_transpose(image)
            see_through = upright.mode in {"RGBA", "LA", "PA"} or "transparency" in upright.info
            shown = upright.convert("RGBA" if see_through else "RGB")
    except (OSError, ValueError, SyntaxError) as exc:
        raise Refused("picture") from exc
    shown.thumbnail((EDGE, EDGE), Image.Resampling.LANCZOS)
    if see_through or sharp:
        made = encode(shown, "PNG", 0, {})
        if len(made) <= MAX_KEPT:
            return "png", made, *shown.size
    return "jpg", encode(on_paper(shown), "JPEG", 90, {}), *shown.size


def packed(about: dict[str, Any], parts: list[bytes]) -> bytes:
    """An answer of several parts: how long the first one is, what it is about, and then the others."""
    head = json.dumps({**about, "sizes": list(map(len, parts))}).encode()
    return len(head).to_bytes(4, "big") + head + b"".join(parts)


def one_picture(path: str) -> bytes:
    with open_plain(path) as file:
        kind, data, width, height = picture(file.read())
    return packed({"kind": kind, "width": width, "height": height}, [data])


# --- Reading ---


def read(path: str, kind: str) -> bytes:
    with open_plain(path) as file:
        if kind == "docx":
            from veil.addons.docs.formats.docx_reader import DocxReader

            found = DocxReader(file).read()
        elif kind == "odt":
            from veil.addons.docs.formats.odt_reader import OdtReader

            found = OdtReader(file).read()
        else:
            from veil.addons.docs.formats.texts import read_text

            found = read_text(file, kind)
    return packed(*_told(found))


def paste(path: str) -> bytes:
    """A part of a web page or of another program that somebody pastes."""
    from veil.addons.docs.formats.texts import read_html

    with open_plain(path) as file:
        return packed(*_told(read_html(file.read().decode("utf-8", "replace"))))


def _told(found: Document) -> tuple[dict[str, Any], list[bytes]]:
    pictures: dict[str, Any] = {}
    parts: list[bytes] = []
    for key, data in found.pictures.items():
        try:
            kind, made, width, height = picture(data)
        except Refused:
            continue  # Such as drawings in a format that only Windows knows. The text is worth more.
        pictures[key] = {"kind": kind, "width": width, "height": height, "part": len(parts)}
        parts.append(made)
    return {
        "title": found.title,
        "look": found.look.public(),
        "blocks": found.blocks,
        "pictures": pictures,
    }, parts


# --- Writing ---


def write(task: dict[str, Any]) -> bytes:
    with open_plain(task["source"]) as file:
        given = json.loads(file.read())
    document = Document(given["blocks"], given["title"], Look.of(given["look"]))
    pictures = _pictures(document.blocks, task["pictures"])
    form, out = task["form"], task["out"]
    missing: set[str] = set()
    if form == "pdf":
        from veil.addons.docs.typeset import Typesetter

        result = pdfium.PdfDocument.new()
        try:
            missing = Typesetter(document, pictures, result).run()
            save(result, out, int(task["limit"]))
        finally:
            result.close()
    else:
        with _new_file(out) as target:
            if form == "docx":
                from veil.addons.docs.formats.docx_writer import DocxWriter

                DocxWriter(document, pictures).write(target)
            elif form == "odt":
                from veil.addons.docs.formats.odt_writer import OdtWriter

                OdtWriter(document, pictures).write(target)
            else:
                target.write(
                    _text(document, pictures, form, given.get("language", "")).encode("utf-8", "replace")
                )
    return json.dumps({"missing": len(missing)}).encode()


def _new_file(path: str) -> io.BufferedRandom:
    flags = os.O_RDWR | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    return os.fdopen(os.open(path, flags, 0o600), "w+b")


def _text(document: Document, pictures: dict[str, Picture], form: str, language: str) -> str:
    import base64

    from veil.core.text.blocks import plain_text
    from veil.core.text.html_writer import HtmlWriter
    from veil.core.text.markdown_writer import MarkdownWriter

    def address(key: str) -> str:
        found = pictures.get(key)
        kind = {"jpg": "jpeg"}.get(found.kind, found.kind) if found else ""
        return f"data:image/{kind};base64,{base64.b64encode(found.data).decode()}" if found else ""

    if form == "html":
        return HtmlWriter(address).write(document.blocks, document.title, document.look.face, language)
    if form == "md":
        return MarkdownWriter(address).write(document.blocks)
    return plain_text(document.blocks) + "\n"


def _pictures(blocks: list[Block], places: dict[str, str]) -> dict[str, Picture]:
    found: dict[str, Picture] = {}
    for block in walk(blocks):
        key = block.get("src") if block["t"] == "img" else None
        if key is None or key in found or key not in places:
            continue
        with open_plain(places[key]) as file:
            data = file.read()
        with Image.open(io.BytesIO(data), formats=["PNG", "JPEG"]) as image:
            kind = "png" if image.format == "PNG" else "jpg"
            found[key] = Picture(data, kind, image.width * 0.75, image.height * 0.75)
    return found


# --- PDFs ---


def save(document: pdfium.PdfDocument, out: str, limit: int) -> None:
    """Write it with only the letters in use, and say correctly what kind of fonts they are."""
    first = f"{out}.new"
    with pdf_worker.new_file(first, limit) as target:
        document.save(target, flags=_FLAGS)
    with pdf_worker.mapped(first) as objects:
        settle_fonts(objects)
        clean(objects, comments=True)
        with pdf_worker.new_file(out, limit) as target:
            objects.write(target.write)
    Path(first).unlink()


def settle_fonts(objects: Objects) -> None:
    """PDFium calls every font TrueType. Those with other outlines, such as many for Chinese, need their own names."""
    for value in list(objects.values.values()):
        if not isinstance(value, dict) or value.get(b"Subtype") != b"CIDFontType2":
            continue
        about = objects.resolve(value.get(b"FontDescriptor"))
        place = about.get(b"FontFile2") if isinstance(about, dict) else None
        if not isinstance(place, Ref) or not isinstance(about, dict) or not objects.is_stream(place):
            continue
        data, stream = objects.stream(place), objects.values[place]
        if not isinstance(stream, dict):
            continue
        if b"Filter" in stream:
            data = unpack(data)
        if data[:4] != b"OTTO":
            continue
        value[b"Subtype"] = Name(b"CIDFontType0")
        value.pop(b"CIDToGIDMap", None)
        about[b"FontFile3"] = about.pop(b"FontFile2")
        stream[b"Subtype"] = Name(b"OpenType")


def fields(path: str) -> bytes:
    with pdf_worker.opened(path) as document:
        pdf_worker.for_changes(document)
        return json.dumps(compose.fields(document)).encode()


def paper(task: dict[str, Any]) -> bytes:
    """Write a PDF from pages of others, with what somebody filled in and put onto them."""
    with open_plain(task["plan"]) as file:
        plan = json.loads(file.read())
    out, limit = Path(task["out"]), int(task["limit"])
    sources = []
    for at, source in enumerate(plan["sources"]):
        if source["values"]:
            filled = out.with_name(f"filled-{at}.pdf")
            with pdf_worker.opened(source["path"]) as document:
                pdf_worker.for_changes(document)
                compose.fill(document, source["values"])
                with pdf_worker.new_file(str(filled), limit) as target:
                    document.save(target, flags=raw.FPDF_NO_INCREMENTAL)
            source = {**source, "path": str(filled)}
        sources.append({"path": source["path"], "kind": "pdf"})
    joined = out.with_name("joined.pdf")
    pages = plan["pages"]
    for at, size in enumerate(sorted({tuple(page["size"]) for page in pages if page["source"] is None})):
        # An empty page comes from a small file of its own.
        blank = out.with_name(f"blank-{at}.pdf")
        document = pdfium.PdfDocument.new()
        document.new_page(*size).close()
        with pdf_worker.new_file(str(blank), limit) as target:
            document.save(target)
        document.close()
        for page in pages:
            if page["source"] is None and tuple(page["size"]) == size:
                page |= {"source": len(sources), "at": 0}
        sources.append({"path": str(blank), "kind": "pdf"})
    # What lies on a page turns with it, so the pages are turned at the end.
    pdf_worker.join(str(joined), sources, [[page["source"], page["at"], 0] for page in pages], {}, limit)

    def finish(document: pdfium.PdfDocument, place: str) -> None:
        for at, page in enumerate(pages):
            if page["turn"] % 360:
                sheet = document[at]
                sheet.set_rotation((sheet.get_rotation() + page["turn"]) % 360)
                sheet.close()
        save(document, place, limit)

    missing = compose.compose(out, str(joined), pages, task["pictures"], finish)
    return json.dumps({"missing": len(missing)}).encode()


def do(task: dict[str, Any]) -> bytes:
    work: dict[str, Callable[[], bytes]] = {
        "picture": lambda: one_picture(task["path"]),
        "read": lambda: read(task["path"], task["kind"]),
        "paste": lambda: paste(task["path"]),
        "write": lambda: write(task),
        "fields": lambda: fields(task["path"]),
        "paper": lambda: paper(task),
    }
    return work[task["do"]]()


if __name__ == "__main__":
    serve(do, MAX_FILE)
