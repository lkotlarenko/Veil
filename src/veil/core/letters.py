# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Text that a program read or heard. It is as little trusted as the file that it comes from."""

from __future__ import annotations

import unicodedata
from typing import Any

_JOINERS = "\u200c\u200d"  # Some scripts need them between their letters.


def visible(text: Any, longest: int) -> str:
    """Return one line without what nobody sees, such as control characters and marks that turn a text around."""
    if not isinstance(text, str):
        raise TypeError
    seen = (
        " " if sign.isspace() else sign
        for sign in text[:longest]
        if sign.isspace()
        or sign in _JOINERS
        or (sign != "\ufffd" and unicodedata.category(sign)[0] not in "CZ")
    )
    return unicodedata.normalize("NFC", " ".join("".join(seen).split()))


def is_dense(sign: str) -> bool:
    """Whether a sign belongs to a script that has no spaces between words."""
    return unicodedata.east_asian_width(sign) in "WF" and not "\uac00" <= sign <= "\ud7a3"
