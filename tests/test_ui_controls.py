# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Controls follow the theme, and are still the real elements of the browser."""

from __future__ import annotations

import io
import itertools
from typing import Any

import pytest
from PIL import Image

from tests.browser import (  # type: ignore[attr-defined]
    CHECK_DESIGN,
    FAKE_PAD,
    OpenPage,
    Pad,
    playwright,
)
from tests.helpers import Browser, wait_for
from veil.app import Application

expect = playwright.expect
THEMES = ("light", "dark", "contrast-light", "contrast-dark")
# One of each, also those that only addons by others use. The page has no text of its own in this place.
SHOW = """() => { const main = document.querySelector('main'); main.innerHTML = `
  <h1>Controls</h1>
  <label>Tick <input type="checkbox" id="box" checked></label><label>Free <input type="checkbox" id="free"></label>
  <label>Round <input type="radio" name="r" id="radio" checked></label><label>Other <input type="radio" name="r" id="other"></label>
  <label>Switch <input type="checkbox" role="switch" id="switch" checked></label><label>Off <input type="checkbox" role="switch" id="off"></label>
  <label>Slide <input type="range" id="range" min="0" max="100" value="50"></label>
  <label>Count <input class="input" type="number" id="number" value="5"></label>
  <label>Pick <select id="select"><option>One</option><option>Two</option></select></label>
  <label>Day <input class="input" type="date" id="date" value="2026-01-02"></label><label>Time <input class="input" type="time" id="time"></label>
  <label>Find <input class="input" type="search" id="search" value="x"></label><label>File <input type="file" id="file"></label>
  <label>Colour <input type="color" id="colour" value="#ff0000"></label>
  <details id="details"><summary>More</summary><p>Inside</p></details>
  <progress id="progress" max="2" value="1"></progress><mark id="mark">marked</mark>
  <div id="scroll" tabindex="0" style="height: 6rem; width: 12rem; overflow: auto"><p style="height: 60rem; width: 60rem">long</p></div>`; }"""


def show(open_page: OpenPage, theme: str, **options: Any) -> Any:
    page = open_page("#/nothing", **options)
    expect(page.get_by_role("heading", name="There is nothing at this address")).to_be_visible()
    page.evaluate("theme => localStorage.setItem('veil.prefs', JSON.stringify({ theme }))", theme)
    page.reload()
    expect(page.get_by_role("heading", name="There is nothing at this address")).to_be_visible()
    page.evaluate(SHOW.replace(" style=", " data-style="))
    # A strict policy forbids styles inside the page, but not a script that sets them.
    page.evaluate(
        "document.querySelectorAll('[data-style]').forEach(item => { item.style.cssText = item.dataset.style; })"
    )
    return page


def colours(page: Any, place: str) -> dict[tuple[int, int, int], int]:
    """Return how often every colour is in the picture of an element."""
    picture = Image.open(io.BytesIO(page.locator(place).screenshot())).convert("RGB")
    return {colour: count for count, colour in picture.getcolors(1 << 20) or []}  # type: ignore[misc]


def token(page: Any, name: str) -> tuple[int, int, int]:
    value = page.evaluate(
        "name => { const box = document.createElement('i'); box.style.color = `var(${name})`; document.body.append(box);"
        " const { color } = getComputedStyle(box); box.remove(); return color.match(/[0-9]+/g).slice(0, 3).map(Number); }",
        name,
    )
    return (value[0], value[1], value[2])


def distance(page: Any, place: str, colour: tuple[int, ...]) -> int:
    """How much the colour at the corner of a control differs from another one."""
    channels = Image.open(io.BytesIO(page.locator(place).screenshot())).convert("RGB").split()
    return max(
        abs(int(str(part.getpixel((12, 12)))) - want) for part, want in zip(channels, colour, strict=True)
    )


@pytest.mark.parametrize("theme", THEMES)
def test_every_control_has_the_colours_of_the_theme(open_page: OpenPage, theme: str) -> None:
    page = show(open_page, theme)
    accent, line, on_accent = (token(page, name) for name in ("--accent", "--line-strong", "--on-accent"))
    for place in ("#box", "#radio", "#switch", "#range", "#progress"):
        assert accent in colours(page, place), place
    for place in ("#free", "#other", "#off", "#range"):
        assert line in colours(page, place), place
    for place in ("#box", "#radio", "#switch"):
        assert on_accent in colours(page, place), place
    # A choice is round and a box is not. The corner of what is visible, 10 pixels in, tells them apart.
    # Two pixels further, because the letters of a computer can move both by a part of a pixel.
    corner = [distance(page, place, accent) for place in ("#box", "#radio")]
    assert corner[0] <= 2 and corner[1] > 20  # Mixing colours may round the other way.
    # The handle is in the middle, so both sides of the line can be seen.
    picture = Image.open(io.BytesIO(page.locator("#range").screenshot())).convert("RGB")
    middle = picture.height // 2
    assert picture.getpixel((picture.width // 4, middle)) == accent
    assert picture.getpixel((picture.width * 3 // 4, middle)) == line
    assert page.evaluate(
        "getComputedStyle(document.querySelector('#mark'), '::selection').backgroundColor"
    ) == (f"rgb({', '.join(map(str, accent))})")


def test_controls_are_large_enough_and_keep_their_meaning(open_page: OpenPage) -> None:
    page = show(open_page, "light")
    for place in ("#box", "#radio", "#range", "#number", "#select", "#date", "#time", "#search", "#file", "#colour", "#details summary"):  # fmt: skip
        box = page.locator(place).bounding_box()
        assert box["height"] >= 44, place
    page.get_by_role("checkbox", name="Tick").uncheck()
    page.get_by_role("radio", name="Other").check()
    page.get_by_role("switch", name="Off").check()
    page.get_by_role("slider", name="Slide").focus()
    page.keyboard.press("ArrowRight")
    assert page.locator("#range").input_value() == "51"
    page.get_by_role("spinbutton", name="Count").focus()
    page.keyboard.press("ArrowUp")
    assert page.locator("#number").input_value() == "6"
    page.get_by_role("combobox", name="Pick").select_option("Two")
    page.locator("#details summary").focus()
    page.keyboard.press("Enter")
    expect(page.get_by_text("Inside")).to_be_visible()


def test_a_slider_ends_where_its_line_ends(open_page: OpenPage) -> None:
    page = show(open_page, "dark")
    accent, line = token(page, "--accent"), token(page, "--line-strong")
    for value, there, gone in (("0", line, None), ("100", accent, line)):
        page.locator("#range").fill(value)
        picture = Image.open(io.BytesIO(page.locator("#range").screenshot())).convert("RGB")
        row = [picture.getpixel((x, picture.height // 2)) for x in range(picture.width)]
        assert row[picture.width // 2] == there
        assert gone not in row


def test_forced_colours_still_show_what_is_on(open_page: OpenPage) -> None:
    page = show(open_page, "light", forced_colors="active")
    for on, off in (("#box", "#free"), ("#radio", "#other"), ("#switch", "#off")):
        assert max(colours(page, on), key=lambda c: sum(c)) is not None
        assert set(colours(page, on)) != set(colours(page, off)), on
        assert len(colours(page, off)) > 1, off


def test_a_number_has_buttons_for_less_and_more(open_page: OpenPage, filled: Application) -> None:
    page = open_page("#/compressor")
    expect(page.get_by_role("heading", name="Compressor", exact=True)).to_be_visible()
    page.evaluate(
        """async () => { const { textField } = await import('/kit/form.js');
          const { input, element } = textField({ label: 'Pieces', type: 'number', steps: true, min: 1, max: 3, value: 2 });
          window.heard = 0; input.addEventListener('input', () => { window.heard += 1; }); document.querySelector('main').append(element); }"""
    )
    field = page.get_by_role("spinbutton", name="Pieces")
    places = (
        "item => [...item.parentElement.children].map(part => Math.round(part.getBoundingClientRect().y))"
    )
    assert len(set(field.evaluate(places))) == 1, "The buttons stand beside the number."
    for name, value in (("More", "3"), ("More", "3"), ("Less", "2"), ("Less", "1"), ("Less", "1")):
        page.get_by_role("button", name=f"{name}: Pieces").click()
        assert field.input_value() == value
    wait_for(lambda: page.evaluate("window.heard") == 5)


def test_a_gamepad_goes_through_a_list_of_choices(open_page: OpenPage) -> None:
    page = show(open_page, "light")
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    expect(page.get_by_role("heading", name="There is nothing at this address")).to_be_visible()
    page.evaluate(SHOW.replace(" style=", " data-style="))
    page.evaluate(
        "document.querySelector('#select').addEventListener('change', () => { window.told = true; })"
    )
    pad = Pad(page)
    page.locator("#select").focus()
    pad.press("RIGHT")
    assert page.locator("#select").input_value() == "Two"
    assert page.evaluate("window.told") is True
    pad.press("A")
    assert page.locator("#select").input_value() == "One"
    pad.press("DOWN")
    assert page.evaluate("document.activeElement.id") != "select"


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_a_mouse_gets_a_scrollbar_of_the_theme(chromium: Any, browser: Browser, theme: str) -> None:
    """The usual test browser hides scrollbars, so this needs one of its own."""
    other = chromium.browser_type.launch(ignore_default_args=["--hide-scrollbars"])
    try:
        page = other.new_page(viewport={"width": 900, "height": 700})
        name, _, value = browser.cookie.partition("=")
        address = f"http://127.0.0.1:{browser.port}/"
        page.context.add_cookies([{"name": name, "value": value, "url": address}])
        page.goto(address + "#/nothing")
        page.evaluate("theme => localStorage.setItem('veil.prefs', JSON.stringify({ theme }))", theme)
        page.reload()
        expect(page.get_by_role("heading", name="There is nothing at this address")).to_be_visible()
        page.evaluate(
            """() => { const box = document.createElement('div'); box.id = 'scroll'; box.innerHTML = '<p>long</p>'; document.querySelector('main').prepend(box);
              Object.assign(box.style, { height: '200px', width: '200px', overflow: 'auto' }); Object.assign(box.firstChild.style, { height: '900px', width: '900px' }); }"""
        )
        room = page.evaluate("() => { const box = document.querySelector('#scroll'); return box.offsetWidth - box.clientWidth; }")  # fmt: skip
        assert 12 <= room <= 16
        assert token(page, "--line-strong") in colours(page, "#scroll")
        box = page.locator("#scroll").bounding_box()
        page.mouse.move(box["x"] + 193, box["y"] + 20)
        wait_for(lambda: token(page, "--text-soft") in colours(page, "#scroll"))
    finally:
        other.close()


@pytest.mark.parametrize("width", [320, 390, 683, 1280])
@pytest.mark.parametrize("theme", ["light", "contrast-dark"])
def test_plain_controls_stand_in_order(open_page: OpenPage, theme: str, width: int) -> None:
    """Somebody who writes an addon begins with a label and a control in it, without any class."""
    page = show(open_page, theme, viewport={"width": width, "height": 900})
    problems = [
        text for text in page.evaluate(CHECK_DESIGN) if not text.startswith("on top of each other: long")
    ]
    assert problems == []
    boxes = page.evaluate("""() => Object.fromEntries([...document.querySelectorAll('main label')].map(label => {
      const range = document.createRange(); range.selectNodeContents(label.firstChild); const text = range.getBoundingClientRect(); const control = label.lastElementChild.getBoundingClientRect(); const all = label.getBoundingClientRect();
      return [label.firstChild.textContent.trim(), { text: [text.left, text.top, text.right, text.bottom], control: [control.left, control.top, control.right, control.bottom], all: [all.left, all.top, all.right, all.bottom] }]; }))""")
    for name in ("Slide", "Count", "Pick", "Day", "Time", "Find", "File", "Colour"):
        found = boxes[name]
        assert found["text"][3] <= found["control"][1] + 1, f"the name of {name} is above it"
        assert abs(found["text"][0] - found["control"][0]) <= 1, f"{name} begins below its name"
        assert found["control"][2] <= width, name
    # No two of them share a line, and none covers the next one.
    order = [found["all"] for found in boxes.values()]
    assert all(one[3] <= two[1] + 0.5 for one, two in itertools.pairwise(order))


def test_round_choices_are_round(open_page: OpenPage) -> None:
    page = show(open_page, "light")
    for place in ("#radio", "#other"):
        page.locator(place).focus()
        for part in ("", "::before", "::after"):
            round_, width, height = page.evaluate(
                "([place, part]) => { const style = getComputedStyle(document.querySelector(place), part || null); return [parseFloat(style.borderTopLeftRadius), parseFloat(style.width), parseFloat(style.height)]; }",
                [place, part],
            )
            assert width == height and round_ >= width / 2, f"{place}{part}"
