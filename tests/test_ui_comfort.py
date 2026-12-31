# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The choices for people who see less, are bothered by motion or listen to the page."""

from __future__ import annotations

import re
from typing import Any

import pytest

from tests.browser import CHECK_DESIGN, FAKE_PAD, OpenPage, Pad, playwright  # type: ignore[attr-defined]
from tests.community import Repository, allow, install, manifest
from tests.helpers import FakeWeb, wait_for
from veil.app import Application

expect = playwright.expect
APPEARANCE = "#/settings/appearance"
STYLE = "name => getComputedStyle(document.documentElement).getPropertyValue(name)"


def choose(page: Any, group: str, name: str) -> None:
    page.get_by_role("group", name=group).get_by_role("button", name=name, exact=True).click()


def height(button: Any) -> float:
    """The page draws its choices again after each one, so for a moment there is no button to measure."""
    found: dict[str, float] = {}
    wait_for(lambda: found.update(button.bounding_box() or {}) or found)
    return found["height"]


def test_text_and_buttons_grow_together_and_stay_so(open_page: OpenPage) -> None:
    page = open_page(APPEARANCE)
    button = page.get_by_role("button", name="Make your own theme")
    expect(button).to_be_visible()
    before = height(button)
    choose(page, "Text and button size", "Largest")
    assert height(button) == pytest.approx(before * 1.5, abs=1)
    page.reload()
    expect(button).to_be_visible()
    assert height(button) == pytest.approx(before * 1.5, abs=1)
    choose(page, "Text and button size", "Normal")
    assert height(button) == before


@pytest.mark.parametrize("theme", ["Light", "Midnight", "Warm paper", "Forest"])
def test_high_contrast_makes_every_theme_stronger(open_page: OpenPage, theme: str) -> None:
    page = open_page(APPEARANCE)
    page.get_by_role("button", name=theme, exact=True).click()
    ratio = """async () => { const { contrast } = await import('/kit/theme.js'); const style = getComputedStyle(document.documentElement);
      const [soft, line, ground] = ['--text-soft', '--line-strong', '--surface'].map(name => style.getPropertyValue(name)); return [contrast(soft, ground), contrast(line, ground)]; }"""
    ground = page.evaluate(STYLE, "--surface")
    choose(page, "Contrast", "High")
    text, line = page.evaluate(ratio)
    assert text >= 7 and line >= 4.5
    assert page.evaluate("document.documentElement.dataset.theme") == ("dark" if theme in {"Midnight", "Forest"} else "light")  # fmt: skip
    assert page.evaluate(CHECK_DESIGN) == []
    choose(page, "Contrast", "Normal")
    assert page.evaluate(STYLE, "--surface") == ground


def test_the_wishes_of_the_device_count_until_somebody_chooses(open_page: OpenPage) -> None:
    page = open_page(APPEARANCE, contrast="more")
    html = page.locator("html")
    expect(html).to_have_attribute("data-focus", "strong")
    expect(html).to_have_attribute("data-motion", "less")
    assert page.evaluate(STYLE, "--quick") == "0ms"
    choose(page, "Contrast", "Normal")
    choose(page, "Animations", "Normal")
    expect(html).to_have_attribute("data-focus", "normal")
    expect(html).to_have_attribute("data-motion", "full")  # Veil has saved it.
    assert page.evaluate(STYLE, "--quick") == "140ms"
    choose(page, "Animations", "Match this device")
    page.emulate_media(reduced_motion="no-preference")
    expect(html).to_have_attribute("data-motion", "full")
    choose(page, "Animations", "Off")
    expect(html).to_have_attribute("data-motion", "less")


def test_everything_can_be_chosen_with_a_gamepad(open_page: OpenPage) -> None:
    page = open_page(APPEARANCE)
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    expect(page.get_by_role("heading", name="Accessibility")).to_be_visible()
    pad = Pad(page)
    pad.press("DOWN")
    page.get_by_role("group", name="Contrast").get_by_role("button", name="High").focus()
    pad.press("A")
    expect(page.locator("html")).to_have_attribute("data-focus", "strong")
    outline = page.evaluate("() => getComputedStyle(document.activeElement).outlineWidth")
    assert outline == "5px"


def test_messages_are_read_aloud_also_in_a_dialog(open_page: OpenPage) -> None:
    page = open_page("#/settings/security")
    speaker = page.locator("[aria-live=polite].toasts")
    expect(speaker).to_have_count(1)
    say = "async text => { (await import('/kit/dialog.js')).toast(text); }"
    page.evaluate(say, "First message")
    expect(speaker).to_have_text("First message")
    page.get_by_role("button", name="Change password").click()
    page.evaluate(say, "Second message")
    expect(page.locator("dialog[open] [aria-live=polite].toasts")).to_contain_text("Second message")
    page.keyboard.press("Escape")
    expect(page.locator("body > [aria-live=polite].toasts")).to_have_count(1)


@pytest.mark.parametrize("size", [(1280, 800), (360, 740), (320, 640)], ids=["desktop", "phone", "small"])
def test_a_message_never_covers_what_a_dialog_asks_for(open_page: OpenPage, size: tuple[int, int]) -> None:
    page = open_page("#/settings", viewport={"width": size[0], "height": size[1]})
    expect(page.get_by_role("heading", name="Settings", exact=True)).to_be_visible()
    page.evaluate(
        """async () => {
          const { openDialog, toast } = await import('/kit/dialog.js');
          const { button, h } = await import('/kit/dom.js');
          const lines = Array.from({ length: 40 }, (_, at) => h('p', {}, `Line ${at}`));
          const go = button({ label: 'Continue', kind: 'primary', onClick: () => { document.title = 'pressed'; } });
          openDialog({ title: 'A long one', content: [...lines, h('div', { class: 'dialog-actions' }, go)] });
          toast('A message with a button that stays for a while.', { action: { label: 'Look', run: () => {} } });
        }"""
    )
    expect(page.locator(".dialog .toast")).to_be_visible()
    for name in ("Continue", "Close"):  # What is under the middle of the button is the button.
        pressed = page.get_by_role("dialog").get_by_role("button", name=name)
        pressed.scroll_into_view_if_needed()
        assert pressed.evaluate(
            """button => { const { x, y, width, height } = button.getBoundingClientRect();
              return button.contains(document.elementFromPoint(x + width / 2, y + height / 2)); }"""
        ), name
    page.get_by_role("dialog").get_by_role("button", name="Continue").click(timeout=3000)
    assert page.title() == "pressed"


def test_an_address_without_a_page_explains_itself(open_page: OpenPage) -> None:
    page = open_page("#/nothing-here")
    expect(page.get_by_role("heading", level=1)).to_have_text("Page not found")
    page.get_by_role("button", name="Go to the homepage").click()
    expect(page.get_by_role("heading", level=1)).to_have_text("What would you like to do?")


def test_addons_by_others_follow_the_choices(open_page: OpenPage, veil: Application, web: FakeWeb) -> None:
    allow(veil)
    Repository(web).offer(manifest())
    install(veil)
    page = open_page("#/")
    page.evaluate("import('/kit/prefs.js').then(({ setPrefs }) => setPrefs({ textSize: 130, contrast: 'high', motion: 'less' }))")  # fmt: skip
    page.reload()
    page.evaluate("location.hash = '#/x-hello'")
    html = page.frame_locator(".guest-frame").locator("html")
    expect(html).to_have_attribute("data-focus", "strong")
    expect(html).to_have_attribute("data-motion", "less")
    expect(html).to_have_attribute("style", re.compile("font-size: 130%"))
