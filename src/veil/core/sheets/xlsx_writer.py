# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Writes Excel files (.xlsx) with nothing but values: no formulas, no macros, no links and no hidden details."""

from __future__ import annotations

import re
import zipfile
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import BinaryIO
from xml.sax.saxutils import escape, quoteattr

from veil.core.sheets.cells import Cell, looks_like_formula, plain

_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_LINKS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_KIND = "application/vnd.openxmlformats-officedocument.spreadsheetml"
_START = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
_USUAL, _HEAD, _DAY, _MONEY, _TEXT = range(5)
# The last format says that the cell is a text, whatever it looks like, also after somebody changed it.
_STYLES = (
    f'{_START}<styleSheet xmlns="{_MAIN}"><fonts count="2"><font><sz val="11"/><name val="Calibri"/></font>'
    '<font><b/><sz val="11"/><name val="Calibri"/></font></fonts><fills count="2"><fill><patternFill patternType="none"/></fill>'
    '<fill><patternFill patternType="gray125"/></fill></fills><borders count="1"><border/></borders>'
    '<cellStyleXfs count="1"><xf/></cellStyleXfs><cellXfs count="5"><xf/><xf fontId="1" applyFont="1"/>'
    '<xf numFmtId="14" applyNumberFormat="1"/><xf numFmtId="4" applyNumberFormat="1"/>'
    '<xf numFmtId="49" applyNumberFormat="1" quotePrefix="1"/></cellXfs></styleSheet>'
)


@dataclass(frozen=True)
class Sheet:
    """One table. The first row has the names of the columns."""

    name: str
    rows: Iterable[Sequence[Cell]]
    widths: Sequence[int] = ()


def _letters(column: int) -> str:
    name = ""
    column += 1
    while column:
        column, rest = divmod(column - 1, 26)
        name = chr(65 + rest) + name
    return name


def _cell(cell: Cell, place: str, head: bool) -> str:
    if cell is None or cell == "":
        return ""
    if isinstance(cell, str):
        text = plain(cell)[:32_000]
        style = _TEXT if looks_like_formula(text) else _HEAD if head else _USUAL
        return f'<c r="{place}" s="{style}" t="inlineStr"><is><t xml:space="preserve">{escape(text)}</t></is></c>'
    if isinstance(cell, date):
        return f'<c r="{place}" s="{_DAY}"><v>{(cell - date(1899, 12, 30)).days}</v></c>'
    if isinstance(cell, Decimal):
        return f'<c r="{place}" s="{_MONEY}"><v>{cell:f}</v></c>'
    return f'<c r="{place}"><v>{int(cell)}</v></c>'


def _names(sheets: Sequence[Sheet]) -> list[str]:
    """Excel wants short names without certain signs, and each only once."""
    found: list[str] = []
    for number, sheet in enumerate(sheets, 1):
        name = re.sub(r"[\[\]:*?/\\]", " ", plain(sheet.name)).strip(" '")[:31] or str(number)
        found.append(name if name.lower() not in map(str.lower, found) else f"{name[:26]} {number}")
    return found


def write_xlsx(target: BinaryIO, sheets: Sequence[Sheet]) -> None:
    """Row after row, so that a long table needs no memory."""
    numbers = range(1, len(sheets) + 1)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as box:

        def entry(name: str) -> zipfile.ZipInfo:
            made = zipfile.ZipInfo(name)  # Without a time.
            made.compress_type = zipfile.ZIP_DEFLATED
            return made

        parts = "".join(
            f'<Override PartName="/xl/worksheets/sheet{at}.xml" ContentType="{_KIND}.worksheet+xml"/>'
            for at in numbers
        )
        box.writestr(entry("[Content_Types].xml"),
            f'{_START}<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
            f'<Override PartName="/xl/workbook.xml" ContentType="{_KIND}.sheet.main+xml"/><Override PartName="/xl/styles.xml" ContentType="{_KIND}.styles+xml"/>{parts}</Types>')  # fmt: skip
        package = "http://schemas.openxmlformats.org/package/2006/relationships"
        box.writestr(entry("_rels/.rels"), f'{_START}<Relationships xmlns="{package}"><Relationship Id="rId1" Type="{_LINKS}/officeDocument" Target="xl/workbook.xml"/></Relationships>')  # fmt: skip
        links = "".join(
            f'<Relationship Id="rId{at}" Type="{_LINKS}/worksheet" Target="worksheets/sheet{at}.xml"/>'
            for at in numbers
        )
        box.writestr(entry("xl/_rels/workbook.xml.rels"), f'{_START}<Relationships xmlns="{package}">{links}<Relationship Id="rId{len(sheets) + 1}" Type="{_LINKS}/styles" Target="styles.xml"/></Relationships>')  # fmt: skip
        listed = "".join(
            f'<sheet name={quoteattr(name)} sheetId="{at}" r:id="rId{at}"/>'
            for at, name in enumerate(_names(sheets), 1)
        )
        box.writestr(
            entry("xl/workbook.xml"),
            f'{_START}<workbook xmlns="{_MAIN}" xmlns:r="{_LINKS}"><sheets>{listed}</sheets></workbook>',
        )
        box.writestr(entry("xl/styles.xml"), _STYLES)
        for at, sheet in enumerate(sheets, 1):
            with box.open(entry(f"xl/worksheets/sheet{at}.xml"), "w") as part:
                widths = "".join(
                    f'<col min="{n}" max="{n}" width="{width}" customWidth="1"/>'
                    for n, width in enumerate(sheet.widths, 1)
                )
                part.write(
                    f'{_START}<worksheet xmlns="{_MAIN}"><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>'
                    f"{f'<cols>{widths}</cols>' if widths else ''}<sheetData>".encode())  # fmt: skip
                for number, row in enumerate(sheet.rows, 1):
                    cells = "".join(
                        _cell(cell, f"{_letters(column)}{number}", number == 1)
                        for column, cell in enumerate(row)
                    )
                    part.write(f'<row r="{number}">{cells}</row>'.encode())
                part.write(b"</sheetData></worksheet>")
