# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Reads the first tables of an Excel file (.xlsx). Formulas are never worked out: only the result that is in the file counts."""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import BinaryIO

from veil.core.media.picture_worker import Refused
from veil.core.packed import Packed
from veil.core.sheets.cells import MAX_CELL, MAX_COLUMNS, MAX_ROWS, plain
from veil.core.xml import BadXml, stream_xml

MAX_SHEETS = 20
MAX_WORDS = 500_000  # Different texts of a file.
_DAYS = {
    *range(14, 23),
    *range(27, 37),
    *range(45, 48),
    *range(50, 59),
}  # Formats of days and times that every program knows.
_PLACE = re.compile(r"([A-Z]{1,3})\d{1,7}")
_NO_DAY = re.compile(r'"[^"]*"|\\.|\[[^\]]*\]')


class XlsxReader:
    def __init__(self, file: BinaryIO) -> None:
        self._box = Packed(file)
        self._words: list[str] = []
        self._days: list[bool] = []
        self._first = datetime(1899, 12, 30)

    def read(self) -> list[tuple[str, list[list[str]]]]:
        """The name and the rows of every table that has something in it."""
        book = self._box.tree("xl/workbook.xml")
        links = self._box.tree("xl/_rels/workbook.xml.rels")
        if book is None or links is None:
            raise Refused("broken")
        places = {link.get("Id", ""): link.get("Target", "") for link in links}
        for part in book.iter():
            if part.tag.endswith("}workbookPr") and part.get("date1904") in {"1", "true"}:
                self._first = datetime(1904, 1, 1)
        self._read_words()
        self._read_styles()
        found, room = [], MAX_ROWS
        for sheet in [part for part in book.iter() if part.tag.endswith("}sheet")][:MAX_SHEETS]:
            link = next((value for key, value in sheet.attrib.items() if key.endswith("}id")), "")
            target = places.get(link, "")
            data = self._box.read(target.lstrip("/") if target.startswith("/") else f"xl/{target}")
            if data is None:
                continue
            rows = self._rows(data, room)
            room -= len(rows)
            if rows:
                found.append((plain(sheet.get("name", ""))[:60], rows))
        if not found:
            raise Refused("empty")
        return found

    def _read_words(self) -> None:
        data = self._box.read("xl/sharedStrings.xml")
        if data is None:
            return
        parts: list[str] = []
        reading = aloud = False

        def start(name: str, _attributes: Mapping[str, str]) -> None:
            nonlocal reading, aloud
            if name == "si":
                parts.clear()
            aloud = aloud or name == "rPh"  # How a Japanese word is spoken.
            reading = name == "t" and not aloud

        def end(name: str) -> None:
            nonlocal reading, aloud
            reading = False
            if name == "rPh":
                aloud = False
            elif name == "si":
                if len(self._words) >= MAX_WORDS:
                    raise Refused("long")
                self._words.append("".join(parts)[:MAX_CELL])

        _stream(
            data, start, end, lambda text: parts.append(text) if reading and len(parts) < MAX_CELL else None
        )

    def _read_styles(self) -> None:
        """Days are numbers in Excel. Only their format tells that they are days."""
        data = self._box.read("xl/styles.xml")
        if data is None:
            return
        own: dict[str, bool] = {}
        inside = False

        def start(name: str, attributes: Mapping[str, str]) -> None:
            nonlocal inside
            if name == "numFmt":
                code = _NO_DAY.sub("", attributes.get("formatCode", "")).lower()
                own[attributes.get("numFmtId", "")] = "y" in code or "d" in code
            elif name == "cellXfs":
                inside = True
            elif name == "xf" and inside:
                number = attributes.get("numFmtId", "0")
                self._days.append(own.get(number, number.isdigit() and int(number[:9]) in _DAYS))

        def end(name: str) -> None:
            nonlocal inside
            if name == "cellXfs":
                inside = False

        _stream(data, start, end, lambda _text: None)

    def _rows(self, data: bytes, room: int) -> list[list[str]]:
        rows: list[list[str]] = []
        row: list[str] = []
        parts: list[str] = []
        kind, style, column, reading = "", "", -1, False

        def start(name: str, attributes: Mapping[str, str]) -> None:
            nonlocal kind, style, column, reading
            if name == "row":
                row.clear()
                column = -1
            elif name == "c":
                place = _PLACE.fullmatch(attributes.get("r", ""))
                column = _column(place[1]) if place else column + 1
                kind, style = attributes.get("t", "n"), attributes.get("s", "")
                parts.clear()
            reading = name == "v" or (name == "t" and kind == "inlineStr")

        def end(name: str) -> None:
            nonlocal reading
            reading = False
            if name == "c" and (text := self._value("".join(parts), kind, style)):
                if column >= MAX_COLUMNS:
                    raise Refused("long")
                row.extend([""] * (column + 1 - len(row)))
                row[column] = text
            elif name == "row" and any(row):
                if len(rows) >= room:
                    raise Refused("long")
                rows.append(list(row))

        _stream(data, start, end, lambda text: parts.append(text) if reading else None)
        return rows

    def _value(self, text: str, kind: str, style: str) -> str:
        if kind == "s":
            return (
                self._words[int(text)].strip() if text.isdigit() and int(text[:9]) < len(self._words) else ""
            )
        if kind in {"str", "inlineStr"}:
            return plain(text)[:MAX_CELL].strip()
        if kind != "n" or not text:
            return text if kind == "d" else ""
        try:
            number = float(text)
        except ValueError:
            return ""
        if (
            style.isdigit()
            and int(style[:9]) < len(self._days)
            and self._days[int(style[:9])]
            and 0 < number < 2_958_466
        ):
            moment = self._first + timedelta(days=int(number))
            return moment.date().isoformat()
        shown = f"{number:.15g}"  # As many digits as Excel itself keeps.
        return shown if "e" not in shown and "n" not in shown else ""


def _column(letters: str) -> int:
    number = 0
    for letter in letters:
        number = number * 26 + ord(letter) - 64
    return number - 1


def _stream(data: bytes, *handlers: object) -> None:
    try:
        stream_xml(data, *handlers)  # type: ignore[arg-type]
    except BadXml as exc:
        raise Refused("broken") from exc
