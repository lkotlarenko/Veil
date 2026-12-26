# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Plain text and Markdown."""

from __future__ import annotations

import re
from pathlib import PurePath
from typing import BinaryIO

from veil.addons.books.formats.common import MAX_TEXT, About, Book, Section
from veil.core.media.picture_worker import Refused
from veil.core.text.blocks import own_text
from veil.core.text.markdown_reader import MarkdownReader
from veil.core.text.plain_reader import decode, read_plain

_FRONT = re.compile(r"\A---[ \t]*\n(.{0,10000}?)\n---[ \t]*\n", re.S)


def read_text(file: BinaryIO, kind: str, name: str) -> Book:
    data = file.read(MAX_TEXT + 1)
    if len(data) > MAX_TEXT:
        raise Refused("large")
    if b"\0" in data[:4096] and not data.startswith((b"\xff\xfe", b"\xfe\xff")):
        raise Refused("broken")
    text = decode(data)
    about = About(title=PurePath(name).stem.replace("_", " "))
    if kind == "md":
        if front := _FRONT.match(text.replace("\r\n", "\n")):
            for line in front[1].split("\n"):
                key, _, value = line.partition(":")
                value = value.strip().strip("\"'")
                if key.strip().lower() == "title" and value:
                    about.title = value
                elif key.strip().lower() == "author" and value:
                    about.authors = [value]
            text = text.replace("\r\n", "\n")[front.end() :]
        blocks = MarkdownReader(lambda address: address[:2000] if address.lower().startswith(("http://", "https://", "mailto:")) else "").read(text)  # fmt: skip
        first = next((block for block in blocks if block["t"] == "h"), None)
        if first is not None and first["n"] == 1 and not front:
            about.title = own_text(first) or about.title
    else:
        blocks = read_plain(text)
    if not blocks:
        raise Refused("empty")
    # A chapter begins with a large heading, and each is a part of its own.
    parts: list[Section] = []
    top = min((block["n"] for block in blocks if block["t"] == "h"), default=0)
    for block in blocks:
        if not parts or (block["t"] == "h" and block["n"] == top):
            parts.append(Section([], f"t{len(parts)}"))
        parts[-1].blocks.append(block)
    return Book(about, parts)
