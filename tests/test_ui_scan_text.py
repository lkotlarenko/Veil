# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Scan in a real browser: the text of pages, and a PDF in which it can be searched."""

from __future__ import annotations

import base64
import io
import math
import re
import zlib
from pathlib import Path
from typing import Any

import pypdfium2
import pypdfium2.raw as pdfium
import pytest
from PIL import Image, ImageDraw

from tests.browser import CHECK_DESIGN, FAKE_PAD, OpenPage, Pad, playwright  # type: ignore[attr-defined]
from tests.helpers import Browser
from tests.looks import CHECK_STRUCTURE
from tests.test_recognition import ENGLISH, PORTUGUESE, font
from tests.tools import needs_tesseract, use_tools
from veil.app import Application

expect = playwright.expect
SMALL: dict[str, Any] = {"viewport": {"width": 320, "height": 740}, "has_touch": True, "is_mobile": True}
WIDTH, HEIGHT = 1000, 1414  # Pixels of a sheet of A4.
MAKE = """async ([pages, picture]) => {
  const { jpegSheet, makePdf } = await import('/addons/scan/pdf-file.js');
  const { textLayer } = await import('/addons/scan/text-layer.js');
  const bytes = Uint8Array.from(atob(picture), sign => sign.charCodeAt(0));
  const text = await textLayer(pages.map(words => ({ paper: [595.28, 841.89], words })));
  const pdf = new Uint8Array(await makePdf('Page', pages.map(() => jpegSheet(bytes)), text).arrayBuffer());
  let binary = ''; for (const byte of pdf) binary += String.fromCharCode(byte);
  return btoa(binary);
}"""
WORDS = (
    "casa = house",
    "livro = book",
    "cadeira = chair",
    "janela = window",
    "coração = heart",
    "maçã = apple",
)
Word = tuple[int, int, int, int, str]


def line(*words: Word, start: int = 0, direction: int = 0, base: tuple[int, ...] = ()) -> list[Any]:
    low = words[0][3] - 8
    return [start, direction, list(base or (words[0][0], low, words[-1][2], low)), [[*word[:4], 90, word[4]] for word in words]]  # fmt: skip


def make(page: Any, *pages: list[Any] | None) -> bytes:
    file = io.BytesIO()
    Image.new("L", (WIDTH, HEIGHT), 255).save(file, "JPEG")
    words = [None if lines is None else {"width": WIDTH, "height": HEIGHT, "lines": lines} for lines in pages]
    return base64.b64decode(page.evaluate(MAKE, [words, base64.b64encode(file.getvalue()).decode()]))


def text_of(data: bytes, page: int = 0) -> str:
    with pypdfium2.PdfDocument(data) as pdf:
        return str(pdf[page].get_textpage().get_text_range()).replace("\r\n", "\n").strip()


def streams(data: bytes) -> list[str]:
    """What the packed parts of a PDF say, without its pictures."""
    found = []
    for head in re.finditer(rb"/FlateDecode /Length (\d+) >>\nstream\n", data):
        found.append(zlib.decompress(data[head.end() : head.end() + int(head[1])]).decode("latin-1"))
    assert found
    return found


def place_of(data: bytes, wanted: str) -> tuple[float, float, float, float]:
    """Where a word is found, in the pixels of the page: left, top, right, bottom."""
    with pypdfium2.PdfDocument(data) as pdf:
        text = pdf[0].get_textpage()
        found = text.search(wanted).get_next()
        assert found, wanted
        boxes = [text.get_charbox(at, loose=True) for at in range(found[0], found[0] + found[1])]
    left, low = min(box[0] for box in boxes), min(box[1] for box in boxes)
    right, high = max(box[2] for box in boxes), max(box[3] for box in boxes)
    across = WIDTH / 595.28
    return left * across, HEIGHT - high * across, right * across, HEIGHT - low * across


PRINTED = line(
    (100, 200, 260, 240, "Atenção:"), (275, 210, 290, 240, "à"), (310, 200, 520, 240, "disposição")
)
JAPANESE = line((100, 300, 180, 340, "日本"), (190, 300, 230, 340, "語"), (235, 300, 400, 340, "の文章"))


def test_the_words_are_found_where_they_stand(open_page: OpenPage) -> None:
    data = make(open_page("#/scan"), [PRINTED, JAPANESE, line((100, 400, 200, 440, "End"))], None)
    assert text_of(data) == "Atenção: à disposição\n日本語の文章\nEnd"
    assert text_of(data, 1) == ""
    for word, box in (("Atenção:", (100, 200, 260, 240)), ("disposição", (310, 200, 520, 240)), ("の文章", (235, 300, 400, 340))):  # fmt: skip
        assert place_of(data, word) == pytest.approx(box, abs=9), word
    with pypdfium2.PdfDocument(data) as pdf:  # Nobody sees it.
        assert pdf[0].render(scale=1).to_pil().convert("L").getextrema()[0] > 250
        text = pdf[0].get_textpage()
        assert {pdfium.FPDFText_GetFontWeight(text, at) for at in range(3)} and len(data) < 60_000
        kinds = {pdfium.FPDFTextObj_GetTextRenderMode(item.raw) for item in pdf[0].get_objects([pdfium.FPDF_PAGEOBJ_TEXT])}  # fmt: skip
        assert kinds == {pdfium.FPDF_TEXTRENDERMODE_INVISIBLE}


def test_text_from_top_to_bottom_from_right_to_left_and_askew(open_page: OpenPage) -> None:
    page = open_page("#/scan")
    vertical = [line((800, 100, 840, 300, "日本語の"), (800, 300, 840, 400, "文章"), direction=2),
                line((740, 100, 780, 300, "東京の空"), direction=2)]  # fmt: skip
    data = make(page, vertical)
    assert re.sub(r"\s", "", text_of(data)) == "日本語の文章東京の空"
    assert place_of(data, "文章") == pytest.approx((800, 300, 840, 400), abs=12)
    arabic = line(
        (600, 100, 700, 140, "مرحبا"), (450, 100, 580, 140, "بالعالم"), direction=1, base=(450, 130, 700, 130)
    )
    data = make(page, [arabic])
    assert sorted(text_of(data).split()) == sorted(["مرحبا", "بالعالم"]), text_of(data)
    assert place_of(data, "مرحبا") == pytest.approx((600, 100, 700, 140), abs=12)
    slope = math.tan(math.radians(5))
    words = [(100 + n * 200, round(500 + n * 200 * slope), 250 + n * 200, round(540 + n * 200 * slope + 13), f"Word{n}") for n in range(4)]  # fmt: skip
    askew = [*line(*words, base=(100, 532, 850, round(532 + 750 * slope)))]
    data = make(page, [askew])
    assert text_of(data) == "Word0 Word1 Word2 Word3"
    assert place_of(data, "Word3")[1] - place_of(data, "Word0")[1] == pytest.approx(600 * slope, abs=8)


@pytest.mark.parametrize("text", [") Tj ET Q (evil", "\\) endstream endobj", "\x00\x07\x1b", "\ud800", "x" * 5000, "<FFFF>", "\U0001f600\u202e"])  # fmt: skip
def test_no_text_can_become_a_command(open_page: OpenPage, text: str) -> None:
    script = MAKE.replace("async ([pages, picture]) => {", "async ([pages, picture]) => {\n  const code = pages.pop(); pages[0].lines[0][3][0][5] = String.fromCharCode(...code);")  # fmt: skip
    page = open_page("#/scan")
    file = io.BytesIO()
    Image.new("L", (WIDTH, HEIGHT), 255).save(file, "JPEG")
    units = [int.from_bytes(text.encode("utf-16-be", "surrogatepass")[at : at + 2], "big") for at in range(0, len(text.encode("utf-16-be", "surrogatepass")), 2)]  # fmt: skip
    lines = [line((100, 200, 300, 240, "x")), line((100, 300, 300, 340, "after"))]
    data = base64.b64decode(page.evaluate(script, [[{"width": WIDTH, "height": HEIGHT, "lines": lines}, units], base64.b64encode(file.getvalue()).decode()]))  # fmt: skip
    found = text_of(data)
    assert found.endswith("after") and len(data) < 60_000
    assert place_of(data, "after") == pytest.approx((100, 300, 300, 340), abs=9)
    (table,) = [item for item in streams(data) if "begincmap" in item]
    meanings = re.findall(r"^<[0-9A-F]{4}> <([0-9A-F]+)>$", table, re.M)
    assert meanings
    for meaning in meanings:  # Neither a control sign nor half a sign.
        assert bytes.fromhex(meaning).decode("utf-16-be") >= " "
    for start in re.finditer(rb"stream\n", data):
        assert data[: start.start()].endswith((b">>\n", b"end"))
    if text.isascii() and text.isprintable():
        assert found.splitlines()[0] == text


def test_broken_places_do_not_break_the_file(open_page: OpenPage) -> None:
    page = open_page("#/scan")
    lines = [[0, 0, [5, 5, 5, 5], [[0, 0, 0, 0, 0, "a"], [900, 900, 1, 1, 0, "b"]]],
             [0, 2, [0, 0, 0, 0], [[0, 0, 0, 0, 0, "日"], [0, 0, 0, 0, 0, "本"]]],
             [0, 0, [math.nan, 5, math.inf, 5], [[math.nan, 10, 50, 20, 0, "c"], [60, -math.inf, math.inf, 20, 0, "d"]]]]  # fmt: skip
    data = make(page, lines)
    content = next(item for item in streams(data) if item.startswith("BT"))
    allowed = r"BT|ET|3 Tr|/F1 [\d.]+ Tf|(-?\d+\.\d+ ){6}Tm \d+\.\d+ Tz <([0-9A-F]{4})+> Tj"
    assert all(re.fullmatch(allowed, row) for row in content.splitlines()), content
    with pypdfium2.PdfDocument(data) as pdf:
        assert pdf[0].render(scale=0.2).to_pil().size


# --- The page ---


def document(browser: Browser, *pages: tuple[str, ...]) -> int:
    """A document whose pages are finished already."""
    made = int(browser.post("/api/addons/scan/create", {"name": "Carta: 1"}).json["document"]["id"])
    for lines in pages:
        paper = Image.new("RGB", (WIDTH, HEIGHT), "white")
        for at, words in enumerate(lines):
            ImageDraw.Draw(paper).text((90, 100 + at * 60), words, font=font("latin", 32), fill="black")
        file = io.BytesIO()
        paper.save(file, "JPEG", quality=92)
        sent = browser.send("POST", f"/api/addons/scan/photo?document={made}", file.getvalue(), {"Content-Type": "application/octet-stream"})  # fmt: skip
        recipe = '{"corners":[[0,0],[1,0],[1,1],[0,1]],"look":"photo","turn":0}'
        page = sent.json["page"]["id"]
        done = browser.send("POST", f"/api/addons/scan/result?page={page}&version=0&recipe={recipe}", file.getvalue(), {"Content-Type": "application/octet-stream"})  # fmt: skip
        assert done.status == 200, done.json
    return made


@needs_tesseract
@pytest.mark.parametrize("options", [{}, {**SMALL, "color_scheme": "dark"}], ids=["computer", "phone"])
def test_from_pages_to_a_searchable_pdf(
    open_page: OpenPage, browser: Browser, filled: Application, tmp_path: Path, options: Any
) -> None:
    use_tools(filled)
    filled.own.person.set("language", "en")  # Veil speaks English here, the browser Portuguese.
    made = document(browser, PORTUGUESE, WORDS, ENGLISH)
    page = open_page(f"#/scan/document/{made}", locale="pt-BR", **options)
    other = open_page(f"#/scan/document/{made}")
    card = page.locator("section.card", has=page.get_by_role("heading", name="Text", exact=True))
    expect(card).to_contain_text("Turn the pages into text")
    expect(card.get_by_role("button", name="Copy")).to_be_hidden()
    card.get_by_role("button", name="Recognise text").click()
    dialog = page.get_by_role("dialog", name="Recognise text")
    pressed = dialog.get_by_role("group", name="Languages on the pages").locator("[aria-pressed=true]")
    expect(pressed).to_have_text(["Portuguese"])
    dialog.get_by_role("button", name="English").click()
    dialog.get_by_role("button", name="Choose").click()
    expect(dialog.get_by_role("button", name="Start")).to_be_disabled()
    dialog.get_by_role("button", name="Page 1").click()
    dialog.get_by_role("button", name="Page 2").click()
    assert page.evaluate(CHECK_DESIGN) == [] and page.evaluate(CHECK_STRUCTURE) == []
    dialog.get_by_role("button", name="Start").click()
    expect(card).to_contain_text("2 of 3 pages read.", timeout=60_000)
    expect(card).to_contain_text("Não há razão para preocupação.")
    expect(card).to_contain_text("casa = house")
    expect(other.get_by_text("casa = house")).to_be_visible()  # The other device sees it, too.
    expect(card.get_by_role("region")).to_have_count(1)
    assert page.evaluate(CHECK_DESIGN) == [] and page.evaluate(CHECK_STRUCTURE) == []

    card.get_by_role("button", name="Recognise text").click()
    expect(pressed).to_have_text(["English", "Portuguese"])  # Remembered.
    expect(dialog.get_by_role("button", name="New and changed")).to_have_attribute("aria-pressed", "true")
    dialog.get_by_role("button", name="Start").click()
    expect(card).to_contain_text("quick brown fox", timeout=60_000)

    with page.expect_download() as waiting:
        card.get_by_role("button", name="Download .txt").click()
    assert waiting.value.suggested_filename == "Carta 1.txt"
    waiting.value.save_as(tmp_path / "text.txt")
    text = (tmp_path / "text.txt").read_text("utf-8")
    assert text.index("Atenção:") < text.index("livro = book") < text.index("quick brown fox")

    card.get_by_role("button", name="Searchable PDF").click()
    with page.expect_download() as waiting:
        page.get_by_role("dialog").get_by_role("button", name="Save on this device").click()
    waiting.value.save_as(tmp_path / "scan.pdf")
    data = (tmp_path / "scan.pdf").read_bytes()
    assert "Não há razão para preocupação." in text_of(data) and "livro = book" in text_of(data, 1)
    left = 90 + font("latin", 32).getlength("Atenção: a ")
    found = place_of(data, "informação")
    assert (found[0], found[2]) == pytest.approx(
        (left, left + font("latin", 32).getlength("informação")), abs=8
    )
    assert abs((found[1] + found[3]) / 2 - 120) < 12

    page.get_by_role("button", name="Make a PDF").click()  # This one stays without the text.
    with page.expect_download() as waiting:
        page.get_by_role("dialog").get_by_role("button", name="Save on this device").click()
    waiting.value.save_as(tmp_path / "plain.pdf")
    assert text_of((tmp_path / "plain.pdf").read_bytes()) == ""

    card.get_by_role("button", name="Make cards").click()
    page.get_by_role("dialog").get_by_role("button", name="One card for each line").click()
    expect(page.get_by_text("6 new cards in Cards.")).to_be_visible()
    card.get_by_role("button", name="Use the text").click()
    choices = page.get_by_role("dialog")
    expect(choices.get_by_role("button", name="Keep as a note")).to_be_visible()
    choices.get_by_role("button", name="Open as text").click()
    expect(page).to_have_url(re.compile("#/text"))
    expect(page.locator("main textarea").first).to_have_value(re.compile("Não há razão para preocupação"))


@needs_tesseract
def test_with_the_keyboard_only(open_page: OpenPage, browser: Browser, filled: Application) -> None:
    use_tools(filled)
    page = open_page(f"#/scan/document/{document(browser, ENGLISH)}", locale="en")
    start = page.get_by_role("button", name="Recognise text")
    start.focus()
    page.keyboard.press("Enter")
    dialog = page.get_by_role("dialog")
    expect(dialog.locator("[data-first]")).to_be_focused()
    page.keyboard.press("Space")
    expect(dialog).to_contain_text("Choose at least one language")
    page.keyboard.press("Space")
    dialog.get_by_role("button", name="Start").focus()
    page.keyboard.press("Enter")
    expect(page.get_by_text("quick brown fox")).to_be_visible(timeout=60_000)
    expect(page.get_by_role("heading", name="Text", exact=True)).to_be_focused()


@needs_tesseract
def test_with_a_gamepad(open_page: OpenPage, browser: Browser, filled: Application) -> None:
    use_tools(filled)
    page = open_page(f"#/scan/document/{document(browser, ENGLISH)}", locale="en")
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    expect(page.get_by_role("button", name="Recognise text")).to_be_visible()
    pad = Pad(page)
    pad.walk_to("Recognise text")
    pad.press("A")
    expect(page.get_by_role("dialog").locator("[data-first]")).to_be_focused()
    pad.walk_to("Start")
    pad.press("A")
    expect(page.get_by_text("quick brown fox")).to_be_visible(timeout=60_000)
    pad.walk_to("Searchable PDF")
    pad.press("A")
    expect(page.get_by_role("dialog").get_by_role("button", name="Save on this device")).to_be_visible()
    pad.press("B")
    expect(page.get_by_role("dialog")).to_have_count(0)


def test_the_program_is_offered_first(open_page: OpenPage, browser: Browser, filled: Application) -> None:
    filled.own.person.set("language", "en")
    page = open_page(f"#/scan/document/{document(browser, ENGLISH)}", locale="pt-BR", **SMALL)
    page.get_by_role("button", name="Recognise text").click()
    dialog = page.get_by_role("dialog", name="Recognise text")
    expect(dialog).to_contain_text("Everything is read on this computer.")
    if dialog.get_by_role("heading", name="Setup needed").count():
        return  # No copy for this computer: it says so.
    expect(dialog.locator(".chip[aria-pressed=true]")).to_contain_text(["Portuguese"])
    expect(dialog).to_contain_text("Veil can download Tesseract and Portuguese now")
    assert page.evaluate(CHECK_DESIGN) == [] and page.evaluate(CHECK_STRUCTURE) == []


def sheet_file(*lines: str) -> dict[str, Any]:
    paper = Image.new("RGB", (WIDTH, HEIGHT), "white")
    for at, words in enumerate(lines):
        ImageDraw.Draw(paper).text((90, 100 + at * 60), words, font=font("latin", 32), fill="black")
    file = io.BytesIO()
    paper.save(file, "JPEG", quality=92)
    return {"name": "letter.jpg", "mimeType": "image/jpeg", "buffer": file.getvalue()}


@needs_tesseract
def test_text_recognition_is_easy_to_find_and_to_keep_on(
    open_page: OpenPage, browser: Browser, filled: Application
) -> None:
    """One button reads a photo. A switch does the same with every new page."""
    use_tools(filled)
    page = open_page("#/scan/text", locale="en")
    chooser = page.get_by_role("dialog", name="Extract text from a photo")
    expect(chooser.get_by_role("button", name="Choose photos")).to_be_focused()
    expect(page.get_by_text("and their text in many languages")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == [] and page.evaluate(CHECK_STRUCTURE) == []
    chooser.get_by_label("Photos", exact=True).set_input_files(sheet_file(*ENGLISH))
    dialog = page.get_by_role("dialog", name="Recognise text")
    dialog.get_by_role("button", name="Start").click(timeout=60_000)
    expect(page.get_by_text("quick brown fox")).to_be_visible(timeout=60_000)
    expect(page.get_by_role("button", name="Extract text", exact=True)).to_be_visible()

    page.evaluate("location.hash = '#/scan'")
    always = page.get_by_role("switch", name="Recognise text in new scans (OCR)")
    expect(always).not_to_be_checked()
    always.check()
    page.get_by_label("Photos", exact=True).first.set_input_files(
        sheet_file("A second letter", "about the garden")
    )
    expect(page.get_by_text("about the garden")).to_be_visible(timeout=60_000)  # Without a question.
    expect(page.get_by_role("dialog")).to_have_count(0)
    page.evaluate("location.hash = '#/settings/addons'")
    page.locator("details[data-addon=scan] > summary").click()
    expect(page.get_by_role("switch", name="Recognise text in new scans (OCR)")).to_be_checked()


def test_text_recognition_is_found_by_its_names(open_page: OpenPage, filled: Application) -> None:
    page = open_page("#/", locale="en")
    expect(page.locator(".addon-card").first).to_be_visible()
    page.keyboard.press("Control+k")
    for word in ("ocr", "extract text", "searchable pdf"):
        page.get_by_role("searchbox", name="Search in Veil").fill(word)
        expect(page.locator(".find-hit", has_text="Extract text from a photo")).to_be_visible()
    page.locator(".find-hit", has_text="Extract text from a photo").click()
    page.wait_for_url(re.compile("#/scan/text"))
