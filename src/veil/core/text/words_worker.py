# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Takes only the words out of a PDF or a document, in a separate process. See core/workers.py for the protocol.

A file of a stranger can be broken or made to attack the program that opens it. This process gets little memory and time, and
writes nothing. Its answer is plain text.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any, BinaryIO
from xml.etree.ElementTree import Element

# This file is started alone, without anything of Veil. Let it find the rest of the source.
sys.path.append(str(Path(__file__).resolve().parents[3]))

from veil.core.media.picture_worker import Refused, open_plain, read_whole, serve
from veil.core.packed import MAX_PART, Packed
from veil.core.text.blocks import plain_text
from veil.core.text.html_reader import HtmlReader
from veil.core.text.plain_reader import decode

MAX_DEPTH = 60
_LEFT_OUT = {"instrText", "delText", "fldData", "annotation", "tracked-changes"}


def _name(element: Element) -> str:
    return str(element.tag).rpartition("}")[2]


def _pieces(element: Element, depth: int = 0) -> Iterator[str]:
    """The texts of Word and OpenDocument, which have different names for the same few things."""
    name = _name(element)
    if name in _LEFT_OUT or depth > MAX_DEPTH:
        return
    if name in {"tab", "line-break", "br", "cr"}:
        yield "\t" if name == "tab" else "\n"
    elif name == "s":  # Several blanks in OpenDocument.
        count = next((value for key, value in element.attrib.items() if key.endswith("}c")), "1")
        yield " " * (min(100, int(count)) if count.isascii() and count.isdigit() and len(count) < 5 else 1)
    words = name in {"t", "p", "h", "span", "a"}
    if words and element.text:
        yield element.text
    for child in element:
        yield from _pieces(child, depth + 1)
        if words and child.tail:
            yield child.tail
    if name in {"p", "h"}:
        yield "\n"
    elif name in {"tc", "table-cell"}:
        yield "\t"
    elif name in {"tr", "table-row"}:
        yield "\n"


def _packed(file: BinaryIO) -> str:
    box = Packed(file)
    if b"encryption-data" in (box.read("META-INF/manifest.xml") or b""):
        raise Refused("locked")
    tree = box.tree("word/document.xml")
    if tree is None:
        tree = box.tree("content.xml")
    if tree is None:
        raise Refused("broken")
    return "".join(_pieces(tree))


def _pdf(path: str) -> str:
    from veil.core.pdf.pdf_worker import opened

    found = []
    with opened(path) as document:
        for at in range(len(document)):
            page = document[at]
            text = page.get_textpage()
            found.append(text.get_text_bounded().replace("\r\n", "\n"))
            text.close()
            page.close()
    return "\n\n".join(found)


def read(path: str, kind: str) -> str:
    if kind == "pdf":
        return _pdf(path)
    with open_plain(path) as file:
        if kind in {"docx", "odt"}:
            return _packed(file)
        data = read_whole(file, MAX_PART)
    if b"\0" in data[:4096] and not data.startswith((b"\xff\xfe", b"\xfe\xff")):
        raise Refused("broken")
    text = decode(data)
    if kind != "html":
        return text
    return plain_text(HtmlReader(lambda _address: "", lambda address: address, names=False).read(text).blocks)


def do(task: dict[str, Any]) -> bytes:
    text = read(task["path"], task["kind"]).replace("\0", "")
    most = int(task["most"])
    lines = [line.rstrip() for line in text.splitlines()]
    # Pages and cells leave many empty lines, which a reader has no use for.
    kept = [line for at, line in enumerate(lines) if line or (at and lines[at - 1])]
    found = "\n".join(kept).strip()
    return json.dumps({"text": found[:most], "whole": len(found)}).encode()


if __name__ == "__main__":
    serve(do)
