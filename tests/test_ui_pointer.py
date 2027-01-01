# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The pointer of a gamepad, and choosing what its buttons do, in a real browser."""

from __future__ import annotations

from typing import Any

import pytest

from tests.browser import (  # type: ignore[attr-defined]
    CHECK_DESIGN,
    FAKE_PAD,
    TWO_FRAMES,
    OpenPage,
    Pad,
    playwright,
)
from tests.community import Repository, allow, install, manifest
from tests.helpers import FakeWeb, wait_for
from veil.app import Application

expect = playwright.expect
POINTER = ".pad-pointer:popover-open"
JOBS = "#/settings/gamepad"
SMALL = {"viewport": {"width": 320, "height": 640}, "has_touch": True, "is_mobile": True}
ZOOMED = {"viewport": {"width": 683, "height": 384}, "device_scale_factor": 2}


def with_pad(open_page: OpenPage, path: str = "", ready: str = ".addon-card", **options: Any) -> tuple[Any, Pad]:  # fmt: skip
    page = open_page(path, **options)
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    expect(page.locator(ready).first).to_be_visible()
    page.evaluate("() => { window.stayed = true; }")
    return page, Pad(page)


def saved(page: Any) -> Any:
    return page.evaluate("() => JSON.parse(localStorage.getItem('veil.prefs') || '{}').pad")


# --- The pointer ---


def test_it_comes_moves_clicks_and_goes(open_page: OpenPage) -> None:
    page, pad = with_pad(open_page)
    expect(page.locator(POINTER)).to_have_count(0)
    pad.stick(right=(1, 0))
    pad.stick()
    expect(page.locator(POINTER)).to_have_count(0)
    pad.press("SELECT")
    expect(page.locator(POINTER)).to_have_count(1)
    expect(page.locator(".prompts")).to_contain_text("Hide the pointer")
    pad.point_at(page.get_by_role("link", name="Drop").first)
    expect(page.locator(".pad-pointer.over")).to_have_count(1)
    pad.press("A")
    expect(page.get_by_role("heading", name="Drop", exact=True)).to_be_visible()
    pad.press("SELECT")
    expect(page.locator(POINTER)).to_have_count(0)
    assert page.evaluate("window.stayed"), "the page was never loaded again"


def test_nothing_is_read_while_nobody_sees_the_page(open_page: OpenPage) -> None:
    page, pad = with_pad(open_page)
    pad.press("SELECT")
    expect(page.locator(POINTER)).to_have_count(1)
    page.evaluate("""() => {
      window.asked = 0;
      const read = navigator.getGamepads;
      navigator.getGamepads = () => { window.asked += 1; return read(); };
      Object.defineProperty(document, 'hidden', { get: () => window.away, configurable: true });
      window.away = true;
    }""")
    page.evaluate(TWO_FRAMES)
    expect(page.locator(POINTER)).to_have_count(0)
    before = page.evaluate("window.asked")
    for _ in range(5):
        page.evaluate(TWO_FRAMES)
    assert page.evaluate("window.asked") == before
    page.evaluate("() => { window.away = false; document.dispatchEvent(new Event('visibilitychange')); }")
    page.evaluate(TWO_FRAMES)
    pad.press("SELECT")
    expect(page.locator(POINTER)).to_have_count(1)


def test_a_button_that_was_held_before_does_nothing(open_page: OpenPage) -> None:
    page = open_page("")
    held = "() => { testPad.buttons[8] = { pressed: true, value: 1 }; }"
    page.context.add_init_script(f"{FAKE_PAD}; ({held})()")
    page.reload()
    expect(page.locator(".addon-card").first).to_be_visible()
    for _ in range(3):
        page.evaluate(TWO_FRAMES)
    expect(page.locator(POINTER)).to_have_count(0)
    Pad(page).press("SELECT", "SELECT")  # The first one lets go of it.
    expect(page.locator(POINTER)).to_have_count(1)


def test_it_leaves_buttons_alone_that_are_switched_off(open_page: OpenPage) -> None:
    page, pad = with_pad(open_page)
    page.get_by_role("button", name="Arrange", exact=True).click()
    off = page.get_by_role("button", name="Up: Gallery")
    expect(off).to_be_disabled()
    off.evaluate("button => button.addEventListener('click', () => { window.reached = true; })")
    pad.press("SELECT")
    pad.point_at(off)
    pad.press("A")
    page.wait_for_timeout(200)
    assert page.evaluate("window.reached") is None
    pad.point_at(page.get_by_role("button", name="Down: Gallery"))
    pad.press("A")
    expect(page.locator(".arranging li").nth(1)).to_contain_text("Gallery")


@pytest.mark.parametrize("way", ["direction", "mouse", "key", "touch"])
def test_everything_else_takes_over(open_page: OpenPage, way: str) -> None:
    page, pad = with_pad(open_page, has_touch=way == "touch")
    pad.press("SELECT")
    expect(page.locator(POINTER)).to_have_count(1)
    if way == "direction":
        pad.press("DOWN")
    elif way == "mouse":
        page.mouse.move(200, 200)
        page.mouse.move(230, 220)
    elif way == "key":
        page.keyboard.press("ArrowDown")
    else:
        page.touchscreen.tap(5, 5)
    expect(page.locator(POINTER)).to_have_count(0)


def test_it_stays_inside_the_window_and_is_faster_with_a_larger_push(open_page: OpenPage) -> None:
    page, pad = with_pad(open_page)
    pad.press("SELECT")
    at = "() => [...document.querySelector('.pad-pointer').style.translate.split(' '), '0'].slice(0, 2).map(parseFloat)"
    far = {}
    for push in (0.2, 0.5, 1.0):
        pad.point_at(page.locator(".addon-card").first)
        before = page.evaluate(at)[0]
        pad.stick(right=(push, 0))
        page.wait_for_timeout(200)
        pad.stick()
        far[push] = page.evaluate(at)[0] - before
    assert far[0.2] == 0, "a stick that rests"
    assert 0 < far[0.5] < far[1.0] / 3
    for way, corner in (((-1, -1), "low"), ((1, 1), "high")):
        pad.stick(right=way)
        page.wait_for_timeout(1500)
        pad.stick()
        x, y = page.evaluate(at)
        width, height = page.evaluate("() => [innerWidth - 1, innerHeight - 1]")
        assert (x, y) == ((0, 0) if corner == "low" else (width, height))


def test_it_scrolls_what_lies_below_it(open_page: OpenPage) -> None:
    page, pad = with_pad(open_page, JOBS, ".pad-picture", viewport={"width": 1000, "height": 500})
    pad.press("SELECT")
    pad.stick(left=(0, 1))
    page.wait_for_function("() => scrollY > 100")
    pad.stick()
    page.wait_for_timeout(100)  # Until the next look at the stick.
    down = page.evaluate("scrollY")
    expect(page.locator(POINTER)).to_have_count(1)
    page.wait_for_timeout(200)
    assert page.evaluate("scrollY") == down, "it stops with the stick"
    pad.stick(left=(0, -1))
    page.wait_for_function("down => scrollY < down", arg=down)
    pad.stick()


def test_a_slider_is_dragged(open_page: OpenPage) -> None:
    page, pad = with_pad(open_page, JOBS, ".pad-picture")
    slider = page.get_by_role("slider", name="Scroll speed")
    slider.scroll_into_view_if_needed()
    pad.press("SELECT")
    pad.point_at(slider)
    pad.hold("A")
    pad.point_at(slider, (0.9, 0.5))
    assert 85 <= int(slider.input_value()) <= 95
    pad.hold("A", down=False)
    pad.point_at(slider, (0.1, 0.5))
    assert 85 <= int(slider.input_value()) <= 95, "it was let go"
    assert 85 <= saved(page)["scroll"] <= 95


def test_what_was_held_hears_that_the_pointer_is_gone(open_page: OpenPage) -> None:
    page, pad = with_pad(open_page)
    card = page.get_by_role("link", name="Drop").first
    card.evaluate("""card => {
      window.heard = [];
      card.addEventListener('pointerdown', event => card.setPointerCapture(event.pointerId));
      for (const kind of ['pointercancel', 'lostpointercapture', 'pointerup', 'click']) card.addEventListener(kind, () => heard.push(kind));
    }""")
    pad.press("SELECT")
    pad.point_at(card)
    page.evaluate("() => { testPad.buttons[0] = { pressed: true, value: 1 }; }")
    page.evaluate(TWO_FRAMES)
    pad.press("SELECT")
    expect(page.locator(POINTER)).to_have_count(0)
    assert page.evaluate("heard") == ["pointercancel", "lostpointercapture"]


BAR_ROWS = "ol.order[aria-label='Tools in the bar'] li"


def test_things_are_dragged_to_another_place(open_page: OpenPage, veil: Application) -> None:
    page, pad = with_pad(open_page, "#/settings/bar", BAR_ROWS)
    rows = page.locator(BAR_ROWS)
    names = rows.locator(".grow").all_inner_texts()
    rows.first.scroll_into_view_if_needed()
    pad.press("SELECT")
    pad.point_at(rows.nth(0), (0.3, 0.5))
    pad.hold("A")
    pad.point_at(rows.nth(1), (0.3, 0.5))
    pad.hold("A", down=False)
    wait_for(lambda: rows.locator(".grow").all_inner_texts()[:2] == names[1::-1])
    # Without letting go over something, nothing happens.
    pad.point_at(rows.nth(0), (0.3, 0.5))
    pad.hold("A")
    pad.point_at(rows.nth(1), (0.3, 0.5))
    pad.press("DOWN")
    pad.hold("A", down=False)
    assert rows.locator(".grow").all_inner_texts()[:2] == names[1::-1]
    expect(page.locator(".drop-here")).to_have_count(0)


def test_a_line_is_drawn_with_it(open_page: OpenPage) -> None:
    page, pad = with_pad(open_page, "#/kana/learn/h-ka", "main h1")
    page.get_by_role("button", name="Try it").click()
    board = page.locator(".kn-board")
    board.scroll_into_view_if_needed()
    pad.press("SELECT")
    pad.point_at(board, (0.65, 0.15))
    pad.hold("RT")
    pad.point_at(board, (0.3, 0.45))
    assert len(page.locator(".kn-ink").get_attribute("points").split()) > 3
    pad.hold("RT", down=False)
    expect(page.locator(".kn-ink")).to_have_attribute("points", "")


def test_the_button_for_more_does_what_a_right_click_does(open_page: OpenPage, veil: Application) -> None:
    page, pad = with_pad(open_page, "#/gallery", ".tile")
    page.evaluate(
        "() => { window.clicks = []; addEventListener('contextmenu', event => clicks.push([event.button, event.defaultPrevented])); }"
    )
    pad.press("SELECT")
    pad.point_at(page.locator(".tile").first)
    pad.press("X")
    assert page.evaluate("clicks") == [[2, True]]


def test_it_types_and_chooses(open_page: OpenPage) -> None:
    page, pad = with_pad(open_page, "#/gallery", ".tile")
    field = page.get_by_role("searchbox")
    pad.press("SELECT")
    pad.point_at(field)
    pad.press("A")
    expect(page.locator(".keys")).to_be_visible()
    for letter in "be":
        pad.point_at(page.locator(f'.key[data-key="{letter}"]'))
        pad.press("A")
    expect(field).to_have_value("be")
    pad.press("L3")
    expect(page.locator(".keys")).to_have_count(0)
    pad.press("L3")
    expect(page.locator(".keys")).to_be_visible()


def test_a_dialog_is_closed_beside_it_and_is_never_above_the_pointer(open_page: OpenPage) -> None:
    page, pad = with_pad(open_page, JOBS, ".pad-picture")
    pad.press("SELECT")
    change = page.get_by_role("button", name="Change: Search")
    change.scroll_into_view_if_needed()
    pad.point_at(change)
    page.evaluate("() => { document.querySelector('.pad-jobs [data-job=menu] button').click(); }")
    dialog = page.get_by_role("dialog")
    expect(dialog).to_be_visible()
    order = "() => { const all = [...document.querySelectorAll(':popover-open, dialog[open]')]; return all.length; }"
    assert page.evaluate(order) >= 2
    expect(page.locator(POINTER)).to_have_count(1)
    page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)


def test_it_works_on_the_page_of_an_addon_by_others(open_page: OpenPage, veil: Application, web: FakeWeb) -> None:  # fmt: skip
    code = """export default host => ({ show: () => { let count = 0; const { h, button, fill } = host;
      const press = button({ label: 'Count', onClick: () => { count += 1; press.textContent = `Pressed ${count}`; } });
      fill(host.root, press, h('input', { type: 'range', class: 'range', value: 0, 'aria-label': 'Amount' })); } });"""
    Repository(web).offer(manifest(), page=code)
    allow(veil)
    install(veil)
    page, pad = with_pad(open_page, "#/x-hello", "iframe.open")
    inside = page.frame_locator("iframe")
    pad.press("SELECT")
    pad.point_at(inside.get_by_role("button", name="Count"))
    pad.press("A")
    expect(inside.get_by_role("button", name="Pressed 1")).to_be_visible()
    slider = inside.get_by_role("slider", name="Amount")
    pad.point_at(slider, (0.1, 0.5))
    pad.hold("A")
    pad.point_at(slider, (0.8, 0.5))
    pad.hold("A", down=False)
    wait_for(lambda: 70 <= int(slider.input_value()) <= 90)
    # It leaves the frame again and works outside.
    pad.point_at(page.locator(".rail").get_by_role("link", name="Home"))
    pad.press("A")
    expect(page.locator(".addon-card").first).to_be_visible()


# --- What the buttons do ---


def test_a_button_gets_another_job(open_page: OpenPage) -> None:
    page, pad = with_pad(open_page, JOBS, ".pad-picture")
    page.get_by_role("button", name="Change: Search").click()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_contain_text("Press the button")
    pad.press("HOME")
    expect(dialog).to_have_count(0)
    expect(page.get_by_role("button", name="Change: Search")).to_be_focused()
    assert saved(page)["buttons"]["search"] == 16
    page.goto(page.url.split("#")[0] + "#/gallery")
    expect(page.locator(".tile").first).to_be_visible()
    pad.press("Y")
    expect(page.get_by_role("dialog")).to_have_count(0)
    pad.press("HOME")
    expect(page.get_by_role("searchbox", name="Search in Veil")).to_be_visible()
    expect(page.locator(".prompts")).to_contain_text("Xbox")


def test_two_jobs_on_one_button_are_noticed_and_swapped(open_page: OpenPage) -> None:
    page, pad = with_pad(open_page, JOBS, ".pad-picture")
    page.get_by_role("button", name="Change: Select").click()
    dialog = page.get_by_role("dialog")
    pad.press("B")
    expect(dialog).to_contain_text("“B” already does “Back”.")
    expect(dialog.get_by_role("button", name="Swap them")).to_be_focused()
    assert saved(page) is None, "nothing changes before someone agrees"
    pad.press("A")
    expect(dialog).to_have_count(0)
    buttons = saved(page)["buttons"]
    assert (buttons["confirm"], buttons["back"]) == (1, 0)
    expect(page.locator(".pad-jobs [data-job=back] .pad-key")).to_have_attribute("aria-label", "A")
    # From now on B selects.
    page.get_by_role("button", name="Reset to defaults").focus()
    pad.press("B")
    assert saved(page) is None
    expect(page.get_by_text("have been reset")).to_be_visible()


def test_a_direction_cancels_and_is_never_taken(open_page: OpenPage) -> None:
    page, pad = with_pad(open_page, JOBS, ".pad-picture")
    page.get_by_role("button", name="Change: Back").click()
    pad.press("UP")
    expect(page.get_by_role("dialog")).to_have_count(0)
    assert saved(page) is None
    pad.press("DOWN")
    expect(page.get_by_role("button", name="Change: More, or save")).to_be_focused()


def test_whatever_is_chosen_every_job_keeps_its_own_button(open_page: OpenPage) -> None:
    page = open_page()
    problems = page.evaluate("""async () => {
      const { assign, conflictOf, JOBS, padSettings, USUAL } = await import('/input/pad.js');
      let seed = 7; const random = below => { seed = (seed * 48271) % 2147483647; return seed % below; };
      const names = Object.keys(JOBS); const problems = [];
      const check = (buttons, what) => { for (const name of names) {
        if (!Number.isInteger(buttons[name]) || buttons[name] < 0 || buttons[name] > 31 || (buttons[name] > 11 && buttons[name] < 16)) problems.push(`${what}: ${name} on ${buttons[name]}`);
        if (conflictOf(buttons, name, buttons[name])) problems.push(`${what}: ${name} shares`); } };
      let buttons = USUAL.buttons;
      for (let turn = 0; turn < 5000; turn += 1) { const job = names[random(names.length)]; const index = random(36) - 2; const next = assign(buttons, job, index);
        if (index >= 0 && index < 32 && !(index > 11 && index < 16) && next[job] !== index) problems.push(`${job} did not get ${index}`);
        buttons = next; check(buttons, turn); }
      const odd = [null, 7, 'x', [], {}, NaN, -1, 1e9, 0, 3, true, '2', { back: 0 }];
      for (let turn = 0; turn < 3000; turn += 1) { const given = {};
        for (const name of ['cursor', 'deadZone', 'speed', 'curve', 'scroll', 'invert', 'glyphs']) given[name] = odd[random(odd.length)];
        given.buttons = Object.fromEntries(names.map(name => [name, odd[random(odd.length)]]));
        const made = padSettings(random(9) ? given : odd[random(odd.length)]); check(made.buttons, `odd ${turn}`);
        if (![made.deadZone, made.speed, made.curve, made.scroll].every(value => value >= 0 && value <= 100) || made.deadZone > 60 || typeof made.invert !== 'boolean') problems.push(JSON.stringify(made)); }
      return problems.slice(0, 5);
    }""")
    assert problems == []


def test_the_buttons_can_be_tried_without_doing_anything(open_page: OpenPage) -> None:
    page, pad = with_pad(open_page, JOBS, ".pad-picture")
    start = page.get_by_role("button", name="Test the buttons")
    start.focus()
    pad.press("A")
    expect(start).to_have_attribute("aria-pressed", "true")
    for name in ("B", "RB", "START", "X", "DOWN"):
        pad.hold(name)
        expect(page.locator(".pad-part.on")).to_have_count(1)
        pad.hold(name, down=False)
    expect(page.locator(".pad-part.on")).to_have_count(0)
    pad.stick(left=(0.5, 0))
    expect(page.locator(".pad-zone.on")).to_have_count(1)
    expect(page.get_by_text("Left stick 0.50, 0.00")).to_be_visible()
    pad.stick()
    expect(start).to_be_focused()
    assert page.url.endswith(JOBS)
    expect(start).to_have_attribute("aria-pressed", "false", timeout=9000)
    pad.press("B")
    wait_for(lambda: not page.url.endswith(JOBS))


def test_everything_here_works_with_the_gamepad_alone(open_page: OpenPage) -> None:
    page, pad = with_pad(open_page, JOBS, ".pad-picture")
    pad.walk_to("Change: Next page")
    pad.press("A")
    expect(page.get_by_role("dialog")).to_be_visible()
    pad.press("HOME")
    assert saved(page)["buttons"]["nextTab"] == 16
    for name, key, value in (
        ("Also with the right stick", "cursor", "stick"),
        ("Invert scrolling", "invert", True),
        ("Nintendo", "glyphs", "nintendo"),
    ):
        pad.walk_to(name)
        pad.press("A")
        assert saved(page)[key] == value
    expect(page.locator(".prompts")).to_contain_text("B")
    expect(page.locator(POINTER)).to_have_count(0)
    pad.stick(right=(0.6, 0))
    expect(page.locator(POINTER)).to_have_count(1)
    pad.stick()
    pad.press("DOWN")
    pad.walk_to("Never")
    pad.press("A")
    assert saved(page)["cursor"] == "off"
    pad.press("SELECT")
    pad.stick(right=(0.6, 0))
    expect(page.locator(POINTER)).to_have_count(0)


def test_without_a_gamepad_nothing_runs(open_page: OpenPage) -> None:
    page = open_page(JOBS)
    page.context.add_init_script(
        "window.frames_ = 0; const real = requestAnimationFrame; window.requestAnimationFrame = run => { window.frames_ += 1; return real(run); };"
    )
    page.reload()
    expect(page.get_by_text("Connect a gamepad and press any button on it.")).to_be_visible()
    expect(page.get_by_role("button", name="Test the buttons")).to_be_disabled()
    page.wait_for_timeout(500)
    before = page.evaluate("frames_")
    page.wait_for_timeout(1000)
    assert page.evaluate("frames_") == before


@pytest.mark.parametrize("glyphs", ["xbox", "generic"])
@pytest.mark.parametrize("look", ["light", "dark", "contrast"])
@pytest.mark.parametrize("size", [{}, SMALL, ZOOMED], ids=["desktop", "small", "zoomed"])
def test_it_looks_right(open_page: OpenPage, size: dict[str, Any], look: str, glyphs: str) -> None:
    page = open_page(JOBS, color_scheme="light" if look == "light" else "dark", **size)
    page.evaluate(
        "([contrast, glyphs]) => localStorage.setItem('veil.prefs', JSON.stringify({ contrast, pad: { glyphs } }))",
        ["high" if look == "contrast" else "normal", glyphs],
    )
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    expect(page.locator(".pad-picture")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    assert page.evaluate("() => document.documentElement.scrollWidth <= innerWidth")
    page.get_by_role("button", name="Change: Search").click()
    Pad(page).press("B")
    expect(page.get_by_role("button", name="Swap them")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
