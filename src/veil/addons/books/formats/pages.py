# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The words and the contents of a PDF, so that they can be marked, found and read aloud on top of its pages."""

from __future__ import annotations

from typing import Any

MAX_LETTERS = 50_000  # Of one page.
MAX_CONTENTS = 5000
Line = list[Any]  # Where it is, how large, and its text. Points, from the top left.


def read_lines(document: Any, at: int) -> list[Line]:
    """Return the lines of a page. Each ends with a space, unless a word goes on in the next line."""
    import ctypes

    import pypdfium2.raw as raw

    page = document[at]
    height = page.get_height()
    texts = page.get_textpage()
    left, right, bottom, top = (ctypes.c_double() for _ in range(4))
    lines: list[Line] = []
    letters: list[str] = []
    box: list[float] = []

    def end() -> None:
        text = "".join(letters).strip()
        if text and box and box[2] > box[0] and box[3] > box[1]:
            text = text[:-1] if text[-1] in "\u00ad\ufffe\x02" else f"{text} "
            lines.append([round(box[0], 1), round(height - box[3], 1), round(box[2] - box[0], 1), round(box[3] - box[1], 1), text])  # fmt: skip
        letters.clear()
        box.clear()

    for place in range(min(texts.count_chars(), MAX_LETTERS)):
        code = raw.FPDFText_GetUnicode(texts, place)
        char = chr(code) if 0 < code < 0x110000 and not 0xD800 <= code < 0xE000 else ""
        if char in "\r\n":
            end()
            continue
        if not raw.FPDFText_GetCharBox(texts, place, left, right, bottom, top) or right.value <= left.value:
            letters.append(char if char.isprintable() or char in "\u00ad\ufffe\x02" else " ")
            continue
        # Another column, or a line below without a sign for it.
        if box and (bottom.value > box[3] or top.value < box[1] or left.value < box[0] - (box[3] - box[1])):
            end()
        letters.append(char)
        found = left.value, bottom.value, right.value, top.value
        box[:] = [min(box[0], found[0]), min(box[1], found[1]), max(box[2], found[2]), max(box[3], found[3])] if box else found  # fmt: skip
    end()
    texts.close()
    page.close()
    return lines


def read_outline(document: Any) -> list[list[Any]]:
    """The contents of a PDF: depth, title, page and nothing."""
    found = []
    try:
        for entry in document.get_toc(max_depth=6):
            target = entry.get_dest()
            page = target.get_index() if target is not None else None
            title = " ".join(entry.get_title().replace("\0", "").split())[:300]
            if title and page is not None and 0 <= page < len(document):
                found.append([min(entry.level, 5), title, page, ""])
            if len(found) >= MAX_CONTENTS:
                break
    except Exception:
        return found  # Damaged contents are no reason to refuse the book.
    return found
