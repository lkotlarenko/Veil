# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Documents of other programs: what goes out comes back, and files that are made to do harm do none."""

from __future__ import annotations

import io
import json
import zipfile
from typing import Any

import pytest
from PIL import Image

from veil.addons.docs.formats.common import Document, Look, Picture, grid
from veil.addons.docs.formats.docx_reader import DocxReader
from veil.addons.docs.formats.docx_writer import DocxWriter
from veil.addons.docs.formats.odt_reader import OdtReader
from veil.addons.docs.formats.odt_writer import OdtWriter
from veil.addons.docs.formats.texts import read_html, read_text
from veil.core.media.picture_worker import Refused
from veil.core.packed import Packed
from veil.core.text.blocks import Block, plain_text
from veil.core.text.html_writer import HtmlWriter
from veil.core.xml import read_xml

READERS: dict[str, Any] = {"docx": DocxReader, "odt": OdtReader}
WRITERS: dict[str, Any] = {"docx": DocxWriter, "odt": OdtWriter}
W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'


def picture(width: int = 40, height: int = 20) -> bytes:
    file = io.BytesIO()
    Image.new("RGB", (width, height), (200, 40, 40)).save(file, "PNG")
    return file.getvalue()


def p(*runs: Any, **more: Any) -> dict[str, Any]:
    return {"t": "p", "r": list(runs), **more}


def listed(kind: str, *items: list[dict[str, Any]], **more: Any) -> dict[str, Any]:
    return {"t": "list", "k": kind, "items": [{"b": item} for item in items], **more}


BLOCKS = [
    {"t": "h", "n": 1, "r": ["Plans & <ideas>"], "al": "center"},
    p("One ", {"x": "bold", "b": 1}, " ", {"x": "slanted", "i": 1}, " ", {"x": "line", "u": 1}, " ", {"x": "gone", "s": 1}, " H", {"x": "2", "sub": 1}, "O m", {"x": "2", "sup": 1}),
    p({"x": "red", "c": "red"}, " ", {"x": "yellow", "m": "yellow", "b": 1}, " ", {"x": "Small", "sc": 1}, " ", {"x": "code()", "code": 1}, al="justify"),
    p("See ", {"x": "the page", "href": "https://veil.example/?a=1&b=2"}, ".", {"br": 1}, "Next line", al="right"),
    listed("ul", [p("One")], [p("Two"), listed("ol", [p("a")], [p("b"), listed("ul", [p("deep")])])], [p("Three")]),
    listed("ol", [p("first")], [p("second"), p("goes on")], start=4),
    listed("ol", [p("another list")]),
    {"t": "list", "k": "check", "items": [{"b": [p("Milk")], "on": 1}, {"b": [p({"x": "Bread", "b": 1})]}]},
    {"t": "quote", "b": [p("Said"), p("twice")]},
    {"t": "pre", "x": "def a():\n    return 1\n\n# end"},
    {"t": "table", "rows": [
        [{"b": [p("Day")], "h": 1}, {"b": [p("Meals")], "h": 1, "cs": 2}],
        [{"b": [p("Monday")], "rs": 2}, {"b": [p("Soup")]}, {"b": []}],
        [{"b": [p("Bread")]}, {"b": [p("Tea"), p("Milk")]}],
    ]},
    {"t": "hr"},
    {"t": "img", "src": "1", "alt": "A \"red\" one", "p": 50, "al": "center"},
    {"t": "page"},
    p("On the next page"),
    p(),
    p("日本語 العربية 🎉"),
]  # fmt: skip


def written(
    kind: str, blocks: list[dict[str, Any]], look: Look | None = None, title: str = "My <plan>"
) -> bytes:
    file = io.BytesIO()
    WRITERS[kind](Document(blocks, title, look or Look()), {"1": Picture(picture(), "png", 30, 15)}).write(
        file
    )
    return file.getvalue()


def read(kind: str, data: bytes) -> Document:
    result: Document = READERS[kind](io.BytesIO(data)).read()
    return result


def packed(**parts: str) -> bytes:
    file = io.BytesIO()
    with zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, text in parts.items():
            archive.writestr(name, text)
    return file.getvalue()


def word(body: str, **more: str) -> bytes:
    return packed(**{"word/document.xml": f"<w:document {W}><w:body>{body}</w:body></w:document>", **more})


@pytest.mark.parametrize("kind", ["docx", "odt"])
def test_a_document_survives_other_programs(kind: str) -> None:
    look = Look("letter", "wide", "serif", 12, True)
    data = written(kind, BLOCKS, look)
    found = read(kind, data)
    assert found.title == "My <plan>"
    assert found.look == look
    assert found.pictures == {"1": picture()}
    for got, wanted in zip(found.blocks, BLOCKS, strict=False):
        assert got == wanted, json.dumps(got, ensure_ascii=False)
    assert len(found.blocks) == len(BLOCKS)
    assert written(kind, found.blocks, look) == data


@pytest.mark.parametrize("kind", ["docx", "odt"])
def test_every_part_is_clean_xml_without_a_trace(kind: str) -> None:
    with zipfile.ZipFile(io.BytesIO(written(kind, BLOCKS))) as archive:
        for entry in archive.infolist():
            assert entry.date_time == (1980, 1, 1, 0, 0, 0)
            if entry.filename.endswith((".xml", ".rels")):
                read_xml(archive.read(entry))
        if kind == "odt":
            first = archive.infolist()[0]
            assert (first.filename, first.compress_type) == ("mimetype", zipfile.ZIP_STORED)


def test_a_web_page_survives_too() -> None:
    import base64

    source = f"data:image/png;base64,{base64.b64encode(picture()).decode()}"
    text = HtmlWriter(lambda _key: source).write(BLOCKS, "My <plan>")
    found = read_html(text)
    assert found.title == "My <plan>"
    assert found.pictures == {"1": picture()}
    kept = [block for block in BLOCKS if block != p()]  # An empty line means nothing on a web page.
    for got, wanted in zip(found.blocks, kept, strict=False):
        assert got == wanted, json.dumps(got, ensure_ascii=False)


def test_a_web_page_brings_no_scripts_and_no_addresses() -> None:
    found = read_html(
        '<body onload="x()"><script>alert(1)</script><p onclick="a()">Hi <a href="javascript:x">you</a> <a href="https://a.example/">there</a></p>'
        '<img src="https://spy.example/a.png"><img src="data:image/svg+xml;base64,PHN2Zz4="><iframe src="https://x.example"></iframe><p style="background:url(https://spy.example)">End</p>'
    )
    assert found.blocks == [p("Hi you ", {"x": "there", "href": "https://a.example/"}), p("End")]
    assert found.pictures == {}
    bad = HtmlWriter(lambda _key: '"><script>').write(
        [p({"x": "</p><script>x</script>", "href": 'https://a.example/"onclick="x'}), {"t": "img", "src": "a", "alt": '"><script>'}, {"t": "pre", "x": "</pre><script>"}], "</title><script>"
    )  # fmt: skip
    assert "<script" not in bad and '"onclick' not in bad


def test_texts_keep_what_they_say() -> None:
    assert read_text(io.BytesIO(b"# Title\n\nText **bold**"), "md").title == "Title"
    assert plain_text(read_text(io.BytesIO("Café\n\nzwei".encode("cp1252")), "txt").blocks) == "Café\nzwei"
    page = '<meta charset="iso-8859-1"><p>Café</p>'.encode("latin-1")
    assert read_text(io.BytesIO(page), "html").blocks == [p("Café")]
    with pytest.raises(Refused, match="broken"):
        read_text(io.BytesIO(b"PK\x03\x04\0\0"), "txt")


def test_word_says_things_in_its_own_way() -> None:
    styles = f"""<w:styles {W}><w:style w:type="paragraph" w:styleId="Ueber1"><w:name w:val="heading 1"/><w:rPr><w:b/><w:color w:val="2E74B5"/></w:rPr></w:style>
      <w:style w:type="paragraph" w:styleId="Mine"><w:name w:val="Mine"/><w:basedOn w:val="Ueber1"/></w:style></w:styles>"""
    notes = f'<w:footnotes {W}><w:footnote w:id="2"><w:p><w:r><w:t>A note</w:t></w:r></w:p></w:footnote></w:footnotes>'
    body = """<w:p><w:pPr><w:pStyle w:val="Mine"/></w:pPr><w:r><w:t>Head</w:t></w:r></w:p>
      <w:p><w:ins><w:r><w:t>new</w:t></w:r></w:ins><w:del><w:r><w:delText>old</w:delText></w:r></w:del><w:r><w:rPr><w:vanish/></w:rPr><w:t>secret</w:t></w:r>
      <w:r><w:rPr><w:b w:val="0"/></w:rPr><w:t xml:space="preserve"> text</w:t></w:r><w:r><w:footnoteReference w:id="2"/></w:r></w:p>
      <w:sdt><w:sdtContent><w:p><w:r><w:t>boxed</w:t></w:r></w:p></w:sdtContent></w:sdt>
      <w:p><w:sdt><w:sdtPr><checkbox xmlns="x"><checked val="1"/></checkbox></w:sdtPr></w:sdt><w:r><w:t>done</w:t></w:r></w:p>"""
    found = read("docx", word(body, **{"word/styles.xml": styles, "word/footnotes.xml": notes})).blocks
    assert found == [
        {"t": "h", "n": 1, "r": [{"x": "Head", "c": "blue"}]},
        p("new text", {"x": "1", "sup": 1}),
        p("boxed"),
        {"t": "list", "k": "check", "items": [{"b": [p("done")], "on": 1}]},
        {"t": "hr"},
        p({"x": "1", "sup": 1}, " A note"),
    ]


def test_pictures_from_elsewhere_stay_there() -> None:
    relations = """<Relationships><Relationship Id="a" Type="x/image" Target="https://spy.example/a.png" TargetMode="External"/>
      <Relationship Id="b" Type="x/image" Target="../../../../etc/passwd"/><Relationship Id="c" Type="x/hyperlink" Target="file:///etc/passwd" TargetMode="External"/></Relationships>"""
    body = '<w:p><w:r><w:drawing><blip r:embed="a"/><blip r:link="a"/><blip r:embed="b"/></w:drawing></w:r><w:hyperlink r:id="c"><w:r><w:t>x</w:t></w:r></w:hyperlink></w:p>'
    found = read("docx", word(body, **{"word/_rels/document.xml.rels": relations}))
    assert (found.blocks, found.pictures) == ([p("x")], {})


@pytest.mark.parametrize("kind", ["docx", "odt"])
def test_dangerous_files_are_refused(kind: str) -> None:
    main = {"docx": "word/document.xml", "odt": "content.xml"}[kind]
    evil = '<!DOCTYPE a [<!ENTITY x SYSTEM "file:///etc/passwd">]><a>&x;</a>'
    for data, why in (
        (packed(**{main: evil}), "broken"),
        (packed(**{main: "<a>" * 500 + "</a>" * 500}), "broken"),
        (packed(**{main: "<a/>"}), "broken"),
        (packed(other="x"), "broken"),
        (b"no archive", "broken"),
        (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + bytes(600), "locked"),
        (packed(**{main: "<a>" + " " * (65 * 1024**2) + "</a>"}), "large"),
        (packed(**{f"f{at}": "" for at in range(10_001)}), "large"),
    ):
        with pytest.raises(Refused, match=why):
            read(kind, data)


def test_a_packed_file_has_an_end(monkeypatch: pytest.MonkeyPatch) -> None:
    text = "<a>" + "x" * 1000 + "</a>"
    data = packed(one=text, two=text, three=text)
    assert Packed(io.BytesIO(data)).read("one", 2000) == text.encode()
    with pytest.raises(Refused, match="large"):
        Packed(io.BytesIO(data)).read("one", 999)
    monkeypatch.setattr("veil.core.packed.MAX_TEXT", 2500)
    parts = Packed(io.BytesIO(data))
    assert parts.tree("one") is not None and parts.tree("two") is not None
    with pytest.raises(Refused, match="large"):
        parts.tree("three")
    locked = bytearray(packed(one="<a/>"))
    locked[locked.index(b"PK\x01\x02") + 8] |= 1
    with pytest.raises(Refused, match="locked"):
        Packed(io.BytesIO(bytes(locked))).tree("one")


def test_the_places_of_joined_cells_are_found() -> None:
    a: Block = {"b": [], "rs": 2, "cs": 2}
    b: Block = {"b": []}
    c: Block = {"b": [], "rs": 3}
    rows, columns = grid([[a, b], [c], [b, b]])
    assert columns == 3
    assert [[(at, cell is not None, wide) for at, cell, wide in row] for row in rows] == [
        [(0, True, 2), (2, True, 1)],
        [(0, False, 2), (2, True, 1)],
        [(0, True, 1), (1, True, 1), (2, False, 1)],
    ]
    assert grid([[{"b": [], "cs": 100}] * 3])[1] == 100
