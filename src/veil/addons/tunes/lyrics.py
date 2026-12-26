# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Reads lyrics whose lines know their time, as in files with the ending .lrc."""

from __future__ import annotations

import re

MAX_LRC = 512 * 1024
MAX_LINES = 5000
MAX_LINE = 300
_TIME = re.compile(r"\[(\d{1,3}):(\d{1,2})(?:[.:](\d{1,3}))?\]")
_WORD_TIME = re.compile(r"<\d{1,3}:\d{1,2}(?:[.:]\d{1,3})?>")
_ABOUT = re.compile(r"\[(ar|ti|al|au|by|re|ve|length|offset|#)\s*:\s*([^\]]*)\]", re.IGNORECASE)

Line = tuple[float, str]


def decode(data: bytes) -> str:
    """Read a text of unknown origin. Old files are often not written in UTF-8."""
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", "replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", "replace")


def read_lrc(text: str) -> tuple[list[Line], str]:
    """Return the lines with their time in seconds, and the plain text. Without any time, there are no lines."""
    lines: list[Line] = []
    plain: list[str] = []
    offset = 0.0
    for raw in text.splitlines()[:MAX_LINES]:
        about = _ABOUT.match(raw.strip())
        if about:
            if about[1].lower() == "offset" and re.fullmatch(r"[+-]?\d{1,7}", about[2].strip()):
                offset = int(about[2]) / 1000
            continue
        times, rest = [], raw.strip()
        while found := _TIME.match(rest):
            minutes, seconds, part = int(found[1]), int(found[2]), found[3] or "0"
            times.append(minutes * 60 + seconds + int(part) / 10 ** len(part))
            rest = rest[found.end() :].lstrip()
        words = " ".join(_WORD_TIME.sub("", rest).split())[:MAX_LINE]
        plain.append(words)
        lines += [(at, words) for at in times]
    # A positive offset means that the words come earlier.
    moved = sorted((max(0.0, round(at - offset, 3)), words) for at, words in lines)[:MAX_LINES]
    return moved, "\n".join(plain).strip()
