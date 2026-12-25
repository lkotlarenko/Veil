# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Guide in a real browser: tools with their tips, things to do, buttons and keys."""

from __future__ import annotations

import re
from typing import Any

import pytest

from tests.browser import (  # type: ignore[attr-defined]
    CHECK_DESIGN,
    FAKE_PAD,
    OpenPage,
    Pad,
    playwright,
)
from veil.app import ADDONS, Application

expect = playwright.expect
DESKTOP = {"viewport": {"width": 1280, "height": 800}}
PHONE = {"viewport": {"width": 320, "height": 640}, "has_touch": True, "is_mobile": True}
PLACES = ["", "start", "phone", "together", "gamepad", "keyboard", "privacy"]


@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_every_page_is_easy_to_read(open_page: OpenPage, size: dict[str, Any], theme: str) -> None:
    page = open_page("#/guide", color_scheme=theme, **size)
    for place in PLACES:
        page.goto(page.url.split("#")[0] + f"#/guide/{place}")
        expect(page.locator(".gd h1")).to_be_visible()
        page.locator("details").evaluate_all("all => all.forEach(item => { item.open = true; })")
        assert page.evaluate(CHECK_DESIGN) == [], place
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), place


def test_every_tool_is_explained(open_page: OpenPage, veil: Application) -> None:
    veil.addons.switch("math", False)
    page = open_page("#/guide", **DESKTOP)
    cards = page.locator("[data-tool]")
    expect(cards).to_have_count(len(ADDONS) - 1)  # All but itself.
    for addon in ADDONS:
        if addon.id != "guide":
            card = page.locator(f'[data-tool="{addon.id}"]')
            expect(card).to_contain_text(addon.description)
            assert addon.tips and card.locator("li").count() == len(addon.tips)
    math = page.locator('[data-tool="math"]')
    expect(math).to_contain_text("Switched off")
    math.get_by_role("link", name="Switch on: Math").click()
    expect(page).to_have_url(re.compile("#/settings/addons/built-in-addons/math"))
    page.go_back()
    page.get_by_label("What do you want to do?").fill("subtitles lines nothing")
    expect(page.get_by_text("No tool fits")).to_be_visible()
    page.get_by_label("What do you want to do?").fill("receipts")
    expect(cards).to_have_count(1)
    page.get_by_role("link", name="Open tool: Scan").click()
    expect(page).to_have_url(re.compile("#/scan$"))


def test_every_link_leads_somewhere(open_page: OpenPage) -> None:
    page = open_page("#/guide", **DESKTOP)
    start = page.url.split("#")[0]
    found = set()
    for place in PLACES:
        page.goto(f"{start}#/guide/{place}")
        expect(page.locator(".gd h1")).to_be_visible()
        found |= set(
            page.locator('.gd a[href^="#/settings/"]').evaluate_all(
                "all => all.map(item => item.getAttribute('href'))"
            )
        )
    known = set(page.evaluate("""async () => {
      const { SECTIONS, slug } = await import('/shell/settings-map.js');
      return SECTIONS.flatMap(({ id, cards }) => [id, ...cards.flatMap(({ title, options = [] }) => [`${id}/${slug(title)}`, ...options.map(option => `${id}/${slug(title)}/${slug(option)}`)])]);
    }"""))  # fmt: skip
    assert len(found) > 10
    assert {href.removeprefix("#/settings/") for href in found} <= known


def test_steps_are_ticked_off_and_remembered(open_page: OpenPage) -> None:
    page = open_page("#/guide/phone", **PHONE)
    expect(page.locator(".gd [role=status]")).to_have_text("0 of 5 done")
    page.get_by_role("button", name="Done: Scan the code").click()
    expect(page.locator(".gd [role=status]")).to_have_text("1 of 5 done")
    page.reload()
    expect(page.get_by_role("button", name="Done: Scan the code")).to_have_attribute("aria-pressed", "true")
    page.get_by_role("button", name="Back").click()
    expect(page.get_by_role("link", name="Connect a phone")).to_contain_text("1 of 5 done")
    page.evaluate("localStorage.setItem('veil.guide.done', '{\"broken\": 1}')")
    page.goto(page.url.split("#")[0] + "#/guide/start")
    page.reload()
    expect(page.locator(".gd [role=status]")).to_have_text("0 of 7 done")


def test_the_buttons_are_the_own_ones(open_page: OpenPage) -> None:
    page = open_page("#/guide", **DESKTOP)
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    expect(page.locator(".gd h1")).to_be_visible()
    pad = Pad(page)
    pad.go_to("Gamepad")
    pad.press("A")
    expect(page).to_have_url(re.compile("#/guide/gamepad$"))
    row = page.locator(".gd li").filter(has_text=re.compile("^Search"))
    expect(row.get_by_role("img")).to_have_accessible_name("Y")
    page.evaluate("""async () => {
      const { setPrefs } = await import('/kit/prefs.js');
      const { padSettings, assign } = await import('/input/pad.js');
      const now = padSettings(null);
      setPrefs({ pad: { ...now, glyphs: 'playstation', cursor: 'off', buttons: assign(now.buttons, 'search', 5) } });
    }""")
    expect(row.get_by_role("img")).to_have_accessible_name("R1")
    expect(page.get_by_text("The pointer is switched off")).to_be_visible()
    pad.press("B")
    expect(page).to_have_url(re.compile("#/guide/?$"))


def test_tools_that_are_off_are_named_where_they_are_needed(open_page: OpenPage, veil: Application) -> None:
    veil.addons.switch("scan", False)
    page = open_page("#/guide/together", **PHONE)
    paper = page.locator('[data-flow="paper"]')
    expect(paper.get_by_role("link", name="Switch on Scan")).to_be_visible()
    paper.get_by_role("link", name="Open Cards").click()
    expect(page).to_have_url(re.compile("#/cards$"))


def test_the_flows_only_name_tools_that_exist(open_page: OpenPage) -> None:
    page = open_page("#/guide", **DESKTOP)
    tools = page.evaluate(
        "import('/addons/guide/content.js').then(all => all.FLOWS.flatMap(flow => flow.parts.map(part => part.tool)))"
    )
    assert set(tools) <= {addon.id for addon in ADDONS}


def test_the_search_finds_the_guide(open_page: OpenPage) -> None:
    page = open_page("#/guide", **DESKTOP)
    expect(page.locator(".gd h1")).to_be_visible()
    page.keyboard.press("Control+k")
    page.keyboard.type("cheat sheet cursor")
    expect(page.get_by_text("What the gamepad does")).to_be_visible()
    page.keyboard.press("Enter")
    expect(page).to_have_url(re.compile("#/guide/gamepad$"))


def test_only_a_gamepad(open_page: OpenPage) -> None:
    page = open_page("#/guide", **DESKTOP)
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    pad = Pad(page)
    expect(page.get_by_role("link", name="Connect a phone")).to_be_visible()
    pad.press("DOWN")
    pad.go_to("Connect a phone", ways=("RIGHT",))
    pad.press("A")
    expect(page.locator(".gd [role=status]")).to_have_text("0 of 5 done")
    pad.walk_to("Done: Scan the code")
    pad.press("A")
    expect(page.locator(".gd [role=status]")).to_have_text("1 of 5 done")
    pad.press("B")
    expect(page.get_by_role("link", name="Connect a phone")).to_contain_text("1 of 5 done")
    pad.go_to("Open tool: Meds", ways=("DOWN",))
    pad.press("A")
    expect(page).to_have_url(re.compile("#/meds$"))
