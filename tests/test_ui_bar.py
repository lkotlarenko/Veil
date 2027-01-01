# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The navigation bar in a real browser: what is in it, in which order, and that it always fits."""

from __future__ import annotations

from typing import Any

import pytest

from tests.browser import (  # type: ignore[attr-defined]
    CHECK_DESIGN,
    FAKE_PAD,
    OpenPage,
    Pad,
    playwright,
)
from tests.helpers import wait_for
from veil.app import ADDONS, Application

expect = playwright.expect
TOUCH = {"has_touch": True, "is_mobile": True}
IN_BAR = "() => [...document.querySelectorAll('.rail-tools .nav-item')].filter(item => item.checkVisibility()).map(item => item.dataset.place)"
# Every visible part of the bar: wide enough to touch, inside the window, with its whole name.
FITS = """() => { const rail = document.querySelector('.rail');
  const parts = [...rail.querySelectorAll('.nav-item')].filter(item => item.checkVisibility()); const problems = [];
  if (rail.scrollWidth > rail.clientWidth) problems.push('the bar can be scrolled');
  for (const part of parts) { const box = part.getBoundingClientRect(); const name = part.textContent;
    if (box.width < 43.9 || box.height < 43.9) problems.push(`${name} is small`);
    if (box.left < 0 || box.right > innerWidth + 0.5 || box.bottom > innerHeight + 0.5) problems.push(`${name} is outside`);
    if (part.scrollWidth > part.clientWidth + 1 || part.scrollHeight > part.clientHeight + 1) problems.push(`${name} is cut off`);
    const text = part.querySelector('span').getBoundingClientRect(); if (text.left < box.left - 0.5 || text.right > box.right + 0.5) problems.push(`${name} touches its neighbour`);
    const range = document.createRange(); range.selectNodeContents(part.querySelector('span')); const lines = new Set([...range.getClientRects()].map(line => Math.round(line.top))).size;
    if (lines > name.split(' ').length) problems.push(`${name} is broken inside a word`); }
  return problems; }"""


def shown(page: Any) -> list[str]:
    return list(page.evaluate(IN_BAR))


@pytest.mark.parametrize("busy", [False, True], ids=["quiet", "busy"])
@pytest.mark.parametrize(
    ("width", "size"), [(320, 100), (320, 150), (360, 100), (390, 130), (640, 100), (767, 100)]
)
def test_the_bar_of_a_phone_shows_what_fits(
    open_page: OpenPage, filled: Application, width: int, size: int, busy: bool
) -> None:
    if busy:
        filled.addons.addons["drop"].context.submit("save", {"files": [], "folder": "x"}, title="Tasks")
    page = open_page(viewport={"width": width, "height": 640}, **TOUCH)
    page.evaluate(f"localStorage.setItem('veil.prefs', JSON.stringify({{ textSize: {size} }}))")
    page.reload()
    bar = page.get_by_role("navigation", name="Main")
    expect(bar.get_by_role("button", name="More")).to_be_visible()
    expect(bar.get_by_role("link", name="Home")).to_be_visible()
    wait_for(lambda: page.evaluate(FITS) == [])
    order = list(filled.addons.addons)
    tools = shown(page)
    assert tools == order[: len(tools)], "the first ones, without a gap"
    # The letters of some computers are wider. Then one tool less fits, also before a task begins.
    wide = page.evaluate("document.querySelector('.rail [data-place=gallery] > span').scrollWidth") > 48
    least = {320: 3, 360: 3 if wide else 4, 390: 2, 640: 5, 767: 6}[width]
    assert len(tools) >= least - (3 if size == 150 else 0)
    # Everything else is one press away.
    bar.get_by_role("button", name="More").click()
    dialog = page.get_by_role("dialog", name="All tools")
    expect(dialog.get_by_role("link")).to_have_count(len(order) + 2)
    assert page.evaluate(CHECK_DESIGN) == []
    dialog.get_by_role("link", name="Media Downloader").click()
    expect(page.get_by_role("heading", name="Media Downloader")).to_be_visible()
    expect(dialog).to_be_hidden()
    expect(bar.get_by_role("button", name="More")).to_have_attribute("aria-current", "true")


@pytest.mark.parametrize("sidebar", ["names", "wide", "icons", "auto"])
def test_a_phone_has_the_whole_bar_with_every_choice(
    open_page: OpenPage, filled: Application, sidebar: str
) -> None:
    """The choice is about the side of large windows. It holds for all devices, so phones get it too."""
    filled.home.change({"sidebar": sidebar})
    page = open_page(viewport={"width": 390, "height": 740}, **TOUCH)
    expect(page.get_by_role("button", name="More")).to_be_visible()
    wait_for(lambda: page.evaluate(FITS) == [])
    assert page.evaluate("document.querySelector('.rail').getBoundingClientRect().width") == 390
    assert len(shown(page)) >= 2


@pytest.mark.parametrize("width", [320, 360, 390])
def test_no_tool_leaves_the_bar_when_a_task_begins(
    open_page: OpenPage, filled: Application, width: int
) -> None:
    page = open_page(viewport={"width": width, "height": 640}, **TOUCH)
    expect(page.get_by_role("button", name="More")).to_be_visible()
    before = shown(page)
    filled.addons.addons["drop"].context.submit("save", {"files": [], "folder": "x"}, title="Tasks")
    expect(page.locator(".rail").get_by_role("button", name="Tasks")).to_be_visible()
    page.evaluate("() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))")
    assert shown(page) == before
    assert page.evaluate(FITS) == []


def test_the_bar_is_right_from_its_first_moment(open_page: OpenPage) -> None:
    page = open_page("#/settings", viewport={"width": 390, "height": 740}, **TOUCH)
    page.add_init_script("""new MutationObserver((_, watcher) => { if (!document.querySelector('.rail')) return; watcher.disconnect();
      window.atFirst = [...document.querySelectorAll('.rail-tools .nav-item')].filter(item => !item.hidden).length; }).observe(document, { childList: true, subtree: true })""")
    page.reload()
    expect(page.get_by_role("button", name="More")).to_be_visible()
    assert 0 < page.evaluate("atFirst") == len(shown(page)) < 8


def test_the_bar_follows_the_window(open_page: OpenPage) -> None:
    page = open_page(viewport={"width": 740, "height": 360}, **TOUCH)
    expect(page.locator(".rail")).to_be_visible()
    wide = shown(page)
    page.set_viewport_size({"width": 340, "height": 740})
    wait_for(lambda: len(shown(page)) < len(wide))
    assert page.evaluate(FITS) == []
    page.set_viewport_size({"width": 1280, "height": 400})
    wait_for(lambda: len(shown(page)) == len([addon for addon in ADDONS if not addon.aside]))
    menu = page.get_by_role("navigation", name="Main")
    for name in ("Home", "Settings"):
        expect(menu.get_by_role("link", name=name)).to_be_in_viewport(ratio=0.99)
    menu.get_by_role("link", name="Media Downloader").scroll_into_view_if_needed()
    for name in ("Home", "Settings"):  # These never scroll away.
        expect(menu.get_by_role("link", name=name)).to_be_in_viewport(ratio=0.99)


def test_tools_leave_the_bar_and_stay_at_home(open_page: OpenPage, filled: Application) -> None:
    other = open_page()
    page = open_page()
    page.get_by_role("button", name="Arrange the bar").click()
    switch = page.get_by_role("switch", name="Show Math in the bar")
    expect(page.get_by_role("heading", name="Navigation bar")).to_be_in_viewport()
    switch.click()
    expect(switch).not_to_be_checked()
    expect(switch).to_be_focused()
    menu = page.get_by_role("navigation", name="Main")
    expect(menu.get_by_role("link", name="Math")).to_have_count(0)
    # Another device follows without a touch, and the tool still works.
    expect(other.get_by_role("navigation", name="Main").get_by_role("link", name="Math")).to_have_count(0)
    other.locator(".addon-card", has_text="Math").click()
    expect(other.get_by_role("heading", name="Math", exact=True)).to_be_visible()
    assert "math" in filled.addons.addons
    switch.click()
    expect(menu.get_by_role("link", name="Math")).to_have_count(1)
    assert page.evaluate(CHECK_DESIGN) == []


def test_an_own_order_by_buttons_keys_and_mouse(open_page: OpenPage, filled: Application) -> None:
    page = open_page("#/settings/bar")
    usual = [addon.id for addon in ADDONS if not addon.aside]
    wait_for(lambda: shown(page) == usual)
    down = page.get_by_role("button", name="Down: Gallery")
    down.click()
    wait_for(lambda: shown(page)[:2] == [usual[1], usual[0]])
    expect(page.get_by_role("button", name="Down: Gallery")).to_be_focused()
    page.keyboard.press("Enter")
    wait_for(lambda: shown(page)[:3] == [usual[1], usual[2], usual[0]])
    expect(page.get_by_role("button", name="Down: Gallery")).to_be_focused()
    rows = page.get_by_role("list", name="Tools in the bar").get_by_role("listitem")
    rows.nth(4).drag_to(rows.nth(0))
    wait_for(lambda: shown(page)[0] == usual[4])
    page.reload()
    wait_for(lambda: shown(page)[:4] == [usual[4], usual[1], usual[2], usual[0]])


def test_the_most_used_tools_come_first(open_page: OpenPage, filled: Application) -> None:
    page = open_page("#/settings/bar", viewport={"width": 360, "height": 740}, **TOUCH)
    page.get_by_role("button", name="Most used first").click()
    expect(page.get_by_role("button", name="Reset usage order")).to_be_visible()
    before = shown(page)
    page.evaluate("location.hash = '#/kana'")
    expect(page.get_by_role("heading", name="Kana", exact=True)).to_be_visible()
    wait_for(lambda: filled.navigation.public()["order"][0] == "kana")
    assert shown(page) == before, "nothing moves under a finger"
    page.get_by_role("navigation", name="Main").get_by_role("link", name="Home").click()
    wait_for(lambda: shown(page)[0] == "kana")
    page.evaluate("location.hash = '#/settings/bar'")
    page.get_by_role("button", name="Pin to the front: Math").click()
    wait_for(lambda: shown(page)[0] == "math")
    expect(page.get_by_role("button", name="Unpin from the front: Math")).to_be_focused()
    assert page.evaluate(CHECK_DESIGN) == []
    page.get_by_role("button", name="Reset usage order").click()
    page.get_by_role("button", name="Reset", exact=True).click()
    expect(page.get_by_text("Usage order reset.")).to_be_visible()
    assert filled.navigation.public()["order"][:2] == ["math", "gallery"]


def test_the_bar_is_arranged_with_a_gamepad(open_page: OpenPage, filled: Application) -> None:
    page = open_page("#/settings/bar")
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    expect(page.get_by_role("heading", name="Navigation bar")).to_be_visible()
    pad = Pad(page)
    pad.walk_to("Down: Gallery")
    pad.press("A", "A")
    wait_for(lambda: filled.navigation.public()["order"][2] == "gallery")
    pad.press("RB")  # Goes on from the settings to the homepage, and then along the new order.
    expect(page.get_by_role("heading", name="What would you like to do?")).to_be_visible()
    pad.press("RB")
    wait_for(lambda: page.url.endswith("#/booru"))


def test_more_works_with_a_gamepad(open_page: OpenPage) -> None:
    page = open_page(viewport={"width": 360, "height": 640})
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    expect(page.locator(".addon-card").first).to_be_visible()  # Until then, the page may move the focus.
    more = page.get_by_role("button", name="More")
    more.focus()
    pad = Pad(page)
    pad.press("A")
    dialog = page.get_by_role("dialog", name="All tools")
    expect(dialog).to_be_visible()
    pad.press("B")
    expect(dialog).to_be_hidden()
    expect(more).to_be_focused()
    pad.press("A")
    pad.go_to("Settings")
    pad.press("A")
    expect(page.get_by_role("heading", name="Settings")).to_be_visible()


def test_the_bar_by_name(open_page: OpenPage, filled: Application) -> None:
    page = open_page("#/settings/bar")
    page.get_by_role("group", name="Order").get_by_role("button", name="A to Z").click()
    wait_for(lambda: filled.navigation.public()["mode"] == "name")

    def names() -> list[str]:
        return list(page.locator(".rail-tools .nav-item").all_inner_texts())

    wait_for(lambda: len(names()) > 3 and names() == sorted(names(), key=str.lower))
    filled.navigation.change({"pinned": ["text"]})
    page.reload()
    wait_for(lambda: len(names()) > 3 and names()[0] == filled.addons.addons["text"].name)
    assert names()[1:] == sorted(names()[1:], key=str.lower)
    assert page.evaluate(CHECK_DESIGN) == []
    phone = open_page("", viewport={"width": 360, "height": 740}, **TOUCH)
    shown_there = phone.get_by_role("navigation", name="Main").get_by_role("link")
    expect(shown_there.nth(1)).to_be_visible()
    assert shown_there.nth(1).inner_text() == filled.addons.addons["text"].name and shown_there.count() <= 5


# --- A bar that hides, and its other places ---

ROOM = "() => { const box = document.querySelector('main').getBoundingClientRect(); return [Math.round(box.left), Math.round(innerWidth - box.right)]; }"


def hidden(page: Any) -> bool:
    return bool(page.evaluate("getComputedStyle(document.querySelector('.rail')).visibility === 'hidden'"))


@pytest.mark.parametrize("side", ["left", "right", "bottom"])
def test_a_hidden_bar_comes_back_at_the_edge_and_goes_again(
    open_page: OpenPage, filled: Application, side: str
) -> None:
    filled.home.change({"bar_hide": "auto", "bar_side": side})
    page = open_page("#/settings/general", viewport={"width": 1200, "height": 700})
    expect(page.get_by_role("heading", name="Settings", exact=True)).to_be_visible()
    wait_for(lambda: hidden(page))
    assert page.evaluate("document.querySelector('.shell').clientWidth") == page.evaluate("document.documentElement.clientWidth")  # fmt: skip
    edge = {"left": (1, 300), "right": (1198, 300), "bottom": (600, 699)}[side]
    page.mouse.move(600, 300)
    page.mouse.move(*edge)
    menu = page.get_by_role("navigation", name="Main")
    expect(menu).to_be_visible()
    page.mouse.move(600, 300)
    wait_for(lambda: hidden(page))
    page.mouse.move(*edge)
    menu.get_by_role("link", name="Home").click()
    expect(page.get_by_role("heading", name="What would you like to do?")).to_be_visible()
    wait_for(lambda: hidden(page))


def test_a_hidden_bar_by_keys_never_keeps_the_focus(open_page: OpenPage, filled: Application) -> None:
    filled.home.change({"bar_hide": "auto"})
    page = open_page("#/settings/general")
    expect(page.get_by_role("heading", name="Settings", exact=True)).to_be_focused()
    page.keyboard.press("Alt+KeyM")
    menu = page.get_by_role("navigation", name="Main")
    expect(menu.get_by_role("link", name="Settings")).to_be_focused()
    page.keyboard.press("Escape")
    wait_for(lambda: hidden(page))
    expect(page.get_by_role("heading", name="Settings", exact=True)).to_be_focused()
    assert page.url.endswith("#/settings/general"), "Escape only closed the bar"
    pill = page.get_by_role("button", name="Show the navigation")
    pill.focus()
    page.keyboard.press("Enter")
    expect(menu.get_by_role("link", name="Settings")).to_be_focused()
    for _ in range(4):  # Whoever goes on with the Tab key leaves it behind.
        page.keyboard.press("Tab")
    wait_for(lambda: hidden(page))
    assert not page.evaluate("document.querySelector('.rail').contains(document.activeElement)")


def test_the_menu_button_of_a_gamepad_shows_the_hidden_bar(open_page: OpenPage, filled: Application) -> None:
    filled.home.change({"bar_hide": "auto"})
    page = open_page()
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    expect(page.locator(".addon-card").first).to_be_visible()
    pad = Pad(page)
    pad.press("START")
    menu = page.get_by_role("navigation", name="Main")
    expect(menu.get_by_role("link", name="Home")).to_be_focused()
    pad.press("B")
    wait_for(lambda: hidden(page))
    pad.press("START")
    expect(menu).to_be_visible()
    pad.press("START")
    expect(page.get_by_role("heading", name="Settings", exact=True)).to_be_visible()


def test_a_hidden_bar_on_the_smallest_phone(open_page: OpenPage, filled: Application) -> None:
    filled.home.change({"bar_hide": "auto"})
    page = open_page(viewport={"width": 320, "height": 568}, **TOUCH)
    pill = page.get_by_role("button", name="Show the navigation")
    expect(pill).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    pill.tap()
    menu = page.get_by_role("navigation", name="Main")
    expect(menu.get_by_role("button", name="More")).to_be_visible()
    wait_for(lambda: page.evaluate(FITS) == [])
    page.touchscreen.tap(160, 200)
    wait_for(lambda: hidden(page))


def test_a_bar_at_the_bottom_or_at_the_right_of_a_large_window(
    open_page: OpenPage, filled: Application
) -> None:
    page = open_page("#/settings/bar", viewport={"width": 1100, "height": 700})
    page.get_by_role("group", name="Place").get_by_role("button", name="Bottom").click()
    wait_for(lambda: page.evaluate("document.querySelector('.rail').getBoundingClientRect().bottom") == 700)
    wait_for(lambda: page.evaluate(FITS) == [])
    assert len(shown(page)) > 5 and page.evaluate(ROOM)[0] == page.evaluate(ROOM)[1]
    before = len(shown(page))
    page.get_by_role("switch", name="Show names at the bottom").click()
    wait_for(lambda: len(shown(page)) >= before)
    wait_for(lambda: filled.home.public()["bar_names"] is False)
    expect(page.get_by_role("navigation", name="Main").get_by_role("link", name="Home")).to_have_attribute("title", "Home")  # fmt: skip
    page.get_by_role("group", name="Place").get_by_role("button", name="Right").click()
    wait_for(lambda: page.evaluate("document.querySelector('.rail').getBoundingClientRect().right") == 1100)
    assert page.evaluate(CHECK_DESIGN) == []
