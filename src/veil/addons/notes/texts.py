# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Brings texts into a form that can be stored and found."""

from __future__ import annotations

import codecs
import re
import unicodedata

EXCERPT = 200
_SPACES = re.compile(r"\s+")
_SIGNS = re.compile(
    r"^[ \t]*(?:#{1,6}[ \t]+|>[ \t]?|[-*+][ \t]+(?:\[[ xX]\][ \t]+)?|`{3,}.*$|~{3,}.*$)", re.MULTILINE
)

_FILES = re.compile(r"!\[([^\[\]\n]{0,200})\]\((?:image|sound):[0-9a-f]{32}\)")
_MARKS = re.compile(r"\*\*|~~|`|\|[|:\-\s]*")


def tidy(text: str, most: int) -> str:
    """Line breaks of one kind, no halves of characters, and nothing that ends a text for the database."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\0", "")[:most]
    try:
        text.encode()
    except UnicodeEncodeError:
        text = text.encode("utf-16", "surrogatepass").decode("utf-16", "replace")
    return text


def line(text: str, most: int) -> str:
    """A text for one line, such as a title."""
    return _SPACES.sub(" ", tidy(text, 4 * most)).strip()[:most].strip()


def searchable(*texts: str) -> str:
    """Capital letters and different forms of the same letter make no difference."""
    return unicodedata.normalize("NFKC", "\n".join(texts)).casefold()


def excerpt(body: str) -> str:
    """The beginning of a note without the signs at the start of its lines."""
    body = without_files(body[: 4 * EXCERPT])
    return _SPACES.sub(" ", _MARKS.sub(" ", _SIGNS.sub("", body))).strip()[:EXCERPT]


def without_files(body: str) -> str:
    """Only the names of the pictures and sounds. Their ids mean nothing outside of Notes, and nobody searches for them."""
    return _FILES.sub(r"\1", body)


def decode(data: bytes) -> str:
    """Read a text file of another program."""
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return data.decode("utf-16", "replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", "replace")
