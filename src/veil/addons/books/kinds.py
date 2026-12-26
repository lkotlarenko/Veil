# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Which files are books, and how each kind is read."""

from __future__ import annotations

from pathlib import PurePath

ENDINGS = {
    ".epub": "epub", ".fb2": "fb2", ".mobi": "mobi", ".azw": "mobi", ".azw3": "mobi", ".prc": "mobi", ".txt": "txt", ".md": "md",
    ".pdf": "pdf", ".cbz": "cbz",
}  # fmt: skip
TEXT_KINDS = frozenset(
    {"epub", "fb2", "mobi", "txt", "md"}
)  # The others are pages, which are shown as pictures.


def book_kind(name: str) -> str:
    """Return the kind of a book, or nothing if it is none."""
    if name.lower().endswith(".fb2.zip"):
        return "fb2"
    return ENDINGS.get(PurePath(name).suffix.lower(), "")


def shown_kind(name: str) -> str:
    """What people call this kind of file."""
    return "FB2" if name.lower().endswith(".fb2.zip") else PurePath(name).suffix.removeprefix(".").upper()
