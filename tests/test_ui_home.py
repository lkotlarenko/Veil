# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The homepage that people arrange for themselves."""

from __future__ import annotations

import re
from typing import Any

import pytest

from tests.browser import (  # type: ignore[attr-defined]
    CHECK_DESIGN,
    FAKE_PAD,
    OpenPage,
    Pad,
    SlowAnswer,
    playwright,
)
from tests.helpers import Browser, wait_for
from tests.looks import CHECK_STRUCTURE
from veil.app import Application

expect = playwright.expect
PHONE = {"viewport": {"width": 320, "height": 640}, "has_touch": True, "is_mobile": True}
ZOOMED = {"viewport": {"width": 640, "height": 400}}
WIDGETS = ["veil/network", "veil/tasks", "drop/meter", "cards/due"]
LOOKS: dict[str, dict[str, Any]] = {
    "grid": {"layout": "grid", "pattern": "dots", "greeting": "time", "sidebar": "wide"},
    "compact": {"layout": "compact", "pattern": "squares", "density": "cozy", "corners": "pill", "sidebar": "icons",
                "greeting": "own", "title": "W" * 60, "subtitle": "Evening\u00a0" * 17, "pinned": ["notes", "cards"]},
    "list": {"layout": "list", "pattern": "tint", "density": "compact", "corners": "sharp", "grouped": False, "sidebar": "auto"},
    "minimal": {"layout": "minimal", "pattern": "lines", "density": "balanced", "corners": "rounded", "greeting": "none", "sidebar": "names"},
}  # fmt: skip


def names(page: Any) -> list[str]:
    return list(page.locator(".addon-card .name").all_inner_texts())


@pytest.mark.parametrize("layout", LOOKS)
@pytest.mark.parametrize(("size", "scheme", "contrast"), [
    ({}, "light", "no-preference"), (PHONE, "dark", "no-preference"), (ZOOMED, "light", "more"), ({}, "dark", "more"),
])  # fmt: skip
def test_every_look_is_readable_and_easy_to_touch(
    open_page: OpenPage, filled: Application, layout: str, size: dict[str, Any], scheme: str, contrast: str
) -> None:
    filled.home.change({**LOOKS[layout], "widgets": WIDGETS})
    page = open_page("", color_scheme=scheme, contrast=contrast, **size)
    expect(page.locator(".glance")).to_have_count(4)
    assert page.evaluate(CHECK_DESIGN) == []
    assert page.evaluate(CHECK_STRUCTURE) == []
    page.evaluate("location.hash = '#/settings/home'")
    expect(page.get_by_role("switch", name="Files in Drop")).to_be_checked()
    assert page.evaluate(CHECK_DESIGN) == []
    assert page.evaluate(CHECK_STRUCTURE) == []


@pytest.mark.parametrize("layout", ["grid", "compact", "list", "minimal"])
def test_roomy_cards_and_the_largest_text_fit_on_the_smallest_phone(open_page: OpenPage, veil: Application, layout: str) -> None:  # fmt: skip
    """Descriptions have long words in Portuguese, which once pushed the cards out of the screen."""
    veil.home.change({"layout": layout, "density": "cozy"})
    page = open_page("", locale="pt-BR", viewport={"width": 320, "height": 640})
    page.evaluate("localStorage.setItem('veil.prefs', JSON.stringify({ guideSeen: true, textSize: 150 }))")
    page.reload()
    expect(page.locator(".addon-card").first).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth - innerWidth") <= 0
    assert page.evaluate(CHECK_DESIGN) == []


def test_the_background_never_costs_readability(open_page: OpenPage) -> None:
    """Measured for every theme, and for own colours that leave little room."""
    page = open_page("")
    worst = page.evaluate(
        """async () => {
          const { contrast, tintOf } = await import('/kit/theme.js');
          const { PRESETS } = await import('/kit/theme.js');
          const read = name => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
          const { setPrefs } = await import('/kit/prefs.js');
          const found = [];
          for (const theme of ['light', 'dark', ...Object.keys(PRESETS)]) {
            setPrefs({ theme });
            for (const text of ['--text', '--text-soft', '--accent', '--danger']) found.push([theme, text, contrast(read(text), read('--tint')), contrast(read(text), read('--surface'))]);
          }
          setPrefs({ theme: 'system' });
          for (const [surface, accent, text, needed] of [['#ffffff', '#000000', '#757575', 4.5], ['#000000', '#ffffff', '#949494', 7], ['#777777', '#ffffff', '#ffffff', 4.5]])
            found.push([surface, text, contrast(text, tintOf(surface, accent, [text], needed)), contrast(text, surface), needed]);
          return found.filter(([, , now, before, needed = 4.5]) => now < needed && now < before);
        }"""
    )
    assert worst == []


def test_it_is_arranged_right_here(open_page: OpenPage, filled: Application) -> None:
    page, phone = open_page(""), open_page("", **PHONE)
    expect(page.get_by_role("heading", name="Browse")).to_be_visible()
    button = page.get_by_role("button", name="Arrange", exact=True)
    button.click()
    expect(page.get_by_role("button", name="Done")).to_be_focused()
    page.get_by_role("button", name="Pin: Math").click()
    expect(page.get_by_role("heading", name="Pinned")).to_be_visible()
    assert names(page)[0] == "Math"
    expect(phone.get_by_role("heading", name="Pinned")).to_be_visible()  # Without a reload.
    page.get_by_role("switch", name="Group by category").click()
    expect(page.get_by_role("heading", name="Browse")).to_have_count(0)
    page.get_by_role("button", name="Up: Boards").click()
    expect(page.locator(".addon-card .name").nth(1)).to_have_text("Boards")
    expect(phone.locator(".addon-card .name").nth(1)).to_have_text("Boards")
    page.get_by_role("button", name="List", exact=True).click()
    expect(phone.locator(".home")).to_have_attribute("data-layout", "list")
    page.get_by_role("button", name="Done").click()
    expect(button).to_be_focused()
    expect(page.get_by_role("region", name="Arrange the homepage")).to_have_count(0)
    assert filled.home.public()["pinned"] == ["math"]
    assert filled.navigation.public()["order"][0] == "gallery", "the bar has its own order"


def test_quick_clicks_all_count(open_page: OpenPage, filled: Application) -> None:
    page = open_page("")
    page.get_by_role("button", name="Arrange", exact=True).click()
    expect(page.locator(".arranging")).to_be_visible()
    # Faster than any answer of Veil.
    page.evaluate(
        "for (let time = 0; time < 5; time += 1) document.querySelector('[aria-label=\"Down: Gallery\"]').click()"
    )
    expect(page.locator(".arranging li").nth(5)).to_contain_text("Gallery")
    page.wait_for_timeout(600)
    order = filled.home.public()["order"]
    assert names(page) and len(set(order)) == len(order)
    shown = page.locator(".arranging li .grow").all_inner_texts()
    info = {addon.name: addon.id for addon in filled.addons.addons.values()}
    assert [info[name] for name in shown] == order and order[5] == "gallery"


def test_settings_change_every_device(open_page: OpenPage, filled: Application) -> None:
    page, other = open_page("#/settings/home"), open_page("")
    page.get_by_role("group", name="Greeting").get_by_role("button", name="My own").click()
    page.get_by_role("textbox", name="Greeting text").fill("Hello, <b>sofa</b>")
    page.get_by_role("textbox", name="Subtitle").fill("What now?")
    page.get_by_role("button", name="Save").click()
    expect(other.get_by_role("heading", level=1)).to_have_text("Hello, <b>sofa</b>")
    expect(other.get_by_text("What now?")).to_be_visible()
    corner = "getComputedStyle(document.documentElement).getPropertyValue('--radius-3').trim()"
    before = other.evaluate(corner)
    page.evaluate("location.hash = '#/settings/appearance'")
    page.get_by_role("button", name="Rounded").click()
    expect(page.get_by_role("button", name="Rounded")).to_have_attribute("aria-pressed", "true")
    page.evaluate("location.hash = '#/settings/navigation'")
    wait_for(lambda: other.evaluate(corner) == "2rem")
    page.get_by_role("group", name="Sidebar").get_by_role("button", name="Compact icons only").click()
    expect(other.locator(".rail")).to_have_css("width", "72px")
    expect(other.get_by_role("link", name="Gallery").first).to_have_attribute("title", "Gallery")
    expect(other.get_by_role("button", name="Show or hide names")).to_be_hidden()
    other.reload()
    assert other.evaluate(corner) == "2rem", "also before the first answer"
    page.get_by_role("button", name="Reset the homepage").click()
    page.get_by_role("button", name="Reset", exact=True).click()
    expect(other.get_by_role("heading", level=1)).to_have_text("What would you like to do?")
    wait_for(lambda: other.evaluate(corner) == before)


def test_the_greeting_knows_the_time(open_page: OpenPage, filled: Application) -> None:
    filled.home.change({"greeting": "time"})
    page = open_page("")
    said = page.evaluate(
        "import('/shell/home.js').then(({ greetingOf }) => [0, 4, 5, 11, 12, 17, 18, 23].map(hour => greetingOf({ greeting: 'time' }, new Date(2026, 0, 1, hour))[0]))"
    )
    assert said == [*["Good night"] * 2, *["Good morning"] * 2, *["Good afternoon"] * 2, *["Good evening"] * 2]  # fmt: skip


def test_veil_begins_where_somebody_wants(open_page: OpenPage, filled: Application) -> None:
    page = open_page("#/settings/home")
    page.get_by_label("Start page").select_option("Notes")
    expect(page.get_by_label("Start page")).to_have_value("notes")
    fresh = open_page("")
    expect(fresh.get_by_role("heading", name="Notes", level=1)).to_be_visible()
    fresh.get_by_role("link", name="Home").first.click()
    expect(fresh.get_by_role("heading", name="What would you like to do?")).to_be_visible()
    assert open_page("#/math").url.endswith("#/math"), "an address always wins"
    filled.addons.switch("notes", False)
    expect(open_page("").get_by_role("heading", name="What would you like to do?")).to_be_visible()


def test_summaries_follow_what_happens(open_page: OpenPage, filled: Application, browser: Browser) -> None:
    filled.home.change({"widgets": ["cards/due", "notes/pinned"]})
    page = open_page("")
    due = page.get_by_role("link", name=re.compile("Cards that are due"))
    expect(due).to_contain_text("All done")
    deck = browser.post("/api/addons/cards/deck", {"name": "Words"}).json["id"]
    browser.post("/api/addons/cards/add", {"kind": 1, "deck": deck, "fields": ["one", "1"], "tags": []})
    expect(due).to_contain_text("1 card")
    note = browser.post("/api/addons/notes/save", {"title": "<i>Milk</i>", "body": "Two", "pinned": True}).json["note"]  # fmt: skip
    pinned = page.get_by_role("link", name=re.compile("Pinned text or note"))
    expect(pinned).to_contain_text("<i>Milk</i>")
    pinned.click()
    expect(page).to_have_url(re.compile(rf"#/notes/note/{note['id']}$"))


def test_an_old_summary_never_replaces_a_newer_one(
    open_page: OpenPage, filled: Application, browser: Browser
) -> None:
    filled.home.change({"widgets": ["cards/due"]})
    deck = browser.post("/api/addons/cards/deck", {"name": "Words"}).json["id"]
    page = open_page("#/math")
    slow = SlowAnswer(page, "**/api/home/glances")
    page.evaluate("location.hash = '#/'")
    slow.wait()
    browser.post("/api/addons/cards/add", {"kind": 1, "deck": deck, "fields": ["one", "1"], "tags": []})
    expect(page.locator(".glance")).to_contain_text("1 card")
    slow.arrive()
    expect(page.locator(".glance")).to_contain_text("1 card")


def test_nothing_is_asked_while_nothing_happens(open_page: OpenPage, filled: Application) -> None:
    page = open_page("")
    expect(page.get_by_role("heading", level=1)).to_be_visible()
    page.wait_for_timeout(500)
    asked: list[str] = []
    page.on("request", lambda request: asked.append(request.url))
    filled.events.publish("addon:cards", {})
    page.wait_for_timeout(400)
    assert asked == [], "no one wants a summary"
    filled.home.change({"widgets": WIDGETS})
    page.reload()
    expect(page.locator(".glance")).to_have_count(4)
    page.wait_for_timeout(500)
    asked.clear()
    page.wait_for_timeout(1500)
    assert asked == []


def test_everything_with_a_gamepad(open_page: OpenPage, filled: Application) -> None:
    filled.home.change({"widgets": ["drop/meter"]})
    page = open_page("")
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    expect(page.locator(".glance")).to_have_count(1)
    pad = Pad(page)
    pad.walk_to("Arrange")
    pad.press("A")
    expect(page.get_by_role("button", name="Done")).to_be_focused()
    pad.walk_to("Icons only")
    pad.press("A")
    expect(page.locator(".home")).to_have_attribute("data-layout", "minimal")
    pad.walk_to("Up: Drop")
    pad.press("A")
    expect(page.locator(".arranging li").nth(1)).to_contain_text("Drop")
    pad.walk_to("Done")
    pad.press("A")
    expect(page.get_by_role("region", name="Arrange the homepage")).to_have_count(0)
    page.locator(".glance").focus()
    pad.press("A")
    expect(page.get_by_role("heading", name="Drop", level=1)).to_be_visible()


def test_everything_with_the_keyboard(open_page: OpenPage, filled: Application) -> None:
    page = open_page("")
    button = page.get_by_role("button", name="Arrange", exact=True)
    button.focus()
    page.keyboard.press("Enter")
    page.get_by_role("button", name="Up: Boards").press("Enter")
    expect(page.locator(".arranging li").first).to_contain_text("Boards")
    page.get_by_role("button", name="Pin: Kana").press("Space")
    expect(page.get_by_role("heading", name="Pinned")).to_be_visible()
    assert re.search("Kana", page.evaluate("document.activeElement.getAttribute('aria-label')")), (
        "the focus stays"
    )


def test_favourite_tools_are_ready_before_somebody_opens_them(
    filled: Application, open_page: OpenPage
) -> None:
    page = open_page("#/settings/navigation")
    switch = page.get_by_role("switch", name="Preload my most used tools")
    switch.click()
    expect(page.get_by_text("Veil first has to learn")).to_be_visible()
    filled.own.statistics.opened("math")
    seen: list[str] = []
    page.on("request", lambda request: seen.append(request.url))
    with page.expect_request(lambda request: "/addons/math/index.js" in request.url):
        page.goto(page.url.split("#")[0])
    assert not any("/addons/cards/index.js" in url for url in seen)


def test_the_clock_and_the_week_hold_on_every_device(open_page: OpenPage, filled: Application) -> None:
    said = """Promise.all([import('/kit/i18n.js'), import('/kit/days.js')]).then(([{ LOCALE }]) =>
      [new Date(2026, 0, 1, 15, 5).toLocaleTimeString(LOCALE, { hour: 'numeric', minute: '2-digit' }), document.querySelector('[data-weekday]')?.textContent || ''])"""

    def clock(page: Any) -> str:
        """How the page writes times, or nothing while it loads once more."""
        try:
            return str(page.evaluate(said)[0])
        except playwright.Error:
            return ""

    page = open_page("#/settings/general")
    assert "PM" in page.evaluate(said)[0]
    page.get_by_role("group", name="Time format").get_by_role("button", name="24-hour").click()
    wait_for(lambda: filled.home.public()["clock"] == "h23")
    wait_for(lambda: clock(page) == "15:05")  # The page loads once more with the new choice.
    expect(page.get_by_role("button", name="24-hour")).to_have_attribute("aria-pressed", "true")
    page.get_by_role("group", name="First day of the week").get_by_role("button", name="Monday").click()
    wait_for(lambda: filled.home.public()["week"] == "monday")
    other = open_page("#/calendar")  # A new device loads once more, and then writes times the same way.
    wait_for(lambda: clock(other) == "15:05")
    expect(other.locator(".ca-names span").first).to_have_text("Mon")
    filled.home.change({"week": "sunday"})
    other.reload()
    expect(other.locator(".ca-names span").first).to_have_text("Sun")


def test_cards_without_descriptions_and_in_another_style(open_page: OpenPage, filled: Application) -> None:
    page = open_page("")
    card = page.locator(".addon-card").first
    expect(card).to_contain_text("View, sort and find")
    filled.home.change({"descriptions": False, "surfaces": "flat", "motion": "subtle"})
    page.reload()
    expect(page.locator(".addon-card").first).to_have_text("Gallery")
    html = page.locator("html")
    expect(html).to_have_attribute("data-surfaces", "flat")
    expect(html).to_have_attribute("data-motion", "subtle")
    expect(page.locator(".addon-card").first).to_have_css("box-shadow", "none")
    for surfaces in ("raised", "bordered", "flat"):
        filled.home.change({"surfaces": surfaces})
        page.reload()
        expect(html).to_have_attribute("data-surfaces", surfaces)
        assert page.evaluate(CHECK_DESIGN) == []


@pytest.mark.parametrize("width", [320, 1280])
def test_the_computer_on_the_homepage_is_only_measured_while_it_is_open(
    open_page: OpenPage, filled: Application, width: int
) -> None:
    filled.home.change({"widgets": ["veil/computer"]})
    page = open_page(viewport={"width": width, "height": 700})
    card = page.locator(".glance-computer")
    expect(card.locator(".glance-meter").first).to_contain_text("%", timeout=15_000)
    expect(card).to_contain_text("Free on the disk")
    assert page.evaluate(CHECK_DESIGN) == []
    page.evaluate("location.hash = '#/math'")
    expect(page.get_by_role("heading", name="Math", exact=True)).to_be_visible()
    page.wait_for_timeout(500)
    asked: list[str] = []
    page.on("request", lambda request: asked.append(request.url))
    page.wait_for_timeout(4500)
    assert [url for url in asked if "/api/" in url] == []


def test_a_random_picture_is_changed_opened_and_blurred(open_page: OpenPage, filled: Application) -> None:
    filled.home.change({"widgets": ["gallery/random"]})
    page = open_page("#/gallery")
    expect(page.locator(".tile").first).to_be_visible()
    page.evaluate("location.hash = '#/'")
    card = page.locator('[data-glance="gallery/random"]')
    expect(card.locator("img")).to_be_visible()
    page.evaluate("localStorage.setItem('veil.prefs', JSON.stringify({ blur: true }))")
    page.reload()
    expect(card.locator("img")).to_be_visible()
    wait_for(
        lambda: "blur" in page.evaluate("getComputedStyle(document.querySelector('.glance img')).filter")
    )
    asked: list[str] = []
    page.on("request", lambda request: asked.append(request.url))
    again = card.get_by_role("button", name="Show another one")
    again.click()
    wait_for(lambda: [url for url in asked if "only=gallery" in url])
    expect(again).to_be_focused()
    assert page.evaluate(CHECK_DESIGN) == []
    card.get_by_role("link").click()
    expect(page.get_by_role("dialog")).to_be_visible()
