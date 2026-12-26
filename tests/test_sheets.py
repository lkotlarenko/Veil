# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tables: what goes out can never run anything, and what comes in cannot do harm."""

from __future__ import annotations

import io
import re
import zipfile
from collections.abc import Iterator
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from veil.core.errors import Problem
from veil.core.sheets.cells import as_csv, from_csv, own_text, safe_text
from veil.core.sheets.reading import SheetReader
from veil.core.sheets.xlsx_writer import Sheet, write_xlsx

ATTACKS = [
    "=1+1", "=cmd|' /C calc'!A0", "+1+1", "-2+3", "@SUM(1,1)", "\t=1+1", "\r=1+1", "\n=1+1", " =1+1", "\xa0=1+1", "\ufeff=1", "\x00=1+1", "\x07=1",
    '=HYPERLINK("https://bad.example","x")', "\uff1d1+1", "\uff0b1", "\uff0d1", "\uff20SUM(1)", "-", "=",
]  # fmt: skip
ROWS: list[list[Any]] = [
    ["Day", "What", "Amount", "Count"],
    [date(2026, 3, 9), 'Tea, "green"\nand cake', Decimal("-12.50"), 3],
    [date(1999, 12, 31), "Größe 茶 <b>&", Decimal("1234567.89"), -4],
    [None, "", Decimal("0.00"), 0],
]


@pytest.fixture
def reader() -> Iterator[SheetReader]:
    made = SheetReader()
    yield made
    made.close()


def xlsx(*rows: list[Any], name: str = "Table") -> bytes:
    file = io.BytesIO()
    write_xlsx(file, [Sheet(name, rows)])
    return file.getvalue()


def opened(reader: SheetReader, tmp_path: Path, data: bytes) -> list[list[str]]:
    (tmp_path / "file").write_bytes(data)
    return reader.read(tmp_path / "file")[0].rows


@pytest.mark.parametrize("text", ATTACKS)
def test_no_text_becomes_a_formula(reader: SheetReader, tmp_path: Path, text: str) -> None:
    table = as_csv([["x", text]])
    cell = table.removeprefix("\ufeff").split(",", 1)[1].lstrip('"')
    assert cell[0] == "'", (
        "whatever a program for tables takes away first, a sign of a formula is never in front"
    )
    with zipfile.ZipFile(io.BytesIO(xlsx(["x", text]))) as box:
        sheet = box.read("xl/worksheets/sheet1.xml").decode()
        assert "<f" not in sheet and re.search(r'<c r="B1" s="4" t="inlineStr">', sheet)
        assert not [name for name in box.namelist() if "externalLink" in name or "vba" in name.lower()]
    for data in (table.encode(), xlsx(["x", text])):
        back = opened(reader, tmp_path, data)[0]
        assert back[1:] in (
            [re.sub("[\\x00-\\x08\\ufeff]", "", text).strip()],
            [text.strip("\x00\x07 \t\r\n\xa0")],
        ), "it comes back as it was"


@pytest.mark.parametrize("text", ["", "Tea", "3 - 2", "a=b", "'quoted'", "1.5", "https://a.example/?b=c"])
def test_usual_texts_stay_as_they_are(text: str) -> None:
    assert safe_text(text) == text == own_text(text)


def test_values_come_back_from_both_kinds_of_file(reader: SheetReader, tmp_path: Path) -> None:
    csv_rows = opened(reader, tmp_path, as_csv(ROWS).encode())
    xlsx_rows = opened(reader, tmp_path, xlsx(*ROWS))
    assert csv_rows[1] == ["2026-03-09", 'Tea, "green"\nand cake', "-12.50", "3"]
    assert xlsx_rows[1] == ["2026-03-09", 'Tea, "green"\nand cake', "-12.5", "3"]
    assert xlsx_rows[2] == ["1999-12-31", "Größe 茶 <b>&", "1234567.89", "-4"]
    assert xlsx_rows[3] == ["", "", "0", "0"]


def test_names_of_tables_fit_excel(reader: SheetReader, tmp_path: Path) -> None:
    file = io.BytesIO()
    write_xlsx(
        file,
        [
            Sheet("a/b:c[d]*?" + "x" * 40, [["1"]]),
            Sheet("Same", [["2"]]),
            Sheet("same", [["3"]]),
            Sheet('"><x', [["4"]]),
        ],
    )
    (tmp_path / "file").write_bytes(file.getvalue())
    names = [table.name for table in reader.read(tmp_path / "file")]
    assert len(set(map(str.lower, names))) == 4 and all(
        0 < len(name) <= 31 and not re.search(r"[\[\]:*?/]", name) for name in names
    )
    assert names[3] == '"><x'


@pytest.mark.parametrize(("data", "rows"), [
    (b"a;b;c\r\n1,5;2;3\r\n", [["a", "b", "c"], ["1,5", "2", "3"]]),
    (b"a\tb\n1\t2\n\n\n", [["a", "b"], ["1", "2"]]),
    ("\ufeffa,b\nã,ü".encode(), [["a", "b"], ["ã", "ü"]]),
    ("a,b\nã,ü".encode("cp1252"), [["a", "b"], ["ã", "ü"]]),
    ("a,b\nã,ü".encode("utf-16"), [["a", "b"], ["ã", "ü"]]),
    (b"only one column\n1\n", [["only one column"], ["1"]]),
])  # fmt: skip
def test_tables_of_many_programs(data: bytes, rows: list[list[str]]) -> None:
    assert from_csv(data) == rows


def packed(sheet: str, *, words: str = "", styles: str = "", book: str = "") -> bytes:
    space = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    file = io.BytesIO()
    with zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED) as box:
        box.writestr(
            "xl/workbook.xml",
            f'<workbook {space}>{book}<sheets><sheet name="A" sheetId="1" r:id="r1"/></sheets></workbook>',
        )
        box.writestr(
            "xl/_rels/workbook.xml.rels",
            '<Relationships xmlns="x"><Relationship Id="r1" Target="worksheets/sheet1.xml"/></Relationships>',
        )
        box.writestr(
            "xl/worksheets/sheet1.xml",
            sheet
            if sheet.startswith("<!")
            else f"<worksheet {space}><sheetData>{sheet}</sheetData></worksheet>",
        )
        if words:
            box.writestr("xl/sharedStrings.xml", f"<sst {space}>{words}</sst>")
        if styles:
            box.writestr("xl/styles.xml", f"<styleSheet {space}>{styles}</styleSheet>")
    return file.getvalue()


def test_excel_says_things_in_its_own_way(reader: SheetReader, tmp_path: Path) -> None:
    data = packed(
        '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="C1" s="1"><v>46090.75</v></c><c r="D1" s="2"><v>46090</v></c></row><row r="5"/>'
        '<row r="9"><c><f>1+1</f><v>2</v></c><c t="str"><f>HYPERLINK("x")</f><v>shown</v></c><c t="e"><v>#REF!</v></c><c><v>0.30000000000000004</v></c><c t="s"><v>99</v></c><c t="b"><v>1</v></c></row>',
        words="<si><r><t>To</t></r><r><t>tal</t></r><rPh><t>spoken</t></rPh></si>",
        styles='<numFmts><numFmt numFmtId="170" formatCode="[Red]dd/mm/yyyy"/></numFmts><cellStyleXfs><xf numFmtId="14"/></cellStyleXfs><cellXfs><xf numFmtId="0"/><xf numFmtId="170"/><xf numFmtId="2"/></cellXfs>',
    )  # fmt: skip
    assert opened(reader, tmp_path, data) == [["Total", "", "2026-03-09", "46090"], ["2", "shown", "", "0.3"]]
    old = packed(
        '<row><c s="0"><v>1</v></c></row>',
        styles='<cellXfs><xf numFmtId="14"/></cellXfs>',
        book='<workbookPr date1904="1"/>',
    )
    assert opened(reader, tmp_path, old) == [["1904-01-02"]]


@pytest.mark.parametrize(("data", "why"), [
    (b"", "nothing in this table"), (b"\n \n", "nothing in this table"), (b"PK\x03\x04 and nothing", "could not be read"),
    (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + bytes(600), "password"), (packed(""), "nothing in this table"),
    (packed('<!DOCTYPE a [<!ENTITY x SYSTEM "file:///etc/passwd">]><a>&x;</a>'), "could not be read"),
    (packed('<!DOCTYPE a [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;&a;">]><a>&b;</a>'), "could not be read"),
    (packed('<row><c r="ZZ1"><v>1</v></c></row>'), "too many rows or columns"),
    (packed("<row>" + "<c><v>1</v></c>" * 101 + "</row>"), "too many rows or columns"),
    (packed("<row><c><v>1</v></c></row>" * 50_001), "too many rows or columns"),
    (packed("<x>" * 200 + "</x>" * 200), "could not be read"),
    (packed("<row><c><v>" + " " * (65 * 1024**2) + "</v></c></row>"), "too large"),
    (b"a,b\n" * 50_001, "too many rows or columns"), (b"," * 200, "too many rows or columns|nothing"),
    (b"x" * (16 * 1024**2 + 1), "too large"), (b'"' + b"x" * 200_000, "could not be read"),
], ids=range(16))  # fmt: skip
def test_what_does_harm_is_refused(reader: SheetReader, tmp_path: Path, data: bytes, why: str) -> None:
    with pytest.raises(Problem, match=why):
        opened(reader, tmp_path, data)
