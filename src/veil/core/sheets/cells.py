# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What a cell may contain, and tables as comma separated values.

Programs for tables run a text that looks like a formula, also one that a stranger wrote into a name or a note. So such a
text never leaves Veil as it is: in .csv it gets an apostrophe in front, and in .xlsx it is marked as a text. Numbers and days
that Veil itself writes are values and not texts, so a negative amount stays a number.
"""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Iterable, Sequence
from datetime import date
from decimal import Decimal
from typing import TextIO

from veil.core.media.picture_worker import Refused

Cell = str | int | Decimal | date | None

MAX_BYTES = 16 * 1024**2  # Of a file that somebody opens.
MAX_ROWS = 50_000
MAX_COLUMNS = 100
MAX_CELL = 2000
# The wide signs count as well: programs in Japanese and Chinese read them like the narrow ones.
_RUNS = re.compile("[\\s\\x00-\\x1f\\xa0\\ufeff]*[=+\\-@\\uff1d\\uff0b\\uff0d\\uff20]|[\\t\\r\\n]")
_CONTROL = re.compile("[\\x00-\\x08\\x0b\\x0c\\x0e-\\x1f\\ud800-\\udfff\\ufffe\\uffff]")
_SEPARATORS = ",;\t|"


def looks_like_formula(text: str) -> bool:
    return _RUNS.match(text) is not None


def plain(text: str) -> str:
    """Only what a cell can hold."""
    return _CONTROL.sub("", text)


def safe_text(text: str) -> str:
    text = plain(text)
    return f"'{text}" if looks_like_formula(text) else text


def own_text(text: str) -> str:
    """Take the apostrophe away again that ``safe_text`` has put there."""
    return text[1:] if text[:1] == "'" and looks_like_formula(text[1:]) else text


def value_text(cell: Cell) -> str:
    if cell is None:
        return ""
    if isinstance(cell, str):
        return safe_text(cell)
    return cell.isoformat() if isinstance(cell, date) else f"{cell:f}" if isinstance(cell, Decimal) else str(int(cell))  # fmt: skip


def write_csv(target: TextIO, rows: Iterable[Sequence[Cell]]) -> None:
    """Row after row, so that a long table needs no memory. The mark in front tells programs for tables that this is Unicode."""
    target.write("\ufeff")
    writer = csv.writer(target, lineterminator="\r\n")
    writer.writerows([value_text(cell) for cell in row] for row in rows)


def as_csv(rows: Iterable[Sequence[Cell]]) -> str:
    file = io.StringIO()
    write_csv(file, rows)
    return file.getvalue()


def _decoded(data: bytes) -> str:
    if data[:2] in {b"\xff\xfe", b"\xfe\xff"}:
        return data.decode("utf-16", "replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", "replace")


def _separator(text: str) -> str:
    """The sign that splits the most lines into the same number of parts."""
    lines = [line for line in text[:200_000].splitlines()[:60] if line.strip()]

    def score(sign: str) -> tuple[int, int]:
        counts = [len(row) for row in csv.reader(lines, delimiter=sign)]
        usual = max(set(counts), key=counts.count, default=1)
        return (counts.count(usual) if usual > 1 else 0, usual)

    return max(_SEPARATORS, key=score)


def from_csv(data: bytes) -> list[list[str]]:
    """The rows of a table, without empty ones."""
    text = _decoded(data).replace("\0", "")
    if not text.strip():
        raise Refused("empty")
    rows: list[list[str]] = []
    try:
        for row in csv.reader(io.StringIO(text, newline=""), delimiter=_separator(text)):
            if not any(cell.strip() for cell in row):
                continue
            if len(rows) >= MAX_ROWS or len(row) > MAX_COLUMNS:
                raise Refused("long")
            rows.append([own_text(plain(cell).strip()).strip()[:MAX_CELL] for cell in row])
    except csv.Error as exc:
        raise Refused("broken") from exc
    if not rows:
        raise Refused("empty")
    return rows
