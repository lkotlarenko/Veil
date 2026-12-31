# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Every kind of book, and books that are broken or made to do harm. Runs the same code as the separate process does."""

from __future__ import annotations

import contextlib
import io
import json
import struct
import tracemalloc
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pypdfium2
import pytest

from tests.books import CHAPTERS, epub, fb2, huffman, mobi, zipped
from tests.files import picture
from veil.addons.books import book_worker
from veil.core.media.picture_worker import Refused
from veil.core.text.blocks import find, plain_text, walk

Opened = Callable[..., "Prepared"]


class Prepared:
    def __init__(self, data: bytes) -> None:
        self._data = data
        (size,) = struct.unpack(">Q", data[-8:])
        self.listing: dict[str, Any] = json.loads(data[-8 - size : -8])

    def section(self, at: int) -> list[Any]:
        begin, size, _ = self.listing["sections"][at]
        return list(json.loads(self._data[begin : begin + size]))

    @property
    def sections(self) -> list[list[Any]]:
        return [self.section(at) for at in range(len(self.listing["sections"]))]

    @property
    def text(self) -> str:
        return "\n".join(plain_text(section) for section in self.sections)

    @property
    def contents(self) -> list[tuple[int, str, int]]:
        return [(depth, title, at) for depth, title, at, _ in self.listing["contents"]]


@pytest.fixture
def prepare(tmp_path: Path) -> Opened:
    def run(kind: str, data: bytes, name: str = "book") -> Prepared:
        path, into = tmp_path / name, tmp_path / "ready"
        path.write_bytes(data)
        into.unlink(missing_ok=True)
        assert book_worker.do({"do": "prepare", "kind": kind, "path": str(path), "name": name, "into": str(into)}) == b"ok"  # fmt: skip
        return Prepared(into.read_bytes())

    return run


@pytest.fixture
def about(tmp_path: Path) -> Callable[..., dict[str, Any]]:
    def run(kind: str, data: bytes, name: str = "book") -> dict[str, Any]:
        path = tmp_path / name
        path.write_bytes(data)
        return dict(json.loads(book_worker.do({"do": "about", "kind": kind, "path": str(path), "name": name})))  # fmt: skip

    return run


# --- EPUB ---


@pytest.mark.parametrize("new", [True, False], ids=["nav", "ncx"])
def test_an_epub_becomes_plain_building_blocks(prepare: Opened, new: bool) -> None:
    book = prepare("epub", epub(new=new))
    assert book.contents == [(0, "The harbour", 0), (0, "The storm", 1)]
    first, second = book.sections
    assert first[1] == {"t": "p", "r": ["Once there was a ", {"x": "small", "i": 1}, " harbour."]}
    assert first[2]["ids"] == ["boat"]
    assert first[3] == {"t": "img", "src": "1", "alt": "A map", "w": 80, "h": 40}
    assert second[1]["al"] == "center"  # From the style sheet of the book.
    assert {"x": "the boat", "to": [0, "boat"]} in second[2]["r"]
    assert {"x": "out", "href": "https://example.org/"} in second[2]["r"]


def test_an_epub_tells_about_itself(about: Callable[..., dict[str, Any]]) -> None:
    meta = '<meta name="calibre:series" content="Coast"/><meta name="calibre:series_index" content="2.5"/>'
    told = about("epub", epub(meta=meta))
    assert told["cover"] is True and told["letters"] > 50
    assert told["about"] == {
        "title": "The Harbour", "author": "Ada Example", "series": "Coast", "place": 2.5, "language": "en", "publisher": "", "year": 1912, "about": "About a harbour.",
    }  # fmt: skip


def test_scripts_and_everything_that_loads_something_have_no_way_into_a_book(prepare: Opened) -> None:
    body = """
      <script>alert(1)</script><p onclick="alert(2)" style="background:url(https://evil.example/a)">Good text</p>
      <iframe src="https://evil.example/"></iframe><object data="x"></object><style>p{}</style>
      <img src="https://evil.example/pixel.png"/><img src="data:image/svg+xml,&lt;svg onload=alert(3)&gt;"/><img src="bad.svg" alt="drawing"/>
      <a href="javascript:alert(4)">one</a> <a href="JaVaScRiPt&#58;alert(5)">two</a> <a href="data:text/html,x">three</a> <a href="file:///etc/passwd">four</a>
      <form action="https://evil.example/"><button>Go</button><input value="x"/></form><svg><script>alert(6)</script></svg><math><mtext>7</mtext></math>
      <p>&lt;script&gt;alert(8)&lt;/script&gt;</p>"""
    svg = '<svg xmlns="http://www.w3.org/2000/svg" onload="alert(9)"/>'
    book = prepare("epub", epub(chapters=[("one.xhtml", "One", body)], more={"OPS/text/bad.svg": svg}))
    whole = json.dumps(book.sections) + json.dumps(book.listing)
    for bad in ("evil.example", "javascript", "JaVaScRiPt", "onclick", "onload", "data:", "file:", "alert(1)", "alert(6)"):  # fmt: skip
        assert bad not in whole, bad
    assert "Good text" in whole
    # A tag that is written as text stays a text. The page never reads it as markup.
    assert "<script>alert(8)</script>" in book.text
    assert book.listing["pictures"] == {}


def test_names_in_an_epub_never_leave_it(prepare: Opened, tmp_path: Path) -> None:
    (tmp_path / "secret.png").write_bytes(picture(1, 9, 9))
    body = (
        '<p>Here</p><img src="../../../secret.png"/><img src="/secret.png"/><img src="..\\..\\secret.png"/>'
    )
    data = epub(chapters=[("one.xhtml", "One", body)], more={"../../../escaped.txt": "x", "/abs.txt": "y"})
    before = sorted(tmp_path.rglob("*"))
    book = prepare("epub", data)
    assert book.listing["pictures"] == {} and "Here" in book.text
    assert {path.name for path in tmp_path.rglob("*")} - {path.name for path in before} == {"book", "ready"}


def test_a_book_with_a_lock_stays_locked(prepare: Opened) -> None:
    listing = (
        '<encryption xmlns="urn:oasis:names:tc:opendocument:xmlns:container" xmlns:enc="http://www.w3.org/2001/04/xmlenc#"><enc:EncryptedData>'
        '<enc:EncryptionMethod Algorithm="{}"/><enc:CipherData><enc:CipherReference URI="{}"/></enc:CipherData></enc:EncryptedData></encryption>'
    )
    locked = listing.format("http://www.w3.org/2001/04/xmlenc#aes128-cbc", "OPS/text/one.xhtml")
    with pytest.raises(Refused, match="protected"):
        prepare("epub", epub(more={"META-INF/encryption.xml": locked}))
    # Mixed up fonts are no lock: the text is there.
    fonts = listing.format("http://www.idpf.org/2008/embedding", "OPS/font.otf")
    assert "harbour" in prepare("epub", epub(more={"META-INF/encryption.xml": fonts})).text


def test_entities_and_unknown_types_in_an_epub_are_refused(prepare: Opened) -> None:
    evil = '<!DOCTYPE x [<!ENTITY a "aaaaaaaaaa"><!ENTITY b SYSTEM "file:///etc/hostname">]>'
    for name in ("META-INF/container.xml", "OPS/book.opf"):
        with zipfile.ZipFile(io.BytesIO(epub())) as whole:
            parts: dict[str, bytes | str] = {entry: whole.read(entry) for entry in whole.namelist()}
        whole_part = parts[name]
        parts[name] = evil.encode() + (whole_part if isinstance(whole_part, bytes) else b"")
        if name.endswith(".opf"):
            with pytest.raises(Refused):
                prepare("epub", zipped(parts))
        else:  # This part only says where the book is, and Veil finds it without.
            assert "harbour" in prepare("epub", zipped(parts)).text


def test_a_zip_that_is_far_larger_inside_is_refused(prepare: Opened, monkeypatch: pytest.MonkeyPatch) -> None:
    from veil.addons.books.formats import epub as reader

    monkeypatch.setattr(reader, "MAX_PART", 200_000)
    monkeypatch.setattr(reader.Epub.part, "__defaults__", (200_000,))
    with pytest.raises(Refused, match="large"):
        prepare("epub", epub(chapters=[("one.xhtml", "One", "<p>" + "a" * 1_000_000 + "</p>")]))


@pytest.mark.parametrize("data", [b"", b"PK\x03\x04", b"nothing", zipped({"a.txt": "x"})])
def test_what_is_no_epub_is_called_broken(prepare: Opened, data: bytes) -> None:
    with pytest.raises((Refused, zipfile.BadZipFile)):
        prepare("epub", data)


def test_long_chapters_are_cut_between_paragraphs(prepare: Opened) -> None:
    body = "".join(f"<p id='n{at}'>{'word ' * 200}{at}</p>" for at in range(200))
    more = ("two.xhtml", "Two", "<p>Back <a href='one.xhtml#n150'>there</a></p>")
    book = prepare("epub", epub(chapters=[("one.xhtml", "One", body), more]))
    letters = [section[2] for section in book.listing["sections"]]
    assert len(letters) > 3 and max(letters) <= 60_000
    link = next(
        run for block in book.sections[-1] for run in block["r"] if isinstance(run, dict) and "to" in run
    )
    section, name = link["to"]
    assert any(block.get("ids") == [name] for block in book.section(section))


# --- FB2 ---


@pytest.mark.parametrize("packed", [False, True])
def test_an_fb2_with_notes_verses_and_pictures(prepare: Opened, about: Callable[..., dict[str, Any]], packed: bool) -> None:  # fmt: skip
    data = zipped({"lake.fb2": fb2()}) if packed else fb2()
    told = about("fb2", data)
    assert told["cover"] is True
    assert (told["about"]["title"], told["about"]["author"], told["about"]["series"], told["about"]["place"]) == ("The Lake", "Leo Sample", "Waters", 2)  # fmt: skip
    book = prepare("fb2", data)
    assert book.contents == [(0, "First day", 0), (0, "Second day", 1)]
    assert {"x": "1", "sup": 1, "to": [2, "n1"]} in book.section(0)[1]["r"]
    assert "Blue water\nand wind" in book.text and "A small one." in book.text
    assert book.listing["pictures"]["1"][2:] == ["png", 50, 70]


def test_an_fb2_that_defines_entities_is_refused(prepare: Opened) -> None:
    start = (
        '<?xml version="1.0"?><!DOCTYPE FictionBook [<!ENTITY x "xxxxxxxxxx"><!ENTITY y "&x;&x;&x;&x;&x;">]>'
    )
    with pytest.raises(Refused, match="broken"):
        prepare("fb2", fb2(start=start))
    outside = '<?xml version="1.0"?><!DOCTYPE FictionBook [<!ENTITY x SYSTEM "file:///etc/hostname">]>'
    with pytest.raises(Refused, match="broken"):
        prepare("fb2", fb2(body="<section><p>&x;</p></section>", start=outside))


# --- MOBI ---

BODY = (
    b"<html><head></head><body><h1>Up</h1><p>Hello aaaaaaaaaaaaaaa there, <a filepos=%010d>go down</a></p><mbp:pagebreak/>"
    b'<h1>Down</h1><p><img recindex="00001"/> Na\xc3\xafve words</p></body></html>'
)


def _old(**options: Any) -> bytes:
    at = (BODY % 0).index(b"<h1>Down")
    return mobi(BODY % at, pictures=[picture(3, 40, 50)], contents=[("Up", 26), ("Down", at)], **options)


@pytest.mark.parametrize("packed", [1, 2, 17480], ids=["plain", "palm", "huffman"])
def test_an_old_mobi_in_every_way_of_packing(prepare: Opened, about: Callable[..., dict[str, Any]], packed: int) -> None:  # fmt: skip
    told = about("mobi", _old(packed=packed))
    assert told["cover"] is True
    assert (told["about"]["title"], told["about"]["author"], told["about"]["year"]) == ("The Hill", "Ida Muster", 1920)  # fmt: skip
    book = prepare("mobi", _old(packed=packed))
    assert "Hello aaaaaaaaaaaaaaa there" in book.text and "Naïve words" in book.text
    assert [title for _, title, _ in book.contents] == ["Up", "Down"]
    blocks = [block for section in book.sections for block in walk(section)]
    (link,) = [run for block in blocks for run in block.get("r", ()) if isinstance(run, dict) and "to" in run]
    assert any(link["to"][1] in block.get("ids", ()) and block["r"] == ["Down"] for block in blocks)
    assert len(book.listing["pictures"]) == 1


def test_a_new_mobi_is_put_together_from_its_pieces(prepare: Opened) -> None:
    frame = b'<html><head><link href="kindle:flow:0001?mime=text/css"/></head><body></body></html>'
    at = frame.index(b"</body>")
    link = b'<p>two <a href="kindle:pos:fid:0002:off:0000000000">to B</a> <img src="kindle:embed:0001?mime=image/png"/></p>'
    first = b'<h1>A</h1><p class="c">one</p>'
    parts = [(frame, [(at, first), (at + len(first), link)]), (frame, [(at, b"<h1>B</h1><p>three</p>")])]
    data = mobi(b"", version=8, parts=parts, sheet=b".c{text-align:center}", pictures=[picture(3, 40, 50)], contents=[("A", 0), ("B", 2)])  # fmt: skip
    book = prepare("mobi", data)
    assert book.contents == [(0, "A", 0), (0, "B", 1)]
    assert [plain_text(section) for section in book.sections] == ["A\none\ntwo to B ", "B\nthree"]
    assert book.section(0)[1]["al"] == "center"
    assert next(run for run in book.section(0)[2]["r"] if isinstance(run, dict) and "to" in run)["to"][0] == 1


def test_phrases_in_phrases_are_unpacked_but_never_forever(prepare: Opened) -> None:
    good = huffman({0x01: (b"\x02\x02", False), 0x02: (b"ha", True)})
    assert "haha" in prepare("mobi", mobi(b"<p>\x01</p>", packed=17480, dictionary=good)).text
    for bad in ({0x01: (b"\x01", False)}, {0x01: (b"\x02", False), 0x02: (b"\x01", False)}):
        with pytest.raises(Refused, match="broken"):
            prepare("mobi", mobi(b"<p>\x01</p>", packed=17480, dictionary=huffman(bad)))
    chain = {at: (bytes([at + 1]), False) for at in range(1, 60)} | {60: (b"x", True)}
    with pytest.raises(Refused, match="broken"):
        prepare("mobi", mobi(b"<p>\x01</p>", packed=17480, dictionary=huffman(chain)))
    # Each one is ten times the one before. The last would have a billion letters.
    bomb = {at: (bytes([at + 1]) * 100, False) for at in range(1, 9)} | {9: (b"x" * 100, True)}
    with pytest.raises(Refused, match="large"):
        prepare("mobi", mobi(b"<p>\x01</p>", packed=17480, dictionary=huffman(bomb)))


def test_a_mobi_with_a_lock_stays_locked(prepare: Opened) -> None:
    for locked in (1, 2):
        with pytest.raises(Refused, match="protected"):
            prepare("mobi", _old(locked=locked))


def test_a_damaged_mobi_never_does_more_than_fail(prepare: Opened) -> None:
    data = _old()
    for at in range(0, len(data), 7):
        broken = bytearray(data)
        broken[at] ^= 0xFF
        try:
            prepare("mobi", bytes(broken))
        except (Refused, ValueError, IndexError, struct.error):
            pass  # The process says that the file is broken.
    for size in range(0, len(data), 97):
        try:
            prepare("mobi", data[:size])
        except (Refused, ValueError, IndexError, struct.error):
            pass


def test_a_small_book_needs_little_memory(tmp_path: Path) -> None:
    """Each look once took the memory of the largest book. Windows really sets it aside, and that takes time."""
    for kind, data in {"mobi": _old(), "txt": b"Hello", "fb2": b"<FictionBook/>"}.items():
        path = tmp_path / kind
        path.write_bytes(data)
        tracemalloc.start()
        try:
            with contextlib.suppress(Refused):
                book_worker.do({"do": "about", "kind": kind, "path": str(path), "name": "book"})
            _, most = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        assert most < 8 * 1024**2, kind


# --- Texts and pages ---


def test_a_plain_text_gets_chapters_and_whole_paragraphs(prepare: Opened) -> None:
    line = "This line was cut by a program at a certain length, as"
    text = "\r\n".join(["CHAPTER I", "", *([line] * 30), "", "* * *", "", "Chapter II", "", "The end."])
    book = prepare("txt", text.encode("cp1252"), "A_long story.txt")
    assert [title for _, title, _ in book.contents] == ["CHAPTER I", "Chapter II"]
    assert [block["t"] for block in book.section(0)] == ["h", "p", "hr"]


def test_markdown_keeps_its_looks_and_nothing_else(
    prepare: Opened, about: Callable[..., dict[str, Any]]
) -> None:
    text = "---\ntitle: My trip\nauthor: Kim\n---\n# Start\nSome **bold** <b onclick=x>text</b> and [a link](https://example.org) or [no](javascript:x)\n\n- [x] done\n\n# Then\n> quote"
    assert about("md", text.encode())["about"]["author"] == "Kim"
    book = prepare("md", text.encode())
    assert len(book.sections) == 2 and "<b onclick=x>text</b>" in book.text
    assert "javascript" not in json.dumps(book.sections)
    assert book.section(0)[2] == {"t": "list", "k": "check", "items": [{"on": 1, "b": [{"t": "p", "r": ["done"]}]}]}  # fmt: skip


def test_a_pdf_has_pages_words_and_places(prepare: Opened, about: Callable[..., dict[str, Any]], paper: bytes) -> None:  # fmt: skip
    assert about("pdf", paper)["pages"] == 2
    book = prepare("pdf", paper)
    assert not book.listing["text"] and len(book.listing["sizes"]) == 2
    lines = book.section(0)
    assert "".join(line[4] for line in lines) == "Hello harbour Second line "
    x, y, width, height, _ = lines[0]
    assert x > 50 and 0 < y < 200 and width > 50 and 5 < height < 40


def test_a_comic_only_has_pages(prepare: Opened, tmp_path: Path) -> None:
    data = zipped({"p2.png": picture(2, 30, 40), "p1.png": picture(1, 20, 40), "x.txt": "no"})
    book = prepare("cbz", data)
    assert book.listing["sizes"] == [[20, 40], [30, 40]] and book.listing["sections"] == []


@pytest.fixture
def paper() -> bytes:
    import pypdfium2.raw as raw

    document = pypdfium2.PdfDocument.new()
    for words in (("Hello harbour", "Second line"), ("Page two",)):
        page = document.new_page(400, 600)
        for number, line in enumerate(words):
            font = raw.FPDFText_LoadStandardFont(document, b"Helvetica")
            thing = raw.FPDFPageObj_CreateTextObj(document, font, 14)
            letters = (line + "\0").encode("utf-16-le")
            raw.FPDFText_SetText(thing, raw.cast(letters, raw.FPDF_WIDESTRING) if hasattr(raw, "cast") else (raw.c_ushort * (len(letters) // 2)).from_buffer_copy(letters))  # fmt: skip
            raw.FPDFPageObj_Transform(thing, 1, 0, 0, 1, 60, 520 - 40 * number)
            raw.FPDFPage_InsertObject(page, thing)
        raw.FPDFPage_GenerateContent(page)
    whole = io.BytesIO()
    document.save(whole)
    return whole.getvalue()


def test_words_are_found_where_a_browser_counts_them(prepare: Opened) -> None:
    chapters = [
        ("one.xhtml", "One 🌊", "<p>A 🌊 wave and İstanbul</p><p>the <b>wa</b>ve again</p>"),
        CHAPTERS[1],
    ]
    book = prepare("epub", epub(chapters=chapters))
    hits = find(book.section(0), "WAVE", 10)
    whole = "One 🌊A 🌊 wave and İstanbulthe wave again".encode("utf-16-le")
    assert [whole[2 * start : 2 * finish].decode("utf-16-le") for start, finish, *_ in hits] == [
        "wave",
        "wave",
    ]
    assert hits[0][2:] == ("A 🌊 ", "wave", " and İstanbul")
