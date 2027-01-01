# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Docs: documents and their versions, files of other programs, PDFs with things on them, and requests that try to do harm."""

from __future__ import annotations

import io
import re
from itertools import pairwise
from typing import Any, cast

import pypdfium2 as pdfium
import pytest
from PIL import Image

from tests.helpers import Browser, finish
from tests.household import invite
from tests.pdfs import pages as empty_pages
from tests.pdfs import pdf, secrets, talkative
from tests.test_docs_formats import BLOCKS, p, picture
from veil.addons.docs.addon import DocsAddon
from veil.addons.docs.given import as_markdown, merged
from veil.addons.docs.store import BETWEEN, MAX_OWN
from veil.app import Application
from veil.core.errors import Problem

API = "/api/addons/docs"
A4 = (595.28, 841.89)
RED = {
    "k": "shape",
    "f": "rect",
    "x": 100,
    "y": 200,
    "w": 50,
    "h": 40,
    "c": "ff0000",
    "width": 0,
    "fill": "ff0000",
}


class Desk:
    def __init__(self, veil: Application, browser: Browser) -> None:
        self.veil, self.browser = veil, browser
        addon = veil.addons.addons["docs"]
        assert isinstance(addon, DocsAddon)
        self.addon = addon

    def put(self, name: str, data: bytes) -> str:
        inputs = self.veil.addons.inputs
        upload = inputs.upload(name, len(data))
        upload.write(data)
        ref = upload.finish().ref
        inputs.arrived(upload)
        return ref

    def post(self, path: str, status: int = 200, /, **data: Any) -> Any:
        reply = self.browser.post(f"{API}/{path}", data)
        assert reply.status == status, reply.json
        return reply.json

    def get(self, path: str, status: int = 200) -> Any:
        reply = self.browser.get(f"{API}/{path}")
        assert reply.status == status, reply.json
        return reply.json

    def run(self, path: str, **data: Any) -> Any:
        job = finish(self.veil.jobs, self.post(path, **data)["job"]["id"])
        assert job.state == "succeeded", job.error
        return job

    def save(self, **data: Any) -> Any:
        return self.post("save", **data)["document"]

    def open(self, name: str, data: bytes) -> dict[str, Any]:
        return dict(self.run("open", files=[self.put(name, data)]).result)

    def paper(self, data: bytes, name: str = "Form.pdf") -> Any:
        (number,) = self.open(name, data)["papers"]
        return self.get(f"paper?id={number}")["paper"]

    def written(self, **data: Any) -> bytes:
        job = self.run("write", **data)
        return bytes((job.folder / job.file).read_bytes())


@pytest.fixture
def desk(veil: Application, browser: Browser) -> Desk:
    return Desk(veil, browser)


def drawn(data: bytes, at: int = 0) -> Image.Image:
    document = pdfium.PdfDocument(data)
    page: Image.Image = document[at].render(scale=1).to_pil().convert("RGB")
    document.close()
    return page


def words(data: bytes, at: int = 0) -> str:
    document = pdfium.PdfDocument(data)
    text = document[at].get_textpage().get_text_range()
    document.close()
    return " ".join(text.split())


# --- Documents ---


def test_a_document_is_written_found_and_deleted(desk: Desk) -> None:
    made = desk.save(title=" My  plan ", blocks=[p("Hello ", {"x": "Zürich", "b": 1})], folder="Trips", look={"paper": "a5", "size": 99})  # fmt: skip
    assert (made["title"], made["version"], made["look"]["paper"], made["look"]["size"]) == (
        "My plan",
        1,
        "a5",
        11,
    )
    (item,) = desk.get("list?search=z%C3%BCrich")["items"]
    assert (item["type"], item["excerpt"], item["folder"]) == ("document", "Hello Zürich", "Trips")
    assert desk.get("list?search=nothing")["total"] == 0
    assert desk.get("list?folder=Trips")["folders"] == [{"name": "Trips", "count": 1}]
    copy = desk.post("copy", id=made["id"])["document"]
    assert (copy["title"], copy["blocks"]) == ("Copy of My plan", made["blocks"])
    desk.post("remove", documents=[made["id"]])
    desk.get(f"document?id={made['id']}", 404)


def test_two_devices_never_overwrite_each_other(desk: Desk) -> None:
    made = desk.save(blocks=[p("one")])
    desk.save(id=made["id"], version=1, blocks=[p("two")])
    assert desk.post("save", 409, id=made["id"], version=1, blocks=[p("three")])["code"] == "changed"
    assert desk.get(f"document?id={made['id']}")["document"]["blocks"] == [p("two")]


def test_older_versions_come_back_and_nothing_is_lost(desk: Desk) -> None:
    made = desk.save(title="Text", blocks=[p("first")])
    desk.post("versions/keep", id=made["id"], name="  Before the change ")
    desk.post("versions/keep", 400, id=made["id"], name=" ")
    later = desk.save(id=made["id"], version=1, blocks=[p("second")])
    (kept,) = desk.get(f"versions?id={made['id']}")["versions"]
    assert kept["name"] == "Before the change"
    assert desk.get(f"version?id={kept['id']}")["version"]["blocks"] == [p("first")]
    desk.post("versions/take", 409, id=kept["id"], version=1)
    back = desk.post("versions/take", id=kept["id"], version=later["version"])["document"]
    assert back["blocks"] == [p("first")]
    newest = desk.get(f"versions?id={made['id']}")["versions"][0]
    assert desk.get(f"version?id={newest['id']}")["version"]["blocks"] == [p("second")]
    assert len(desk.post("versions/remove", id=newest["id"])["versions"]) == 1


def test_a_text_is_sent_only_once(desk: Desk) -> None:
    """Large texts would take twice as long otherwise."""
    document = desk.save(title="Plan", blocks=[{"t": "p", "r": ["Only once"]}])
    kept = desk.post("versions/keep", id=document["id"], name="First")["versions"][0]["id"]
    version = desk.get(f"version?id={kept}")["version"]
    paper = desk.get(f"paper?id={desk.post('paper/new')['id']}")["paper"]
    assert version["blocks"] == document["blocks"] and len(paper["pages"]) == 1
    assert "body" not in {*document, *version, *paper}


def test_veil_keeps_some_versions_by_itself(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    now = 1_800_000_000.0
    monkeypatch.setattr("veil.addons.docs.store.time.time", lambda: now)
    made = desk.save(blocks=[p("0")])
    for step in range(1, MAX_OWN + 6):
        now += BETWEEN / 2 if step % 2 else BETWEEN
        made = desk.save(id=made["id"], version=made["version"], blocks=[p(str(step))])
    versions = desk.get(f"versions?id={made['id']}")["versions"]
    assert 3 < len(versions) <= MAX_OWN
    assert all(first["created"] - second["created"] >= BETWEEN for first, second in pairwise(versions))  # fmt: skip


def test_pictures_stay_as_long_as_something_shows_them(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    raw = io.BytesIO()
    Image.new("RGB", (60, 30), (9, 99, 9)).save(raw, "JPEG", comment=b"SECRETPLACE")
    (shown, loose) = desk.post("pictures", files=[desk.put("a.jpg", raw.getvalue()), desk.put("b.png", picture())])["pictures"]  # fmt: skip
    assert (shown["w"], shown["h"]) == (60, 30)
    reply = desk.browser.get(f"{API}/picture/{shown['id']}")
    assert reply.status == 200 and b"SECRETPLACE" not in reply.body
    made = desk.save(blocks=[{"t": "img", "src": shown["id"], "p": 40}, {"t": "img", "src": "f" * 32}])
    assert [block["src"] for block in made["blocks"]] == [shown["id"]]
    assert made["pictures"] == {shown["id"]: {"w": 60, "h": 30}}
    desk.post("versions/keep", id=made["id"], name="with a picture")
    made = desk.save(id=made["id"], version=1, blocks=[])
    monkeypatch.setattr("veil.addons.docs.pictures.LOOSE", -1.0)
    desk.addon.pictures.tidy()
    assert desk.browser.get(f"{API}/picture/{shown['id']}").status == 200, "an older version shows it"
    assert desk.browser.get(f"{API}/picture/{loose['id']}").status == 404
    desk.post("remove", documents=[made["id"]])
    desk.addon.pictures.tidy()
    assert list((desk.addon.context.storage / "pictures").iterdir()) == []


@pytest.mark.parametrize("form", ["docx", "odt", "html", "md", "txt"])
def test_a_document_goes_out_and_comes_back(desk: Desk, form: str) -> None:
    (kept,) = desk.post("pictures", files=[desk.put("a.png", picture())])["pictures"]
    blocks = [{**block, "src": kept["id"]} if block["t"] == "img" else block for block in BLOCKS]
    made = desk.save(title="Plans", blocks=blocks)
    data = desk.written(id=made["id"], format=form)
    (number,) = desk.open(f"Back.{form}", data)["documents"]
    back = desk.get(f"document?id={number}")["document"]
    if form in {"docx", "odt"}:
        new = [{**block, "src": kept["id"]} if block["t"] == "img" else block for block in back["blocks"]]
        assert (back["title"], new) == ("Plans", blocks)
    if form != "txt":
        assert len(back["pictures"]) == 1
    assert "日本語 العربية 🎉" in str(back["blocks"])


def test_a_document_becomes_a_pdf(desk: Desk) -> None:
    (kept,) = desk.post("pictures", files=[desk.put("a.png", picture())])["pictures"]
    blocks = [{**block, "src": kept["id"]} if block["t"] == "img" else block for block in BLOCKS]
    made = desk.save(
        title="Plans", blocks=[*blocks, p("ab " * 3000)], look={"paper": "letter", "numbers": True}
    )
    data = desk.written(id=made["id"], format="pdf")
    document = pdfium.PdfDocument(data)
    assert len(document) >= 4 and document[0].get_size() == (612, 792)
    assert document.get_metadata_dict(skip_empty=True) == {}
    text = words(data)
    assert "Plans & <ideas>" in text and "One bold slanted line gone" in text and text.endswith("1")
    assert b"https://veil.example/?a=1&b=2" in data
    assert (200, 40, 40) in {color for _, color in drawn(data, 1).getcolors(100_000) or []}, "the picture"


def test_what_is_read_from_the_right_begins_there(desk: Desk) -> None:
    made = desk.save(blocks=[p({"x": "שלום ", "c": "red"}, {"x": "abc", "c": "blue"})])
    page = drawn(desk.written(id=made["id"], format="pdf"))
    places: dict[str, list[int]] = {"red": [], "blue": []}
    for x in range(page.width):
        for y in range(page.height // 4):
            red, _, blue = cast("tuple[int, int, int]", page.getpixel((x, y)))
            if abs(red - blue) > 80:
                places["red" if red > blue else "blue"].append(x)
    assert min(places["red"]) > max(places["blue"]) > page.width / 2


def test_a_long_table_goes_on_on_the_next_page(desk: Desk) -> None:
    rows = [[{"b": [p(f"row {row}")]}, {"b": [p("x " * 40)]}] for row in range(80)]
    rows.append([{"b": [p(f"line {at}") for at in range(150)]}, {"b": []}])
    made = desk.save(blocks=[{"t": "table", "rows": rows}])
    data = desk.written(id=made["id"], format="pdf")
    text = " ".join(words(data, at) for at in range(len(pdfium.PdfDocument(data))))
    assert [int(found) for found in re.findall(r"row (\d+)", text)] == list(range(80))
    assert [int(found) for found in re.findall(r"line (\d+)", text)] == list(range(150))


def test_pasting_takes_over_the_form_and_nothing_else(desk: Desk) -> None:
    reply = desk.post("paste", html='<h2>Head</h2><p style="color:red">red</p><img src="https://spy.example/x.png"><script>x</script>')  # fmt: skip
    assert reply["blocks"] == [{"t": "h", "n": 2, "r": ["Head"]}, p({"x": "red", "c": "red"})]
    desk.post("paste", 413, html=7)


@pytest.mark.parametrize(("name", "data", "why"), [
    ("a.docx", b"no archive", "damaged"), ("a.odt", b"PK\x05\x06" + bytes(18), "damaged"),
    ("a.docx", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + bytes(600), "password"), ("a.txt", b"\0\0\0", "damaged"),
])  # fmt: skip
def test_broken_files_say_why(desk: Desk, name: str, data: bytes, why: str) -> None:
    job = finish(desk.veil.jobs, desk.post("open", files=[desk.put(name, data)])["job"]["id"])
    assert job.state == "failed" and why in job.error, job.error
    with pytest.raises(Problem, match="does not know"):
        desk.addon.exchange.read(job, job.folder, "a.exe")


# --- Sharing ---


def test_changing_the_markdown_keeps_what_it_cannot_say() -> None:
    old = [p({"x": "red", "c": "red"}), p("middle"), p(), p("end", al="center")]
    text = as_markdown(old).replace("middle", "**new** middle")
    assert merged(old, text) == [old[0], p({"x": "new", "b": 1}, " middle"), p(), old[3]]
    assert merged(old, as_markdown(old)) == old
    assert merged(old, "![x](image:" + "a" * 32 + ")\n\n![x](https://spy.example/a.png)") == [
        p("x"),
        p("x"),
        p(),
    ]


# --- PDFs ---


def form() -> bytes:
    def field(kind: bytes, name: bytes, box: bytes, more: bytes) -> bytes:
        return b"<</Type/Annot/Subtype/Widget/FT/%s/T(%s)/F 4/Rect[%s]/P 3 0 R%s>>" % (kind, name, box, more)

    on = b"<</Length 22/Type/XObject/Subtype/Form/BBox[0 0 20 20]>>stream\n0 0 1 rg 0 0 20 20 re f\nendstream"
    off = b"<</Length 0/Type/XObject/Subtype/Form/BBox[0 0 20 20]>>stream\n\nendstream"
    return pdf([
        b"<</Type/Catalog/Pages 2 0 R/AcroForm<</Fields[4 0 R 5 0 R 6 0 R 7 0 R]/DA(/Helv 12 Tf 0 g)/DR<</Font<</Helv 8 0 R>>>>>>>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
        b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 200]/Annots[4 0 R 5 0 R 6 0 R 7 0 R]>>",
        field(b"Tx", b"name", b"10 150 150 170", b"/TU(Your name)/DA(/Helv 12 Tf 0 g)"),
        field(b"Btn", b"yes", b"10 100 30 120", b"/AS/Off/V/Off/AP<</N<</On 9 0 R/Off 10 0 R>>>>"),
        field(b"Ch", b"town", b"10 60 150 80", b"/Ff 131072/Opt[(Bern)(Oslo)]/DA(/Helv 12 Tf 0 g)"),
        field(b"Tx", b"fixed", b"10 20 150 40", b"/Ff 1/DA(/Helv 12 Tf 0 g)/V(stays)"),
        b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>", on, off,
    ])  # fmt: skip


def test_a_form_is_filled_in(desk: Desk) -> None:
    paper = desk.paper(form())
    (source,) = paper["sources"]
    assert source["form"] is True
    fields = desk.get(f"paper/fields?source={source['id']}")["fields"]
    assert [(field["name"], field["kind"], field["value"]) for field in fields] == [("name", "text", ""), ("yes", "check", False), ("town", "choice", "")]  # fmt: skip
    first = fields[0]
    assert (first["label"], first["x"], first["y"], first["w"], first["h"]) == ("Your name", 10, 30, 140, 20)
    assert fields[2]["options"] == ["Bern", "Oslo"]
    values = {
        fields[0]["id"]: "Ada Example",
        fields[1]["id"]: True,
        fields[2]["id"]: "Oslo",
        "0-3": "changed",
    }
    desk.post("paper/save", id=paper["id"], version=paper["version"], values={source["id"]: values, "x": {}})
    data = desk.written(paper=paper["id"], format="pdf")
    assert "Ada Example" in words(data) and "Oslo" in words(data) and "changed" not in words(data)
    assert drawn(data).getpixel((20, 90)) == (0, 0, 255), "the box is ticked"
    assert b"AcroForm" not in data


def test_things_lie_where_somebody_put_them(desk: Desk) -> None:
    paper = desk.paper(empty_pages((400, 300), (200, 500)))
    source = paper["sources"][0]["id"]
    text = {
        "k": "text",
        "x": 20,
        "y": 20,
        "w": 200,
        "h": 30,
        "text": "Signed <here>",
        "size": 14,
        "c": "000000",
    }
    pages = [
        {"s": source, "at": 1, "turn": 90, "items": [RED]},
        {"s": source, "at": 0, "turn": 0, "items": [text, RED]},
        {"s": "", "size": [300, 300], "turn": 0, "items": [RED]},
    ]
    saved = desk.post("paper/save", id=paper["id"], version=paper["version"], title="New", pages=pages)
    data = desk.written(paper=paper["id"], format="pdf")
    first, second, third = (drawn(data, at) for at in range(3))
    assert (first.size, second.size, third.size) == ((500, 200), (400, 300), (300, 300))
    # The red box lies at 100 to 150 and 200 to 240 of the page before it was turned to the right.
    assert first.getpixel((500 - 220, 125)) == second.getpixel((125, 220)) == third.getpixel((125, 220)) == (255, 0, 0)  # fmt: skip
    assert second.getpixel((95, 220)) == second.getpixel((125, 245)) == (0, 0, 0), "the page itself is black"
    assert words(data, 1) == "Signed <here>"
    assert desk.get("list?search=signed")["items"][0]["title"] == "New"
    desk.post("paper/save", 409, id=paper["id"], version=saved["version"] - 1, pages=[])


def test_pages_of_other_pdfs_come_along(desk: Desk) -> None:
    paper = desk.paper(empty_pages((100, 100)))
    job = desk.run(
        "paper/add", id=paper["id"], files=[desk.put("more.pdf", empty_pages((200, 200), (300, 300)))]
    )
    (source,) = job.result["sources"]
    assert (source["name"], source["sizes"]) == ("more.pdf", [[200, 200], [300, 300]])
    pages = [{"s": source["id"], "at": 1, "turn": 0, "items": []}, *paper["pages"]]
    desk.post("paper/save", id=paper["id"], version=paper["version"], pages=pages)
    data = desk.written(paper=paper["id"], format="pdf")
    assert [drawn(data, at).size for at in range(2)] == [(300, 300), (100, 100)]
    page = desk.browser.get(f"{API}/paper/page?source={source['id']}&at=1")
    assert page.status == 200 and page.body[:4] == b"RIFF"
    folder = desk.addon.context.storage / "papers"
    assert len(list(folder.iterdir())) == 2
    desk.post("remove", papers=[paper["id"]])
    assert list(folder.iterdir()) == []


def test_a_finished_pdf_tells_nothing_hidden(desk: Desk) -> None:
    before = talkative()
    assert secrets(before)
    paper = desk.paper(before)
    assert not secrets(desk.written(paper=paper["id"], format="pdf"))


def test_a_signature_is_kept_for_the_next_time(desk: Desk) -> None:
    ink = {"lines": [[[0, 0.5], [0.5, 0], [1, 1]]], "w": 120, "h": 40, "c": "1f55a5", "width": 2}
    (kept,) = desk.post("signatures/keep", **ink)["signatures"]
    assert {name: kept[name] for name in ink} == ink
    assert desk.post("signatures/remove", id=kept["id"])["signatures"] == []


@pytest.mark.parametrize("item", [
    {**RED, "k": "script"}, {**RED, "x": "1"}, {**RED, "x": float("1e9")}, {**RED, "c": "red"}, {**RED, "c": "ff0000;x"}, {**RED, "w": 0},
    {**RED, "f": "star"}, {**RED, "k": "ink", "lines": []}, {**RED, "k": "ink", "lines": [[[0, 0, 0]]], "width": 1}, {**RED, "k": "ink", "lines": [[[9, 0]]], "width": 1},
    {**RED, "k": "text", "text": "x", "size": 9999}, {**RED, "k": "text", "text": "x", "size": 12, "face": "../x"}, "x", None,
])  # fmt: skip
def test_strange_things_are_refused(desk: Desk, item: Any) -> None:
    paper = desk.paper(empty_pages((100, 100)))
    page = {**paper["pages"][0], "items": [item]}
    desk.post("paper/save", 400, id=paper["id"], version=paper["version"], pages=[page])


def test_a_pdf_has_limits(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    paper = desk.paper(empty_pages((100, 100)))
    page = {**paper["pages"][0], "items": []}

    def save(status: int, pages: list[Any]) -> Any:
        return desk.post("paper/save", status, id=paper["id"], version=paper["version"], pages=pages)

    line = {**RED, "k": "ink", "lines": [[[0, 0], [1, 1], [0, 1]]], "width": 1}
    monkeypatch.setattr("veil.addons.docs.papers.MAX_ITEMS", 2)
    save(413, [{**page, "items": [RED, RED]}, {**page, "items": [RED]}])
    monkeypatch.setattr("veil.addons.docs.papers.MAX_POINTS", 5)
    save(413, [{**page, "items": [line, line]}])
    monkeypatch.setattr("veil.addons.docs.papers.MAX_PAGES", 2)
    save(413, [page] * 3)
    lost = {"k": "image", "src": "f" * 32, "x": 0, "y": 0, "w": 9, "h": 9}
    save(200, [{**page, "items": [RED, lost]}, page])
    saved = desk.get(f"paper?id={paper['id']}")["paper"]
    assert [len(one["items"]) for one in saved["pages"]] == [1, 0], "a picture that no one has is left out"


def test_pages_and_sources_of_others_cannot_be_reached(desk: Desk) -> None:
    mine, other = desk.paper(empty_pages((100, 100))), desk.paper(empty_pages((200, 200)))
    page = {"s": other["sources"][0]["id"], "at": 0, "turn": 0, "items": []}
    for wrong in (page, {**mine["pages"][0], "at": 7}, {**mine["pages"][0], "turn": 45}, {**mine["pages"][0], "s": "../../x"}, {"s": "", "size": [1, 9e9], "turn": 0, "items": []}):  # fmt: skip
        desk.post("paper/save", 400, id=mine["id"], version=mine["version"], pages=[wrong])
    for source in ("../../../etc/passwd", "a" * 32, "", "%2e%2e"):
        assert desk.browser.get(f"{API}/paper/page?source={source}").status == 404
        assert desk.browser.get(f"{API}/picture/{source or 'x'}").status in {400, 404}
    assert desk.addon.pictures.find(["a" * 32]) is None


def test_a_shared_document_is_changed_together_or_copied(desk: Desk) -> None:
    ben = invite(desk.veil, desk.browser, "Ben")
    (mine, private) = desk.post("pictures", files=[desk.put("a.png", picture()), desk.put("b.png", picture(9, 9))])["pictures"]  # fmt: skip
    blocks = [p({"x": "Red", "c": "red"}, " words"), {"t": "img", "src": mine["id"]}, p("The end")]
    made = desk.save(title="Trip", folder="Secret folder", blocks=blocks)
    desk.post("versions/keep", id=made["id"], name="Secret version")
    desk.save(blocks=[{"t": "img", "src": private["id"]}])
    given = {"addon": "docs", "kind": "document", "item": str(made["id"]), "people": {ben.id: "change"}}
    assert desk.browser.post("/api/shares/give", given).status == 200
    (offer,) = ben.browser.get("/api/shares").json["got"]
    ben.browser.post("/api/shares/answer", {"id": offer["id"], "accept": True})
    shown = ben.browser.get(f"/api/shared/{offer['id']}")
    assert shown.json["title"] == "Trip" and b"Secret" not in shown.body
    assert [file["id"] for file in shown.json["files"]] == [mine["id"]]
    assert ben.browser.get(f"/api/shared/{offer['id']}/file?name={mine['id']}").status == 200
    assert ben.browser.get(f"/api/shared/{offer['id']}/file?name={private['id']}").status == 404
    assert ben.browser.get(f"{API}/picture/{mine['id']}").status == 404, "the Docs of Ben has nothing"

    text = shown.json["text"].replace("The end", "The beginning")
    change = {"id": offer["id"], "version": shown.json["version"], "values": {"text": text}}
    assert ben.browser.post("/api/shared/change", change).status == 200
    now = desk.get(f"document?id={made['id']}")["document"]
    assert now["blocks"] == [*blocks[:2], p("The beginning")] and now["folder"] == "Secret folder"
    assert ben.browser.post("/api/shared/change", change).status == 409, "someone was faster"

    job = finish(ben.space.jobs, ben.browser.post("/api/shared/keep", {"id": offer["id"]}).json["job"]["id"])
    assert job.state == "succeeded", job.error
    (own,) = ben.browser.get(f"{API}/list").json["items"]
    copy = ben.browser.get(f"{API}/document?id={own['id']}").json["document"]
    assert copy["blocks"][1]["src"] != mine["id"]
    assert ben.browser.get(f"{API}/picture/{copy['blocks'][1]['src']}").status == 200
    desk.browser.post("/api/shares/end", {"id": offer["id"]})


def test_docs_is_found_everywhere(desk: Desk) -> None:
    made = desk.save(title="Garden plan", blocks=[p("Tomatoes")])
    paper = desk.paper(empty_pages((100, 100)), "Garden rules.pdf")
    reply = desk.browser.get("/api/search?text=garden").json
    paths = str(reply)
    assert f"document/{made['id']}" in paths and f"paper/{paper['id']}" in paths
    glance = desk.addon.glance("last")
    assert glance is not None and glance.value == "Garden rules"


def test_other_addons_can_read_a_document(desk: Desk) -> None:
    made = desk.post("save", title='Trip: "north"/south', blocks=[p("First words"), p("Second")])["document"]
    browser, inputs = desk.browser, desk.veil.addons.inputs
    (item,) = browser.get("/api/files?source=docs&kinds=text&limit=9").json["items"]
    assert (
        item["name"].startswith("Trip")
        and item["name"].endswith(".md")
        and not set('"/:') & set(item["name"])
    )
    assert inputs.open(item["ref"]).path.read_text("utf-8") == "First words\n\nSecond\n"
    desk.post("save", id=made["id"], version=made["version"], title="Trip", blocks=[p("Changed")])
    copy = inputs.open(item["ref"]).path
    assert copy.read_text("utf-8") == "Changed\n" and len(list(copy.parent.iterdir())) == 1
    assert browser.get("/api/files?source=docs&kinds=text&search=nothing&limit=9").json["items"] == []
    for wrong in ("docs:99", "docs:../x", "docs:", f"docs:-{made['id']}"):
        with pytest.raises(Problem):
            inputs.open(wrong)
    desk.post("remove", documents=[made["id"]])
    assert not copy.exists()
