# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Turns plain text into blocks: paragraphs, and headings where a chapter seems to begin."""

from __future__ import annotations

import re
import statistics

from veil.core.text.blocks import MAX_BLOCKS, Block

_CHAPTER = re.compile(
    r"(?:chapter|part|book|cap[ií]tulo|parte|livro|libro|kapitel|teil|chapitre|partie|capitolo|глава|часть|第)\s*"
    r"(?:[\divxlcdm]+|[a-zà-ÿ]{2,14}|[一二三四五六七八九十百\d]+[章話部])\b.{0,80}"
    r"|(?:prologue|epilogue|preface|foreword|introduction|pr[oó]logo|ep[ií]logo|pref[aá]cio|introducci[oó]n|introdu[cç][aã]o|vorwort|nachwort)[.:]?",
    re.IGNORECASE,
)  # fmt: skip
WRAPPED = 45  # Lines that are cut at about the same length are longer than this.


def decode(data: bytes) -> str:
    """Read a text whose encoding nobody wrote down."""
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", "replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", "replace")


def is_wrapped(lines: list[str]) -> bool:
    """Whether somebody cut the lines at one length, so that a line is no paragraph."""
    long = [len(line) for line in lines[:4000] if len(line) > WRAPPED]
    return len(long) > 20 and max(long) <= 100 and statistics.pstdev(long) < 12


def read_plain(text: str) -> list[Block]:
    lines = [
        line.rstrip() for line in text.replace("\r\n", "\n").replace("\r", "\n").replace("\0", "").split("\n")
    ]
    filled = [line for line in lines if line]
    wrapped = is_wrapped(filled) and len(filled) < len(lines)
    blocks: list[Block] = []
    waiting: list[str] = []

    def end() -> None:
        if waiting and len(blocks) < MAX_BLOCKS:
            words = " ".join(" ".join(waiting).split())
            heading = len(waiting) <= 2 and len(words) <= 100 and _CHAPTER.fullmatch(words)
            blocks.append({"t": "h", "n": 2, "r": [words]} if heading else {"t": "p", "r": [words]})
        waiting.clear()

    for line in lines:
        if not line.strip():
            end()
        elif set(line.strip()) <= set("*-_=~ ") and len(line.strip()) >= 3:
            end()
            blocks.append({"t": "hr"})
        else:
            if not wrapped:
                end()
            waiting.append(line)
    end()
    return blocks
