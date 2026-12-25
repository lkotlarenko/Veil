# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""PDF in a real browser: with mouse, touch, keyboard and gamepad."""

from __future__ import annotations

import io
from typing import Any

import pypdfium2 as pdfium
import pytest

from tests.browser import (  # type: ignore[attr-defined]
    CHECK_DESIGN,
    FAKE_PAD,
    OpenPage,
    Pad,
    playwright,
)
from tests.pdfs import jpeg, pages, secrets, talkative

expect = playwright.expect
DESKTOP = {"viewport": {"width": 1280, "height": 800}}
PHONE = {"viewport": {"width": 360, "height": 740}, "has_touch": True, "is_mobile": True}


def given(name: str, data: bytes) -> dict[str, Any]:
    kind = "image/jpeg" if name.endswith(".jpg") else "application/pdf"
    return {"name": name, "mimeType": kind, "buffer": data}


def choose(page: Any, *files: dict[str, Any]) -> None:
    page.locator(".pdf input[type=file]").set_input_files(list(files))


def order(page: Any) -> list[str]:
    """The pages in the grid by name, without their place."""
    names = page.locator(".pdf-pages .tile").evaluate_all(
        "all => all.sort((a, b) => a.dataset.index - b.dataset.index).map(item => item.getAttribute('aria-label'))"
    )
    return [name.split(": ", 1)[1].split(",")[0] for name in names]


def tile(page: Any, place: int) -> Any:
    return page.locator(f'.pdf-pages .tile[data-index="{place - 1}"]')


def widths(page: Any, press: str) -> list[int]:
    with page.expect_download() as waiting:
        page.get_by_role("region").get_by_role("button", name=press).click()
    document = pdfium.PdfDocument(io.BytesIO(waiting.value.path().read_bytes()))
    found = [round(document.get_page_size(at)[0]) for at in range(len(document))]
    document.close()
    return found


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_pages_are_sorted_turned_and_saved(open_page: OpenPage, theme: str, size: dict[str, Any]) -> None:
    page = open_page("#/pdf", color_scheme=theme, **size)

    def check(place: str) -> None:
        assert page.evaluate(CHECK_DESIGN) == [], place

    expect(page.get_by_role("heading", name="PDF", exact=True)).to_be_visible()
    check("empty")
    choose(
        page,
        given("one.pdf", pages((100, 200), (110, 200), (120, 200))),
        given("photo.jpg", jpeg((300, 200))),
    )
    expect(page.get_by_text("4 pages. Select some")).to_be_visible()
    page.locator(".pdf-bar").scroll_into_view_if_needed()
    expect(page.locator(".pdf-pages .tile")).to_have_count(4)  # Only pages on the screen are drawn.
    assert order(page) == ["page 1 of one.pdf", "page 2 of one.pdf", "page 3 of one.pdf", "photo.jpg"]
    tile(page, 3).click()
    expect(page.get_by_text("4 pages, 1 selected")).to_be_visible()
    check("selected")
    page.get_by_role("button", name="Move forward").click()
    page.get_by_role("button", name="Turn right").click()
    assert order(page) == ["page 1 of one.pdf", "page 3 of one.pdf", "page 2 of one.pdf", "photo.jpg"]
    tile(page, 2).click()
    tile(page, 1).click()
    page.get_by_role("button", name="Leave these out").click()
    expect(page.get_by_text("3 pages. Select some")).to_be_visible()
    page.get_by_role("button", name="Undo").click()
    expect(page.get_by_text("4 pages. Select some")).to_be_visible()
    page.get_by_role("textbox", name="Name of the new file").fill("Sorted")
    check("ready to save")
    page.get_by_role("button", name="Make PDF").click()
    expect(page.get_by_role("heading", name="Finished")).to_be_visible()
    check("result")
    assert widths(page, "Download") == [100, 200, 110, 842]
    page.get_by_role("button", name="Save in Veil").click()
    page.get_by_role("dialog").get_by_role("button", name="Drop").click()
    expect(page.get_by_text("Saved as “Sorted.pdf”.")).to_be_visible()
    page.get_by_role("button", name="Back to the files").click()
    expect(page.get_by_text("4 pages. Select some")).to_be_visible()


def test_pages_can_be_dragged_and_moved_with_a_number(open_page: OpenPage) -> None:
    page = open_page("#/pdf")
    choose(page, given("a.pdf", pages(*[(100 + at, 100) for at in range(6)])))
    expect(page.get_by_text("6 pages. Select some")).to_be_visible()
    tile(page, 1).drag_to(tile(page, 4))
    assert order(page) == [f"page {at} of a.pdf" for at in (2, 3, 4, 1, 5, 6)]
    tile(page, 6).click()
    tile(page, 5).click()
    tile(page, 6).drag_to(tile(page, 1))  # Selected pages go together.
    assert order(page) == [f"page {at} of a.pdf" for at in (5, 6, 2, 3, 4, 1)]
    page.get_by_role("button", name="Move to…").click()
    page.get_by_role("dialog").get_by_role("textbox").fill("5")
    page.get_by_role("dialog").get_by_role("button", name="Move").click()
    assert order(page) == [f"page {at} of a.pdf" for at in (2, 3, 4, 1, 5, 6)]


def test_files_are_put_in_order(open_page: OpenPage) -> None:
    page = open_page("#/pdf")
    choose(page, given("a.pdf", pages((100, 100))), given("b.pdf", pages((100, 100))))
    expect(page.get_by_text("2 pages. Select some")).to_be_visible()
    page.get_by_role("button", name="Down: a.pdf").click()
    expect(page.get_by_role("button", name="Up: a.pdf")).to_be_focused()
    expect(page.get_by_text("a.pdf: place 2 of 2.")).to_be_attached()
    assert order(page) == ["page 1 of b.pdf", "page 1 of a.pdf"]
    page.locator('.order > [data-index="1"]').drag_to(page.locator('.order > [data-index="0"]'))
    assert order(page) == ["page 1 of a.pdf", "page 1 of b.pdf"]


def test_a_pdf_is_split_into_parts(open_page: OpenPage) -> None:
    page = open_page("#/pdf")
    choose(page, given("a.pdf", pages(*[(100, 100)] * 5)))
    page.get_by_role("button", name="Several parts").click()
    expect(page.get_by_text("Write which pages belong together")).to_be_visible()
    parts = page.get_by_role("textbox", name="Which pages belong together")
    parts.fill("1-2, 9")
    expect(page.get_by_text("“9” does not fit. There are 5 pages.")).to_be_visible()
    expect(page.get_by_role("button", name="Make PDF")).to_be_disabled()
    parts.fill("1-2, 4-")
    page.get_by_role("button", name="Make 2 PDFs").click()
    expect(page.get_by_role("heading", name="Finished")).to_be_visible()
    expect(page.get_by_text("a 2.pdf")).to_be_visible()


@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_hidden_details_are_shown_and_taken_out(open_page: OpenPage, size: dict[str, Any]) -> None:
    page = open_page("#/pdf/details", **size)
    choose(page, given("letter.pdf", talkative()))
    expect(page.get_by_text("Author: SECRETINFO")).to_be_visible()
    expect(page.get_by_text("2 pictures with details, such as the camera or the place")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    page.get_by_role("button", name="Make clean copies").click()
    expect(page.get_by_role("heading", name="Finished")).to_be_visible()
    with page.expect_download() as waiting:
        page.get_by_role("region").get_by_role("button", name="Download").click()
    assert not secrets(waiting.value.path().read_bytes())


@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_the_other_tools_show_what_is_missing(open_page: OpenPage, size: dict[str, Any]) -> None:
    page = open_page("#/pdf/smaller", expect="400", **size)
    expect(page.get_by_text("Choose a PDF first.").first).to_be_visible()
    choose(page, given("broken.pdf", b"%PDF-1.7 nothing"), given("fine.pdf", pages((100, 100), (100, 100))))
    expect(page.get_by_text("broken.pdf: This file is damaged or no PDF.")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    page.get_by_role("button", name="To pictures").click()
    expect(page.get_by_text("fine.pdf, 2 pages")).to_be_visible()
    page.get_by_role("textbox", name="Pages").fill("3")
    expect(page.get_by_text("“3” does not fit. There are 2 pages.")).to_be_visible()
    page.get_by_role("textbox", name="Pages").fill("2")
    assert page.evaluate(CHECK_DESIGN) == []
    page.get_by_role("button", name="Make pictures").click()
    expect(page.get_by_role("heading", name="Finished")).to_be_visible()


def test_pdf_can_be_used_with_a_gamepad_alone(open_page: OpenPage) -> None:
    page = open_page("#/pdf")
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    choose(page, given("a.pdf", pages((100, 100), (110, 100), (120, 100))))
    expect(page.get_by_text("3 pages. Select some")).to_be_visible()
    pad = Pad(page)
    pad.press("DOWN")
    pad.walk_to("1: page 1 of a.pdf")
    pad.press("X")  # Look closer.
    expect(page.locator("dialog.viewer, .viewer").first).to_be_visible()
    pad.press("B")
    assert "1: page 1 of a.pdf" in pad.focused()
    pad.press("A")
    expect(page.get_by_text("3 pages, 1 selected")).to_be_visible()
    pad.walk_to("Move back")
    pad.press("A", "A")
    assert order(page) == [f"page {at} of a.pdf" for at in (2, 3, 1)]
    expect(page.get_by_role("button", name="Move back")).to_be_disabled()
    pad.walk_to("Make PDF")
    pad.press("A")
    expect(page.get_by_role("heading", name="Finished")).to_be_visible()
    assert widths(page, "Download") == [110, 120, 100]


def test_a_comic_is_not_offered_to_pdf(open_page: OpenPage) -> None:
    """The kind of a file is not enough: comics and PDFs are both books."""
    page = open_page("#/drop")
    page.locator("input[type=file]").first.set_input_files(
        [given("a.pdf", pages((100, 100))), {"name": "b.cbz", "mimeType": "application/zip", "buffer": b"PK"}]
    )
    expect(page.get_by_text("b.cbz").first).to_be_visible()
    offered = page.evaluate(
        """async () => {
          const { fits } = await import('/kit/kinds.js');
          const { addons } = await (await fetch('/api/addons')).json();
          const { kinds, endings } = addons.find(item => item.id === 'pdf').accepts;
          return ['a.pdf', 'A.PDF', 'b.cbz'].map(name => fits({ kind: 'book', name }, kinds, endings));
        }"""
    )
    assert offered == [True, True, False]
