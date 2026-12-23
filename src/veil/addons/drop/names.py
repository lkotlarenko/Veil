# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Names that other devices give to their files. They are only shown, never used as a path."""

from __future__ import annotations

import re
import unicodedata

from veil.core.zipping import safe_name

FALLBACK = "File"
MAX_BYTES = 200  # File systems allow 255, and a number may be added.
# Signs that change the direction of a text can hide the real ending of a file. Half signs are no text, and arrive as U+FFFD.
_MISLEADING = re.compile("[\u061c\u200e\u200f\u2028-\u202e\u2066-\u2069\ufeff\ufffd\ud800-\udfff]")


def clean_name(name: str) -> str:
    """Return a harmless name that works on every system. Only the last part of a path counts."""
    name = re.split(r"[/\\]", name.rstrip("/\\"))[-1]
    name = _MISLEADING.sub("", unicodedata.normalize("NFC", name))
    # Hidden files start with a dot. A hyphen at the start could become an option of a program.
    name = safe_name(name.lstrip(".- "), FALLBACK)
    while len(name.encode()) > MAX_BYTES:
        stem, dot, ending = name.rpartition(".")
        name = f"{stem[:-1]}{dot}{ending}" if len(stem) > 1 else name[:-1]
    return name
