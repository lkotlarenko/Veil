# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Plain text, Markdown and web pages. A web page brings its texts and the pictures that are inside of the file itself."""

from __future__ import annotations

import base64
import binascii
import re
from html import unescape
from typing import BinaryIO

from veil.addons.docs.formats.common import MAX_PICTURE, Document, Pictures, tidy
from veil.core.media.picture_worker import Refused
from veil.core.packed import MAX_PART
from veil.core.text.blocks import own_text
from veil.core.text.checked import web_link
from veil.core.text.colours import ink_name, paint_name
from veil.core.text.css import Sheet
from veil.core.text.html_reader import HtmlReader
from veil.core.text.markdown_reader import MarkdownReader
from veil.core.text.plain_reader import decode, read_plain

_DATA = re.compile(r"data:image/(?:png|jpeg|jpg|gif|webp|avif|bmp);base64,", re.IGNORECASE)
_CHARSET = re.compile(rb"""<meta[^>]{0,200}charset\s*=\s*["']?\s*([\w-]{2,30})""", re.IGNORECASE)
_TITLE = re.compile(r"<title[^>]{0,200}>([^<]{0,1000})</title", re.IGNORECASE)
_STYLES = re.compile(r"<style[^>]*>(.{0,1000000}?)</style", re.IGNORECASE | re.S)


def _inside(address: str) -> bytes | None:
    """A picture that is part of its own address. Every other address stays unread."""
    found = _DATA.match(address)
    if found is None or len(address) > MAX_PICTURE * 4 // 3 + 100:
        return None
    try:
        return base64.b64decode(
            re.sub(r"\s+|%0A", "", address[found.end() :]).replace("%3D", "="), validate=True
        )
    except (binascii.Error, ValueError):
        return None


def read_html(text: str) -> Document:
    pictures = Pictures(_inside)
    sheet = Sheet()
    for found in list(_STYLES.finditer(text))[:20]:
        sheet.read(found[1])
    told = HtmlReader(pictures.take, web_link, sheet, ink_name, paint_name, names=False).read(text)
    title = " ".join(unescape(named[1]).split())[:200] if (named := _TITLE.search(text)) else ""
    return Document(tidy(told.blocks), title, pictures=pictures.found)


def read_text(file: BinaryIO, kind: str) -> Document:
    data = file.read(MAX_PART + 1)
    if len(data) > MAX_PART:
        raise Refused("large")
    if b"\0" in data[:4096] and not data.startswith((b"\xff\xfe", b"\xfe\xff")):
        raise Refused("broken")
    if kind == "html":
        named = _CHARSET.search(data[:4096])
        try:
            text = data.decode(named[1].decode("ascii") if named else "utf-8")
        except (LookupError, UnicodeDecodeError):
            text = decode(data)
        return read_html(text)
    text = decode(data)
    if kind == "md":
        pictures = Pictures(_inside)
        blocks = MarkdownReader(web_link, pictures.take).read(text)
        first = blocks[0] if blocks else {"t": ""}
        title = " ".join(own_text(first).split())[:200] if first["t"] == "h" else ""
        return Document(tidy(blocks), title, pictures=pictures.found)
    return Document(read_plain(text))
