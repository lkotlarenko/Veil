# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Themes in a real browser: every colour anybody can choose stays readable."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tests.browser import (  # type: ignore[attr-defined]
    CHECK_DESIGN,
    FAKE_PAD,
    OpenPage,
    Pad,
    playwright,
)
from tests.helpers import Browser
from tests.test_themes import THEME
from veil.app import Application

expect = playwright.expect
PHONE = {"viewport": {"width": 360, "height": 740}, "has_touch": True, "is_mobile": True}
PRESETS = ("light", "dark", "contrast-light", "contrast-dark", "midnight", "paper", "lavender", "forest",
           "arctic", "sunset")  # fmt: skip

# Tries random themes and returns those that break a rule of WCAG 2.2.
TRY_ALL = """async count => {
  const { PRESETS, derive, contrast, isTheme, corrected } = await import('/kit/theme.js');
  let seed = 7;
  const random = () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; };
  const colour = () => `#${Math.floor(random() * 0x1000000).toString(16).padStart(6, '0')}`;
  const themes = [...Object.values(PRESETS), ...Array.from({ length: count }, (_, n) => ({ name: 'x', accent: colour(), surface: colour(), raised: colour(),
    text: colour(), roundness: 100, density: 'compact', contrast: n % 2 ? 'high' : 'normal' }))];
  const corners = ['#000000', '#ffffff', '#777777', '#ff0000', '#00ff00', '#0000ff'];
  for (const surface of corners) for (const raised of corners) for (const text of corners) for (const accent of corners) themes.push({ ...themes[0], surface, raised, text, accent });
  const grounds = ['surface', 'surface-raised', 'surface-sunken', 'surface-hover'];
  const bad = [];
  for (const theme of themes) {
    const { tokens: t } = derive(theme);
    const [body, edge] = theme.contrast === 'high' ? [7, 4.5] : [4.5, 3];
    const pairs = [['on-accent', 'accent', body], ['on-accent', 'accent-hover', body], ['on-danger', 'danger', body], ['focus', 'focus-gap', 3],
      ...[...grounds, 'accent-soft', 'danger-soft'].flatMap(ground => ['text', 'text-soft', 'good', 'warn', 'info'].map(name => [name, ground, body])),
      ...[...grounds, 'accent-soft'].flatMap(ground => [['accent', ground, body], ['accent-hover', ground, body], ['focus', ground, edge]]),
      ...grounds.flatMap(ground => [['danger', ground, body], ['line-strong', ground, edge]]), ['danger', 'danger-soft', body]];
    for (const [ink, ground, needed] of pairs) if (contrast(t[ink], t[ground]) < needed - 0.01) bad.push(`${ink} on ${ground}: ${JSON.stringify(theme)}`);
    const { used } = derive(theme);
    if (corrected(used, derive(used).used).length) bad.push(`not settled: ${JSON.stringify(theme)}`);
    if (Object.values(t).some(value => /NaN|undefined/.test(value))) bad.push(`broken: ${JSON.stringify(theme)}`);
  }
  for (const [name, theme] of Object.entries(PRESETS)) if (!isTheme(theme) || corrected(theme, derive(theme).used).length) bad.push(`preset ${name} is changed`);
  return bad.slice(0, 5);
}"""


def test_no_colours_can_make_veil_unreadable(open_page: OpenPage) -> None:
    page = open_page()
    assert page.evaluate(TRY_ALL, 3000) == []


@pytest.mark.parametrize("theme", PRESETS)
def test_every_theme_of_veil_is_readable_everywhere(open_page: OpenPage, theme: str) -> None:
    page = open_page("#/settings/appearance")
    page.locator(f'[data-theme="{theme}"].theme-tile').click()
    expect(page.locator(f'[data-theme="{theme}"].theme-tile')).to_have_attribute("aria-pressed", "true")
    for place, shown in (("settings/appearance", ".theme-tile"), ("", ".addon-card"), ("gallery", ".tile"),
                         ("settings/security", ".settings .danger"), ("text", "textarea")):  # fmt: skip
        page.evaluate(f"location.hash = '#/{place}'")
        expect(page.locator(shown).first).to_be_visible()
        assert page.evaluate(CHECK_DESIGN) == [], f"{theme}: {place}"
    page.reload()
    expect(page.locator("textarea").first).to_be_visible()
    surface = page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--surface').trim()")
    known = page.evaluate(f"import('/kit/theme.js').then(m => m.PRESETS['{theme}'].surface)")
    assert surface == known


@pytest.mark.parametrize("size", [{}, PHONE], ids=["desktop", "phone"])
def test_somebody_makes_a_theme(open_page: OpenPage, filled: Application, size: dict[str, Any]) -> None:
    page = open_page("#/settings/appearance", color_scheme="light", **size)
    other = open_page("#/settings/appearance", color_scheme="light", **size)
    page.get_by_role("button", name="Make your own theme").click()
    expect(page.get_by_label("Name", exact=True)).to_be_focused()
    expect(page.get_by_text("Everything is easy to read.")).to_be_visible()
    page.get_by_label("Name", exact=True).fill("Night train")
    page.locator("summary", has_text="Fine-tune").click()
    for part, colour in (("Background", "#222233"), ("Cards", "#ffffff"), ("Text", "#333333")):
        page.locator("summary", has=page.locator("strong", has_text=part)).click()
        page.get_by_label(f"{part} as a number").fill(colour)
        page.get_by_label(f"{part} as a number").press("Tab")
    # It is shown at once, and stays readable although these colours do not fit together.
    expect(page.locator("html")).to_have_attribute("data-theme", "dark")
    expect(
        page.get_by_text("Some of your colours would be hard to read: accent, cards, text.")
    ).to_be_visible()
    page.get_by_text("Readability").click()
    assert page.evaluate(CHECK_DESIGN) == []
    page.get_by_role("button", name="Use the readable colours").click()
    expect(page.get_by_text("Everything is easy to read.")).to_be_visible()
    page.locator("section", has=page.get_by_role("heading", name="Your theme")).get_by_role(
        "button", name="Compact"
    ).click()
    page.get_by_text("Extra contrast").click()
    page.get_by_label("Round corners", exact=True).fill("0")
    page.get_by_role("button", name="Save theme").click()
    expect(page.get_by_role("button", name="Night train", exact=True)).to_have_attribute(
        "aria-pressed", "true"
    )
    (saved,) = filled.themes.all()
    theme = saved["theme"]
    assert (theme["name"], theme["density"], theme["contrast"], theme["roundness"]) == (
        "Night train", "compact", "high", 0
    )  # fmt: skip
    assert theme["text"] != "#333333", "the readable colour was taken over"
    assert (
        page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--radius-2')") == "0rem"
    )
    # Another device has it at once, and only uses it when somebody chooses it there.
    expect(other.locator("html")).to_have_attribute("data-theme", "light")
    other.get_by_role("button", name="Night train", exact=True).click()
    expect(other.locator("html")).to_have_attribute("data-theme", "dark")
    # Deleting it takes every device back.
    page.get_by_role("button", name="Delete", exact=True).click()
    page.get_by_role("dialog").get_by_role("button", name="Delete").click()
    expect(page.locator("html")).to_have_attribute("data-theme", "light")
    expect(other.locator("html")).to_have_attribute("data-theme", "light")
    assert filled.themes.all() == []


# Every base with many colours, tints and feelings. Nothing may be left to correct, and nothing hard to read.
TRY_RECIPES = """async () => {
  const { BASES, ACCENTS, fromRecipe, recipeOf } = await import('/kit/theme-recipe.js');
  const { corrected, derive, isTheme, isDark } = await import('/kit/theme.js');
  const colours = [...Object.values(ACCENTS), '#000000', '#ffffff', '#ffff00', '#00ff00', '#0000ff', '#ff00ff', '#777777'];
  const bad = [];
  for (const base of Object.keys(BASES)) for (const accent of colours) for (const tint of ['', ...colours]) for (const feel of ['soft', 'normal', 'strong']) {
    const theme = fromRecipe({ base, accent, tint, corners: 100, feel }, 'x');
    const { used, pairs, dark } = derive(theme);
    const what = JSON.stringify([base, accent, tint, feel]);
    if (!isTheme(theme) || corrected(theme, used).length) bad.push(`not settled ${what}`);
    if (pairs.some(pair => pair.ratio < pair.needed - 0.01)) bad.push(`hard to read ${what}`);
    if (dark !== (base === 'dark' || base === 'amoled')) bad.push(`wrong side ${what}`);
    if (base === 'amoled' && theme.surface !== '#000000') bad.push(`not black ${what}`);
    if (!tint && feel === 'normal' && recipeOf(theme).base !== base) bad.push(`not found again ${what}`);
  }
  return bad.slice(0, 5);
}"""


def test_the_easy_way_always_makes_a_readable_theme(open_page: OpenPage) -> None:
    assert open_page().evaluate(TRY_RECIPES) == []


@pytest.mark.parametrize("size", [{}, PHONE], ids=["desktop", "phone"])
def test_the_easy_way_needs_two_clicks(
    open_page: OpenPage, filled: Application, size: dict[str, Any]
) -> None:
    page = open_page("#/settings/appearance", color_scheme="light", **size)
    page.get_by_role("button", name="Make your own theme").click()
    editor = page.locator("section", has=page.get_by_role("heading", name="Your theme"))
    page.get_by_label("Name", exact=True).fill("Evening")
    expect(page.get_by_label("Accent as a number")).to_be_hidden()
    editor.get_by_role("group", name="Start from").get_by_role("button", name="Black").click()
    editor.get_by_role("group", name="Main colour", exact=True).get_by_role("button", name="Orange").click()
    expect(page.locator("html")).to_have_attribute("data-theme", "dark")
    expect(page.get_by_text("Everything is easy to read.")).to_be_visible()
    editor.get_by_role("group", name="Background tint").get_by_role("button", name="Blue").click()
    editor.get_by_role("button", name="Fully rounded").click()
    # Everything in the sample can be tried, and none of it does anything.
    sample = page.get_by_role("group", name="Try it out")
    sample.get_by_role("button", name="Gallery").click()
    expect(sample.get_by_role("button", name="Gallery")).to_have_attribute("aria-current", "page")
    expect(sample.get_by_role("button", name="Home")).to_have_attribute("aria-current", "false")
    sample.get_by_role("switch", name="A switch").click()
    sample.get_by_role("button", name="Delete").click()
    sample.get_by_label("A field").fill("Hello")
    sample.get_by_label("A field").press("Enter")
    expect(editor).to_be_visible()
    assert filled.themes.all() == []
    page.locator("summary", has_text="Fine-tune").click()
    page.locator("summary", has=page.locator("strong", has_text="Text")).click()
    expect(page.get_by_role("meter", name="Quiet text on cards")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    page.get_by_role("button", name="Save theme").click()
    expect(page.get_by_role("button", name="Evening", exact=True)).to_have_attribute("aria-pressed", "true")
    theme = filled.themes.all()[0]["theme"]
    assert (theme["surface"], theme["roundness"]) == ("#000000", 180)
    # Changing it later starts where it was left.
    page.get_by_role("button", name="Change Evening").click()
    expect(editor.get_by_role("button", name="Black")).to_have_attribute("aria-pressed", "true")
    expect(editor.get_by_role("button", name="Fully rounded")).to_have_attribute("aria-pressed", "true")


def test_leaving_the_editor_changes_nothing(open_page: OpenPage, filled: Application) -> None:
    page = open_page("#/settings/appearance", color_scheme="light")
    for leave in ("Cancel", "Escape", "link"):
        page.get_by_role("button", name="Make your own theme").click()
        page.locator("summary", has_text="Fine-tune").click()
        page.locator("summary", has=page.locator("strong", has_text="Background")).click()
        page.get_by_label("Background as a number").fill("000000")
        page.get_by_label("Background as a number").press("Tab")
        expect(page.locator("html")).to_have_attribute("data-theme", "dark")
        if leave == "Cancel":
            page.get_by_role("button", name="Cancel").click()
        elif leave == "Escape":
            page.keyboard.press("Escape")
        else:
            page.get_by_role("link", name="Addons").first.click()
        expect(page.locator("html")).to_have_attribute("data-theme", "light")
    assert filled.themes.all() == []


def test_a_theme_travels_as_a_file(open_page: OpenPage, filled: Application, tmp_path: Path) -> None:
    filled.themes.save({**THEME, "name": "Autumn <b>"})
    page = open_page("#/settings/appearance", expect="400")
    page.get_by_role("button", name="Autumn <b>", exact=True).click()
    with page.expect_download() as download:
        page.get_by_role("button", name="Save as a file").click()
    download.value.save_as(tmp_path / "theme.json")
    content = json.loads((tmp_path / "theme.json").read_text(encoding="utf-8"))
    assert content["theme"]["accent"] == THEME["accent"]
    page.get_by_label("Theme file").set_input_files(tmp_path / "theme.json")
    expect(page.get_by_role("button", name="Autumn <b>", exact=True)).to_have_count(2)
    for number, bad in enumerate(("not json", '{"format": "veil-theme"}', "x" * 20000,
                                  json.dumps({**content, "theme": {**content["theme"], "accent": "red;}*{display:none"}}))):  # fmt: skip
        (tmp_path / f"{number}.json").write_text(bad)
        page.get_by_label("Theme file").set_input_files(tmp_path / f"{number}.json")
        text = (
            "One of the colours"
            if number == 3
            else "does not contain a theme"
            if number != 1
            else "newer version"
        )
        expect(page.locator(".toast").last).to_contain_text(text)
    assert len(filled.themes.all()) == 2


def test_a_damaged_choice_never_breaks_the_page(open_page: OpenPage) -> None:
    page = open_page(color_scheme="light")
    evil = {**THEME, "accent": "url(https://evil.example/x)"}
    for choice in ({"theme": "own:1", "look": evil}, {"theme": "own:1", "look": None}, {"theme": 5, "look": THEME},
                   {"theme": "constructor"}, {"theme": "__proto__", "look": THEME}, {"theme": "gone"}):  # fmt: skip
        page.evaluate("text => localStorage.setItem('veil.prefs', text)", json.dumps(choice))
        page.reload()
        expect(page.locator(".addon-card").first).to_be_visible()
        style = page.evaluate("document.documentElement.getAttribute('style')")
        assert "evil" not in style and "--surface" not in style


def test_a_theme_is_made_with_a_gamepad_alone(chromium: Any, filled: Application, browser: Browser) -> None:
    context = chromium.new_context(viewport={"width": 1280, "height": 900}, reduced_motion="reduce")
    context.add_init_script(FAKE_PAD)
    name, _, value = browser.cookie.partition("=")
    context.add_cookies([{"name": name, "value": value, "url": f"http://127.0.0.1:{browser.port}"}])
    page = context.new_page()
    try:
        page.goto(f"http://127.0.0.1:{browser.port}/#/settings/appearance")
        expect(page.get_by_role("button", name="Forest")).to_be_visible()
        pad = Pad(page)
        pad.press("DOWN")
        pad.walk_to("Forest")
        pad.press("A")
        expect(page.locator("html")).to_have_attribute("data-theme", "dark")
        pad.walk_to("Make your own theme")
        pad.press("A")
        expect(page.get_by_label("Name", exact=True)).to_be_focused()
        pad.press("A")
        pad.type("Moss")
        pad.key("Close keyboard")
        pad.go_to("Another main colour", ("DOWN",))
        pad.press("A", "DOWN", "RIGHT", "RIGHT")
        expect(page.get_by_label("Another main colour as a number")).not_to_have_value("#93d3a2")
        pad.walk_to("Save theme")
        pad.press("A")
        expect(page.get_by_role("button", name="Moss", exact=True)).to_have_attribute("aria-pressed", "true")
        assert filled.themes.all()[0]["theme"]["accent"] not in ("#93d3a2", "")
    finally:
        context.close()
