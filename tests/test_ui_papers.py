# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The editor for PDFs in a real browser: texts, pictures, signatures, marks, forms and pages, with every kind of input."""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from typing import Any

import pytest

from tests.browser import CHECK_DESIGN, FAKE_PAD, OpenPage, Pad, playwright  # type: ignore[attr-defined]
from tests.files import picture
from tests.helpers import wait_for
from tests.looks import LOOKS
from tests.pdfs import pages as empty_pages
from tests.test_docs_tool import drawn, form
from tests.test_docs_tool import words as words_in
from veil.addons.docs.addon import DocsAddon
from veil.app import Application

expect = playwright.expect
State = dict[str, Any]


@pytest.fixture
def docs(filled: Application) -> DocsAddon:
    addon = filled.addons.addons["docs"]
    assert isinstance(addon, DocsAddon)
    return addon


def begin(open_page: OpenPage, *files: tuple[str, bytes], **options: Any) -> Any:
    """Open PDFs of this device as a person does."""
    page = open_page("#/docs", **options)
    page.get_by_role("button", name="Edit a PDF").click()
    with page.expect_file_chooser() as chooser:
        page.get_by_role("dialog").get_by_role("button", name="From this device").click()
    chooser.value.set_files(
        [{"name": name, "mimeType": "application/pdf", "buffer": data} for name, data in files]
    )
    page.get_by_role("dialog").get_by_role("button", name="Open", exact=True).click()
    expect(page.locator(".docs-canvas")).to_be_visible(timeout=60_000)
    return page


def test_a_pdf_in_drop_opens_in_docs(open_page: OpenPage, docs: DocsAddon) -> None:
    page = open_page("#/drop")
    page.locator("input[type=file]").set_input_files([{"name": "Form.pdf", "mimeType": "application/pdf", "buffer": empty_pages((300, 400))}])  # fmt: skip
    page.get_by_role("button", name="Use Form.pdf").click()
    page.get_by_role("dialog").get_by_role("button", name="Edit in Docs").click()
    expect(page.locator(".docs-canvas")).to_be_visible(timeout=60_000)
    assert saved(docs, page, lambda paper: paper["title"] == "Form")


def saved(docs: DocsAddon, page: Any, right: Callable[[State], object]) -> State:
    key = int(page.evaluate("location.hash").rsplit("/", 1)[1])
    try:
        wait_for(lambda: bool(right(docs.papers.get(key))), 15)
    except AssertionError:
        raise AssertionError({name: docs.papers.get(key)[name] for name in ("pages", "values")}) from None
    return docs.papers.get(key)


def items(paper: State, at: int = 0) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = paper["pages"][at]["items"]
    return found


def tool(page: Any, name: str) -> Any:
    return page.get_by_role("group", name="What to add").get_by_role("button", name=name, exact=True)


def side(page: Any) -> Any:
    return page.get_by_role("complementary", name="What is chosen")


def drag(page: Any, target: Any, dx: float, dy: float) -> None:
    box = target.bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + dx / 2, y + dy / 2)
    page.mouse.move(x + dx, y + dy)
    page.mouse.up()


def test_a_text_is_written_moved_sized_and_turned(open_page: OpenPage, docs: DocsAddon) -> None:
    page = begin(open_page, ("letter.pdf", form()))
    tool(page, "Text").click()
    field = side(page).get_by_role("textbox", name="Text", exact=True)
    expect(field).to_be_focused()
    page.keyboard.type("Paid in full")
    thing = page.get_by_role("button", name="Text: Paid in full")
    expect(thing).to_be_visible()
    (before,) = items(
        saved(docs, page, lambda paper: items(paper) and items(paper)[0]["text"] == "Paid in full")
    )
    drag(page, thing, 40, 30)
    (after,) = items(saved(docs, page, lambda paper: items(paper)[0]["x"] > before["x"]))
    assert after["y"] > before["y"] and after["w"] == before["w"]
    drag(page, page.get_by_role("button", name="Bottom right corner"), -60, 0)
    (small,) = items(saved(docs, page, lambda paper: items(paper)[0]["w"] < before["w"]))
    assert abs(small["x"] - after["x"]) < 0.1 and abs(small["y"] - after["y"]) < 0.1, "the other corner stays"
    side(page).get_by_role("slider", name="Turned").fill("90")
    side(page).get_by_role("button", name="Bold").click()
    side(page).get_by_role("group", name="Colour").get_by_role("button", name="Red").click()
    assert saved(docs, page, lambda paper: items(paper)[0].get("r") == 90 and items(paper)[0].get("b") and items(paper)[0]["c"] == "b3362b")  # fmt: skip
    assert page.evaluate(CHECK_DESIGN) == []
    for _ in range(20):
        if tool(page, "Undo").is_disabled():
            break
        tool(page, "Undo").click()
    assert saved(docs, page, lambda paper: not items(paper))
    tool(page, "Redo").click()
    assert saved(docs, page, lambda paper: len(items(paper)) == 1)


def test_keys_move_size_turn_and_delete(open_page: OpenPage, docs: DocsAddon) -> None:
    page = begin(open_page, ("letter.pdf", form()))
    tool(page, "Shape").click()
    page.get_by_role("dialog").get_by_role("button", name="Rectangle").click()
    thing = page.get_by_role("button", name="Rectangle", exact=True)
    expect(thing).to_be_focused()
    (first,) = items(saved(docs, page, lambda paper: len(items(paper)) == 1))
    page.keyboard.press("Enter")
    page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Escape")
    assert saved(docs, page, lambda paper: (items(paper)[0]["x"], items(paper)[0]["y"]) == (first["x"] + 4, first["y"] + 4))  # fmt: skip
    page.keyboard.press("ArrowDown")
    expect(page.get_by_role("button", name="Bottom right corner")).to_be_focused()
    page.keyboard.press("Enter")
    page.keyboard.press("ArrowRight")
    page.keyboard.press("Escape")
    assert saved(docs, page, lambda paper: items(paper)[0]["w"] == first["w"] + 4)
    thing.focus()
    page.keyboard.press("ArrowUp")
    page.keyboard.press("Enter")
    page.keyboard.press("ArrowRight")
    page.keyboard.press("Escape")
    assert saved(docs, page, lambda paper: items(paper)[0].get("r") == 5)
    thing.focus()
    page.keyboard.press("Delete")
    assert saved(docs, page, lambda paper: not items(paper))


def test_drawing_marking_and_lines(open_page: OpenPage, docs: DocsAddon) -> None:
    page = begin(open_page, ("letter.pdf", form()))
    canvas = page.locator(".docs-canvas")
    tool(page, "Draw").click()
    for at in (0, 40):
        drag(page, canvas, 60, at)
    (ink,) = items(
        saved(docs, page, lambda paper: items(paper) and len(items(paper)[0].get("lines", [])) == 2)
    )
    assert ink["k"] == "ink"
    tool(page, "Highlight").click()
    drag(page, canvas, 80, 20)
    paper = saved(docs, page, lambda paper: len(items(paper)) == 2)
    assert items(paper)[1]["k"] == "mark"
    tool(page, "Highlight").click()
    tool(page, "Shape").click()
    page.get_by_role("dialog").get_by_role("button", name="Arrow").click()
    drag(page, page.get_by_role("button", name="End of the line"), 0, 80)
    arrow = items(
        saved(docs, page, lambda paper: len(items(paper)) == 3 and items(paper)[2].get("r", 0) > 5)
    )[2]
    assert 10 < arrow["r"] < 80
    assert page.evaluate(CHECK_DESIGN) == []


def test_a_signature_is_drawn_and_used_again(open_page: OpenPage, docs: DocsAddon) -> None:
    page = begin(open_page, ("one.pdf", empty_pages((400, 300), (400, 300))))
    tool(page, "Signature").click()
    dialog = page.get_by_role("dialog", name="Signature or stamp")
    drag(page, dialog.locator(".docs-pad"), 90, 30)
    assert page.evaluate(CHECK_DESIGN) == []
    dialog.get_by_role("button", name="Use it").click()
    expect(page.get_by_role("button", name="Drawing")).to_be_visible()
    side(page).get_by_role("button", name="Put on every page").click()
    paper = saved(docs, page, lambda paper: items(paper) and items(paper, 1))
    assert items(paper) == items(paper, 1)
    tool(page, "Signature").click()
    dialog.get_by_role("button", name="Use signature 1").click()
    assert saved(docs, page, lambda paper: len(items(paper)) == 2)


def test_a_form_is_filled_in_next_to_the_page(open_page: OpenPage, docs: DocsAddon) -> None:
    page = begin(open_page, ("form.pdf", form()))
    side(page).get_by_label("Your name").fill("Ada Example")
    side(page).get_by_role("checkbox", name="yes").check()
    side(page).get_by_role("button", name="Oslo").click()
    expect(page.locator(".docs-field.fresh")).to_have_count(3)
    paper = saved(docs, page, lambda paper: len(next(iter(paper["values"].values()), {})) == 3)
    assert set(next(iter(paper["values"].values())).values()) == {"Ada Example", True, "Oslo"}
    assert page.evaluate(CHECK_DESIGN) == []
    page.get_by_role("button", name="Save as PDF").click()
    ready = page.get_by_role("dialog").get_by_role("region").get_by_role("button", name="Download")
    expect(ready).to_be_visible(timeout=60_000)
    with page.expect_download() as download:
        ready.click()
    assert "Ada Example" in words_in(download.value.path().read_bytes())


def test_nothing_can_be_pressed_before_the_pdf_is_there(open_page: OpenPage, docs: DocsAddon) -> None:
    """Otherwise a fast press would be forgotten as soon as the PDF arrives."""
    page = open_page("#/docs")

    def slowly(route: Any) -> None:
        time.sleep(0.7)
        route.continue_()

    page.route(re.compile(r"/paper\?id="), slowly)
    page.get_by_role("button", name="Edit a PDF").click()
    with page.expect_file_chooser() as chooser:
        page.get_by_role("dialog").get_by_role("button", name="From this device").click()
    chooser.value.set_files([{"name": "one.pdf", "mimeType": "application/pdf", "buffer": empty_pages((100, 200), (200, 100))}])  # fmt: skip
    page.get_by_role("dialog").get_by_role("button", name="Open", exact=True).click()
    page.get_by_role("button", name="All pages").click(timeout=60_000)
    expect(page.locator(".docs-pages .tile")).to_have_count(2)


def test_pages_are_sorted_turned_added_and_deleted(open_page: OpenPage, docs: DocsAddon) -> None:
    page = begin(
        open_page, ("one.pdf", empty_pages((100, 200), (200, 100))), ("two.pdf", empty_pages((300, 300)))
    )
    page.get_by_role("button", name="All pages").click()
    tiles = page.locator(".docs-pages .tile")
    expect(tiles).to_have_count(3)
    tiles.nth(2).click()
    page.get_by_role("button", name="Move forward").click()
    page.get_by_role("button", name="Turn right").click()
    paper = saved(docs, page, lambda paper: paper["pages"][1]["turn"] == 90)
    second = paper["sources"][1]["id"]
    assert [leaf["s"] == second for leaf in paper["pages"]] == [False, True, False]
    page.get_by_role("button", name="Empty page").click()
    expect(tiles).to_have_count(4)
    page.get_by_role("button", name="Add a PDF").click()
    with page.expect_file_chooser() as chooser:
        page.get_by_role("dialog").get_by_role("button", name="From this device").click()
    chooser.value.set_files(
        [{"name": "more.pdf", "mimeType": "application/pdf", "buffer": empty_pages((50, 50))}]
    )
    page.get_by_role("dialog").get_by_role("button", name="Insert").click()
    expect(tiles).to_have_count(5, timeout=60_000)
    page.get_by_role("button", name="Delete", exact=True).click()
    paper = saved(docs, page, lambda paper: all(leaf["s"] != second for leaf in paper["pages"]))
    assert [leaf["s"] == paper["sources"][2]["id"] for leaf in paper["pages"]] == [False, True, False, False]
    assert page.evaluate(CHECK_DESIGN) == []


def test_what_is_on_a_turned_page_lies_where_it_is_seen(open_page: OpenPage, docs: DocsAddon) -> None:
    page = begin(open_page, ("one.pdf", empty_pages((400, 300))))
    page.get_by_role("button", name="All pages").click()
    page.locator(".docs-pages .tile").first.click()
    page.get_by_role("button", name="Turn right").click()
    page.get_by_role("button", name="Edit this page").click()
    tool(page, "Shape").click()
    page.get_by_role("dialog").get_by_role("button", name="Rectangle").click()
    side(page).get_by_role("group", name="Filling").get_by_role("button", name="Red").click()
    thing = page.get_by_role("button", name="Rectangle", exact=True)
    drag(page, thing, -50, -120)
    paper = saved(
        docs,
        page,
        lambda paper: items(paper) and items(paper)[0].get("fill") == "b3362b" and items(paper)[0]["x"] < 120,
    )
    canvas, box = page.locator(".docs-canvas").bounding_box(), thing.bounding_box()
    scale = 300 / canvas["width"]
    middle = (
        (box["x"] + box["width"] / 2 - canvas["x"]) * scale,
        (box["y"] + box["height"] / 2 - canvas["y"]) * scale,
    )
    page.get_by_role("button", name="Save as PDF").click()
    ready = page.get_by_role("dialog").get_by_role("region").get_by_role("button", name="Download")
    expect(ready).to_be_visible(timeout=60_000)
    with page.expect_download() as download:
        ready.click()
    image = drawn(download.value.path().read_bytes())
    assert image.size == (300, 400) and paper["pages"][0]["turn"] == 90
    assert image.getpixel((round(middle[0]), round(middle[1]))) == (0xB3, 0x36, 0x2B)
    wide, high = box["width"] * scale / 2, box["height"] * scale / 2
    assert wide > high, "it lies upright for the person who put it there"
    assert image.getpixel((round(middle[0] + wide + 4), round(middle[1]))) == (0, 0, 0)
    assert image.getpixel((round(middle[0] + wide - 6), round(middle[1]))) == (0xB3, 0x36, 0x2B)


def test_a_picture_is_put_on_a_page_with_only_a_gamepad(open_page: OpenPage, docs: DocsAddon) -> None:
    paper = docs.papers.make("Blank", [], (400, 300))
    page = open_page("#/docs")
    page.context.add_init_script(FAKE_PAD)
    page.goto(page.url.split("#")[0] + f"#/docs/paper/{paper}")
    page.reload()
    expect(page.locator(".docs-canvas")).to_be_visible()
    pad = Pad(page)
    pad.walk_to("Shape")
    pad.press("A")
    pad.walk_to("Circle")
    pad.press("A")
    expect(page.get_by_role("button", name="Circle", exact=True)).to_be_focused()
    before = items(saved(docs, page, lambda paper: len(items(paper)) == 1))[0]
    pad.press("A", "RIGHT", "RIGHT", "B")
    assert saved(docs, page, lambda paper: items(paper)[0]["x"] == before["x"] + 8)
    pad.press("RIGHT")
    assert pad.focused() == "Top right corner"
    pad.press("A", "UP", "B")
    assert saved(docs, page, lambda paper: items(paper)[0]["h"] == before["h"] + 4)


def test_pictures_come_from_the_device(open_page: OpenPage, docs: DocsAddon) -> None:
    paper = docs.papers.make("Blank", [], (400, 300))
    page = open_page(f"#/docs/paper/{paper}")
    tool(page, "Picture").click()
    with page.expect_file_chooser() as chooser:
        page.get_by_role("dialog").get_by_role("button", name="From this device").click()
    chooser.value.set_files([{"name": "boat.png", "mimeType": "image/png", "buffer": picture(3, 400, 300)}])
    page.get_by_role("dialog").get_by_role("button", name="Insert").click()
    (item,) = items(saved(docs, page, lambda paper: len(items(paper)) == 1))
    assert (item["w"], item["h"]) == (200, 150)
    drag(page, page.get_by_role("button", name="Bottom right corner"), 60, 10)
    (item,) = items(saved(docs, page, lambda paper: items(paper)[0]["w"] > 205))
    assert abs(item["w"] / item["h"] - 4 / 3) < 0.01, "a picture keeps its form"


@pytest.mark.parametrize("look", ["small-largest", "phone-wide-letters", "window-largest"])
def test_the_editor_fits_everywhere(open_page: OpenPage, docs: DocsAddon, look: str) -> None:
    options, prefs = LOOKS[look]
    page = begin(open_page, ("form.pdf", form()), **options)
    page.evaluate("prefs => localStorage.setItem('veil.prefs', JSON.stringify(prefs))", {"guideSeen": True, **prefs})  # fmt: skip
    page.reload()
    expect(side(page).get_by_label("Your name")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == [], "form"
    tool(page, "Text").click()
    assert page.evaluate(CHECK_DESIGN) == [], "text"
    tool(page, "Draw").click()
    assert page.evaluate(CHECK_DESIGN) == [], "draw"
    tool(page, "Signature").click()
    assert page.evaluate(CHECK_DESIGN) == [], "signature"
    page.keyboard.press("Escape")
    page.get_by_role("button", name="All pages").click()
    page.locator(".docs-pages .tile").first.click()
    assert page.evaluate(CHECK_DESIGN) == [], "pages"
