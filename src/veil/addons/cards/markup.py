# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Splits HTML into tags and text, in one pass.

The reader of Python itself needs hours for some hostile texts in its older versions. This one never
looks at a part of the text again. Like a browser, it drops a tag that never ends.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from html import unescape

MAX_ATTRIBUTES = 50

# Browsers read no tags inside of these.
_RAW = {
    name: re.compile(rf"</{name}(?=[ \t\n\r\f/>])", re.IGNORECASE)
    for name in ("script", "style", "textarea", "title", "xmp", "iframe", "noembed", "noframes")
}
_NAME = re.compile(r"[^ \t\n\r\f/>]+")
_GAP = re.compile(r"[ \t\n\r\f/]*")
_ATTRIBUTE = re.compile(r"([^ \t\n\r\f/>][^ \t\n\r\f/>=]*)(?:[ \t\n\r\f]*(=)[ \t\n\r\f]*)?")
_VALUE = re.compile(r"[^ \t\n\r\f>]*")
_LONG_NUMBER = re.compile(r"&#(?:[0-9]{8,}|[xX][0-9a-fA-F]{8,});?")

Token = tuple[str, str, dict[str, str]]  # "start", "end" or "text", then the name or text, and attributes.


def words(text: str) -> str:
    """Replace names like &amp; by what they stand for. No character has a number this long."""
    return unescape(_LONG_NUMBER.sub("\ufffd", text)) if "&" in text else text


def tokens(html: str) -> Iterator[Token]:
    parts: list[str] = []  # Text that is not told yet.
    at = 0
    while (tag := html.find("<", at)) >= 0:
        parts.append(html[at:tag])
        following = html[tag + 1 : tag + 2]
        closing = following == "/"
        first = html[tag + 2 : tag + 3] if closing else following
        if not (first.isascii() and first.isalpha()):
            if following not in {"!", "?", "/"} or (closing and not first):
                parts.append("<")
                at = tag + 1
                continue
            # A comment, or something that browsers treat like one.
            mark = "-->" if html.startswith("<!--", tag) else ">"
            end = html.find(mark, tag + 2)
            if end < 0:
                at = len(html)
                break
            at = end + len(mark)
            continue
        begin = tag + (2 if closing else 1)
        end = _after(_NAME, html, begin)
        read = _attributes(html, end)
        if read is None:
            at = len(html)
            break
        if text := words("".join(parts)):
            yield "text", text, {}
        parts = []
        attributes, at = read
        name = html[begin:end].lower()
        yield "end" if closing else "start", name, attributes
        if not closing and name in _RAW:
            end_of_raw = _RAW[name].search(html, at)
            at = end_of_raw.start() if end_of_raw else len(html)
    parts.append(html[at:])
    if text := words("".join(parts)):
        yield "text", text, {}


def _after(pattern: re.Pattern[str], html: str, at: int) -> int:
    found = pattern.match(html, at)
    return found.end() if found else at


def _attributes(html: str, at: int) -> tuple[dict[str, str], int] | None:
    """Read up to the end of the tag. The first of two attributes with the same name counts."""
    found: dict[str, str] = {}
    while True:
        at = _after(_GAP, html, at)
        if at >= len(html):
            return None
        if html[at] == ">":
            return found, at + 1
        attribute = _ATTRIBUTE.match(html, at)
        if attribute is None:
            return None
        at = attribute.end()
        value = ""
        if attribute[2]:
            quote = html[at : at + 1]
            if quote and quote in "\"'":
                end = html.find(quote, at + 1)
                if end < 0:
                    return None
                value, at = html[at + 1 : end], end + 1
            else:
                end = _after(_VALUE, html, at)
                value, at = html[at:end], end
        if len(found) < MAX_ATTRIBUTES:
            found.setdefault(attribute[1].lower(), words(value))
