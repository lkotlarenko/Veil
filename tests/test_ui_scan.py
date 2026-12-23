# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Scan in a real browser: finding the paper, correcting it, and making a PDF."""

from __future__ import annotations

import base64
import io
import json
import math
import random
from pathlib import Path
from typing import Any

import pypdfium2
import pytest
from PIL import Image, ImageChops, ImageDraw, ImageFilter

from tests.browser import CHECK_DESIGN, FAKE_PAD, OpenPage, Pad, playwright  # type: ignore[attr-defined]
from tests.helpers import Browser
from tests.test_ui_screens import CHECK_STRUCTURE

expect = playwright.expect
PHONE: dict[str, Any] = {"viewport": {"width": 390, "height": 844}, "has_touch": True, "is_mobile": True}
SIZE = (1200, 1600)
TILTED = ((190, 260), (930, 170), (1060, 1330), (110, 1420))
Quad = tuple[tuple[int, int], ...]


def solve(rows: list[list[float]]) -> list[float]:
    for column in range(len(rows)):
        top = max(range(column, len(rows)), key=lambda row: abs(rows[row][column]))
        rows[column], rows[top] = rows[top], rows[column]
        for row in range(len(rows)):
            if row != column:
                part = rows[row][column] / rows[column][column]
                rows[row] = [a - part * b for a, b in zip(rows[row], rows[column], strict=True)]
    return [row[-1] / row[at] for at, row in enumerate(rows)]


def snap(corners: Quad = TILTED, table: tuple[int, int, int] = (92, 74, 60), seed: int = 1) -> bytes:
    """A photo of a letter on a table, with a shadow. Its top left quarter has a red mark."""
    chance = random.Random(seed)  # noqa: S311 - a made-up photo
    sheet = Image.new("RGB", (840, 1188), (246, 243, 234))
    pen = ImageDraw.Draw(sheet)
    pen.rectangle((80, 80, 260, 200), fill=(190, 30, 30))
    for line in range(260, 1100, 36):
        at = 80
        while at < 700:
            wide = chance.randint(20, 90)
            pen.rectangle((at, line, at + wide, line + 12), fill=(35, 35, 45))
            at += wide + 14
    rows = []
    for (x, y), (u, v) in zip(corners, ((0, 0), (840, 0), (840, 1188), (0, 1188)), strict=True):
        rows += [[x, y, 1, 0, 0, 0, -u * x, -u * y, u], [0, 0, 0, x, y, 1, -v * x, -v * y, v]]
    way = solve([[float(value) for value in row] for row in rows])
    photo = Image.new("RGB", SIZE, table)
    mask = Image.new("L", sheet.size, 255).transform(SIZE, Image.Transform.PERSPECTIVE, way)
    photo.paste(sheet.transform(SIZE, Image.Transform.PERSPECTIVE, way, Image.Resampling.BICUBIC), mask=mask)
    light = Image.linear_gradient("L").resize(SIZE).point([150 + value * 105 // 255 for value in range(256)])
    photo = ImageChops.multiply(photo, Image.merge("RGB", (light,) * 3)).filter(ImageFilter.GaussianBlur(1))
    file = io.BytesIO()
    photo.save(file, "JPEG", quality=88)
    return file.getvalue()


FIND = """async text => {
  const { pixels } = await import('/addons/scan/engine.js'); const { findPaper } = await import('/addons/scan/find.js');
  return findPaper(await pixels('data:image/jpeg;base64,' + text));
}"""


@pytest.mark.parametrize(("corners", "table"), [
    (TILTED, (92, 74, 60)), (TILTED, (205, 200, 192)), (((60, 80), (1140, 90), (1130, 1510), (70, 1500)), (40, 40, 45)),
    (((420, 130), (1100, 520), (700, 1450), (90, 930)), (70, 90, 120)), (((200, -60), (1000, -40), (1040, 1100), (160, 1120)), (60, 60, 60)),
])  # fmt: skip
def test_the_paper_is_found(open_page: OpenPage, corners: Quad, table: tuple[int, int, int]) -> None:
    page = open_page("#/scan")
    found = page.evaluate(FIND, base64.b64encode(snap(corners, table)).decode())
    assert found
    real = [(min(max(x, 0), SIZE[0]), min(max(y, 0), SIZE[1])) for x, y in corners]
    places = [(x * SIZE[0], y * SIZE[1]) for x, y in found]
    if min(y for _, y in corners) >= 0:
        assert all(min(math.dist(place, corner) for place in places) < 25 for corner in real), places
    else:  # The sheet reaches out of the photo. Its lower corners are still right.
        assert all(min(math.dist(place, corner) for place in places) < 25 for corner in real[2:]), places


def test_no_paper_is_made_up(open_page: OpenPage) -> None:
    page = open_page("#/scan")
    for color in ((255, 255, 255), (90, 90, 90)):
        file = io.BytesIO()
        Image.new("RGB", (900, 700), color).save(file, "JPEG")
        assert page.evaluate(FIND, base64.b64encode(file.getvalue()).decode()) is None


def add(page: Any, *photos: bytes) -> None:
    page.get_by_label("Photos").set_input_files(
        [
            {"name": f"IMG_{at}.jpg", "mimeType": "image/jpeg", "buffer": data}
            for at, data in enumerate(photos)
        ]
    )


def read(browser: Browser, page: dict[str, Any], what: str = "page") -> Image.Image:
    return Image.open(io.BytesIO(browser.get(page["addresses"][what]).body)).convert("RGB")


def pages_of(browser: Browser) -> list[dict[str, Any]]:
    (document,) = browser.get("/api/addons/scan/documents").json["documents"]
    return list(browser.get(f"/api/addons/scan/document?id={document['id']}").json["pages"])


@pytest.mark.parametrize("options", [{}, {**PHONE, "color_scheme": "dark"}], ids=["computer", "phone"])
def test_from_a_photo_to_a_pdf(open_page: OpenPage, browser: Browser, tmp_path: Path, options: Any) -> None:
    other = open_page("#/scan", color_scheme="dark")
    page = open_page("#/scan", **options)
    expect(page.get_by_text("No documents yet.")).to_be_visible()
    if options:
        expect(page.get_by_role("button", name="Take a photo")).to_be_visible()
        assert page.get_by_label("Photo", exact=True).get_attribute("capture") == "environment"
    assert page.evaluate(CHECK_DESIGN) == [] and page.evaluate(CHECK_STRUCTURE) == []
    add(page, snap(), snap(seed=2))
    expect(page.locator(".scan-pages li")).to_have_count(2, timeout=30_000)
    expect(page.get_by_text("Touch to change")).to_have_count(2, timeout=30_000)
    expect(other.locator(".scan-tile")).to_contain_text("2 pages")  # The other device knows it already.
    assert page.evaluate(CHECK_DESIGN) == [] and page.evaluate(CHECK_STRUCTURE) == []

    first = pages_of(browser)[0]
    result = read(browser, first)
    assert result.height / result.width == pytest.approx(math.sqrt(2), abs=0.02)  # A sheet of A4.
    red = result.getpixel((round(result.width * 0.2), round(result.height * 0.12)))
    paper = [result.getpixel((round(result.width * x), round(result.height * y))) for x, y in ((0.95, 0.05), (0.04, 0.5), (0.95, 0.97))]  # fmt: skip
    assert isinstance(red, tuple) and red[0] > 120 and red[1] < 90
    assert all(isinstance(color, tuple) and min(color) > 235 for color in paper), paper  # No shadow is left.

    page.get_by_role("button", name="Make a PDF").click()
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_role("button", name="Open in PDF")).to_be_visible()
    with page.expect_download() as waiting:
        dialog.get_by_role("button", name="Save on this device").click()
    target = tmp_path / "scan.pdf"
    waiting.value.save_as(target)
    with pypdfium2.PdfDocument(target) as pdf:
        assert len(pdf) == 2
        assert pdf[0].get_size() == pytest.approx((595.28, 841.89), abs=0.1)
        seen = pdf[0].render(scale=1).to_pil().convert("RGB")
    assert ImageChops.difference(seen, result.resize(seen.size)).convert("L").resize((1, 1)).getpixel((0, 0)) in range(12)  # fmt: skip


def test_a_page_is_corrected_with_the_mouse_and_the_keys(open_page: OpenPage, browser: Browser) -> None:
    page = open_page("#/scan")
    add(page, snap())
    page.get_by_text("Touch to change").click(timeout=30_000)
    corner = page.get_by_role("button", name="Top left corner")
    expect(page.locator(".scan-result canvas")).to_be_visible(timeout=20_000)
    before = pages_of(browser)[0]
    box = corner.bounding_box()
    assert box
    page.mouse.move(box["x"] + 22, box["y"] + 22)
    page.mouse.down()
    page.mouse.move(box["x"] + 62, box["y"] + 72, steps=4)
    expect(page.locator(".scan-loupe")).to_be_visible()
    assert "picture/" in page.evaluate(
        "getComputedStyle(document.querySelector('.scan-loupe')).backgroundImage"
    )
    page.mouse.up()
    expect(page.locator(".scan-loupe")).to_be_hidden()
    low = page.get_by_role("button", name="Bottom right corner")
    low.focus()
    page.keyboard.press("Enter")
    expect(low).to_have_attribute("aria-pressed", "true")
    for _ in range(3):
        page.keyboard.press("ArrowUp")
    page.keyboard.press("Escape")
    expect(low).to_have_attribute("aria-pressed", "false")
    page.get_by_role("button", name="Black and white").click()
    page.get_by_role("button", name="Turn right").click()
    assert page.evaluate(CHECK_DESIGN) == [] and page.evaluate(CHECK_STRUCTURE) == []
    page.get_by_role("button", name="Save", exact=True).click()
    expect(page.get_by_text("Touch to change")).to_be_visible(timeout=20_000)
    (after,) = pages_of(browser)
    assert after["version"] == before["version"] + 1
    assert (after["recipe"]["look"], after["recipe"]["turn"]) == ("black", 1)
    old, new = before["recipe"]["corners"], after["recipe"]["corners"]
    assert new[0][0] > old[0][0] + 0.03 and new[0][1] > old[0][1] + 0.03 and new[1] == old[1]
    assert new[2][1] == pytest.approx(old[2][1] - 0.012, abs=0.001)
    result = read(browser, after)
    assert result.width > result.height
    grey = sum(result.convert("L").histogram()[60:196]) / (result.width * result.height)
    assert grey < 0.12, "only black and white is left"

    page.get_by_role("button", name="Make a PDF").click()
    page.get_by_role("dialog").get_by_role("button", name="Save in Drop").click()
    expect(page.get_by_text("in Drop.")).to_be_visible()
    (kept,) = browser.get("/api/addons/drop/files").json["files"]
    data = browser.get(f"/api/addons/drop/download/{kept['id']}").body
    assert b"/BitsPerComponent 1 " in data and b"/FlateDecode" in data
    with pypdfium2.PdfDocument(data) as pdf:
        assert pdf[0].get_size()[0] > pdf[0].get_size()[1]
        seen = pdf[0].render(scale=1).to_pil().convert("L")
    assert ImageChops.difference(seen, result.convert("L").resize(seen.size)).resize((1, 1)).getpixel((0, 0)) in range(12)  # fmt: skip


def test_a_gamepad_moves_a_corner(open_page: OpenPage, browser: Browser) -> None:
    page = open_page("#/scan")
    add(page, snap())
    expect(page.get_by_text("Touch to change")).to_be_visible(timeout=30_000)
    before = pages_of(browser)[0]
    page.context.add_init_script(FAKE_PAD)
    page.goto(page.url.split("#")[0] + f"#/scan/page/{before['id']}")
    page.reload()
    expect(page.locator(".scan-result canvas")).to_be_visible(timeout=20_000)
    pad = Pad(page)
    pad.walk_to("Top left corner")
    pad.press("A")
    corner = page.get_by_role("button", name="Top left corner")
    expect(corner).to_have_attribute("aria-pressed", "true")
    for _ in range(4):
        pad.press("RIGHT")
    pad.press("B")
    expect(corner).to_have_attribute("aria-pressed", "false")
    pad.walk_to("Save")
    pad.press("A")
    expect(page.get_by_text("Touch to change")).to_be_visible(timeout=20_000)
    assert pages_of(browser)[0]["recipe"]["corners"][0][0] > before["recipe"]["corners"][0][0] + 0.01


def test_pages_are_sorted_renamed_and_deleted(open_page: OpenPage, browser: Browser) -> None:
    page = open_page("#/scan")
    add(page, snap(), snap(seed=2), snap(seed=3))
    expect(page.get_by_text("Touch to change")).to_have_count(3, timeout=40_000)
    before = [item["id"] for item in pages_of(browser)]
    page.locator(".scan-pages li").nth(2).get_by_role("button", name="Up").click()
    expect(page.locator(".scan-pages li").nth(1).get_by_role("link")).to_have_attribute("href", f"#/scan/page/{before[2]}")  # fmt: skip
    assert [item["id"] for item in pages_of(browser)] == [before[0], before[2], before[1]]
    page.get_by_role("button", name="Delete page 1").click()
    page.get_by_role("dialog").get_by_role("button", name="Delete").click()
    expect(page.locator(".scan-pages li")).to_have_count(2)
    page.get_by_role("button", name="Rename").click()
    page.get_by_role("dialog").get_by_label("Name").fill("Lease")
    page.get_by_role("dialog").get_by_role("button", name="Rename").click()
    expect(page.get_by_role("heading", name="Lease")).to_be_visible()
    page.get_by_role("button", name="Delete the document").click()
    page.get_by_role("dialog").get_by_role("button", name="Delete").click()
    expect(page.get_by_text("No documents yet.")).to_be_visible()


def test_photos_of_other_tools_and_photos_that_were_left(open_page: OpenPage, browser: Browser) -> None:
    document = browser.post("/api/addons/scan/create", {"name": "Left"}).json["document"]["id"]
    sent = browser.send("POST", f"/api/addons/scan/photo?document={document}", snap(), {"Content-Type": "application/octet-stream"})  # fmt: skip
    assert sent.status == 200
    page = open_page(f"#/scan/document/{document}")
    expect(page.get_by_text("Only the photo so far")).to_be_visible()
    page.get_by_role("button", name="Finish the photos").click()
    expect(page.get_by_text("Touch to change")).to_be_visible(timeout=30_000)
    expect(page.get_by_role("button", name="Finish the photos")).to_be_hidden()
    browser.send("POST", "/api/files/upload", snap(), {"Content-Type": "application/octet-stream", "X-Veil-Name": "Table.jpg"})  # fmt: skip
    page.get_by_role("button", name="Use the pictures").click()
    expect(page.get_by_role("dialog")).to_contain_text("What would you like to do?")


@pytest.mark.parametrize("text", ["(a) \\ ) endobj", "Größe 猫 😀", ""])
def test_a_pdf_with_any_title(open_page: OpenPage, text: str) -> None:
    page = open_page("#/scan")
    file = io.BytesIO()
    Image.new("L", (300, 200), 200).save(file, "JPEG")
    made = page.evaluate("""async ([title, text]) => {
      const { jpegSheet, blackSheet, makePdf } = await import('/addons/scan/pdf-file.js');
      const bytes = Uint8Array.from(atob(text), sign => sign.charCodeAt(0));
      const data = new Uint8ClampedArray(9 * 5 * 4).fill(255); data.fill(0, 0, 16);
      const pdf = makePdf(title, [jpegSheet(bytes), await blackSheet({ width: 9, height: 5, data })]);
      return [...new Uint8Array(await pdf.arrayBuffer())];
    }""", [text, base64.b64encode(file.getvalue()).decode()])  # fmt: skip
    with pypdfium2.PdfDocument(bytes(made)) as pdf:
        assert pdf.get_metadata_dict()["Title"] == text
        assert [round(max(pdf[at].get_size())) for at in range(2)] == [842, 842]
        assert pdf[0].render(scale=0.2).to_pil().convert("L").getpixel((40, 20)) == pytest.approx(200, abs=2)
        small = pdf[1].render(scale=0.2).to_pil().convert("L")
        assert small.getpixel((8, 4)) < 90 and small.getpixel((small.width - 9, 40)) > 240


def test_the_guide_of_a_recipe_matches(open_page: OpenPage) -> None:
    """What the page sends is what the server takes."""
    from veil.addons.scan.recipe import read_recipe

    corners = open_page("#/scan").evaluate("async () => (await import('/addons/scan/find.js')).WHOLE")
    assert json.loads(read_recipe(json.dumps({"corners": corners, "look": "colour", "turn": 0})))["corners"]
