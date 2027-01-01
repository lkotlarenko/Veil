# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Texts in scripts that run from right to left, or that have marks above and below their letters."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tests.browser import CHECK_DESIGN, OpenPage, playwright  # type: ignore[attr-defined]
from tests.files import picture
from tests.helpers import Browser
from veil.app import Application

expect = playwright.expect
PHONE: dict[str, Any] = {"viewport": {"width": 320, "height": 640}, "has_touch": True, "is_mobile": True}
HEBREW, ARABIC = (
    "\u05e9\u05dc\u05d5\u05dd \u05e2\u05d5\u05dc\u05dd!",
    "\u0645\u0631\u062d\u0628\u0627 \u0628\u0643\u0645!",
)
THAI, HINDI = (
    "\u0e2a\u0e27\u0e31\u0e2a\u0e14\u0e35\u0e04\u0e23\u0e31\u0e1a",
    "\u0928\u092e\u0938\u094d\u0924\u0947 \u0926\u0941\u0928\u093f\u092f\u093e",
)
# A sentence begins on the right, so its last sign is on the left. Nothing pulls joined letters apart.
WRONG = """() => {
  const found = [], walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  const box = (node, at) => { const range = document.createRange(); range.setStart(node, at); range.setEnd(node, at + 1); return range.getBoundingClientRect(); };
  while (walk.nextNode()) {
    const node = walk.currentNode, text = node.data, parent = node.parentElement;
    if (!/[\\u0590-\\u06ff\\u0900-\\u097f\\u0e00-\\u0e7f]/.test(text) || !parent.getClientRects().length) continue;
    const { letterSpacing } = getComputedStyle(parent);
    if (parseFloat(letterSpacing)) found.push(`spacing ${letterSpacing}: ${text}`);
    const first = text.search(/[\\u0590-\\u06ff]/); if (first < 0 || /[a-z]/i.test(text.slice(0, first))) continue;
    const last = text.indexOf('!', first);
    if (last < 0) continue;
    const [one, other] = [box(node, first), box(node, last)];
    if (one.width && other.width && Math.abs(one.top - other.top) < 4 && other.left > one.left) found.push(`order: ${text}`);
  }
  return found;
}"""


def check(page: Any, *seen: str) -> None:
    for text in seen:
        expect(page.get_by_text(text).first).to_be_visible()
    assert page.evaluate(WRONG) == []
    assert page.evaluate(CHECK_DESIGN) == []
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


@pytest.mark.parametrize("size", [{}, PHONE], ids=["desktop", "phone"])
def test_notes_run_in_their_own_direction(
    open_page: OpenPage, browser: Browser, size: dict[str, Any]
) -> None:
    for title in (HEBREW, ARABIC, THAI, HINDI):
        browser.post("/api/addons/notes/save", {"title": title, "body": f"{title}\nTwo 2, {title}"})
    page = open_page("#/notes/notes", **size)
    check(page, HEBREW, ARABIC, THAI, HINDI)
    page.get_by_text(ARABIC).first.click()
    title = page.get_by_label("Title")
    expect(title).to_have_value(ARABIC)
    assert title.evaluate("field => field.matches(':dir(rtl)')")
    check(page)


@pytest.mark.parametrize("size", [{}, PHONE], ids=["desktop", "phone"])
def test_cards_run_in_their_own_direction(
    open_page: OpenPage, browser: Browser, size: dict[str, Any]
) -> None:
    deck = browser.post("/api/addons/cards/deck", {"name": HEBREW}).json["id"]
    browser.post(
        "/api/addons/cards/add", {"kind": 1, "deck": deck, "fields": [f"{ARABIC} 12", HINDI], "tags": []}
    )
    page = open_page("#/cards", **size)
    check(page, HEBREW)
    page.goto(page.url.split("#")[0] + f"#/cards/study/{deck}")
    check(page, ARABIC)


@pytest.mark.parametrize("size", [{}, PHONE], ids=["desktop", "phone"])
def test_folders_and_files_run_in_their_own_direction(
    open_page: OpenPage, filled: Application, tmp_path: Path, size: dict[str, Any]
) -> None:
    folder = tmp_path / "media" / HEBREW
    folder.mkdir()
    (folder / f"{ARABIC}.png").write_bytes(picture(7))
    page = open_page("#/gallery", **size)
    page.get_by_role("button", name=ARABIC).first.click()
    expect(page.locator(".viewer").get_by_text(ARABIC).first).to_be_visible()
    check(page)


def test_a_name_keeps_to_itself_inside_a_sentence(open_page: OpenPage) -> None:
    page = open_page("#/notes")
    made = page.evaluate(
        """async names => { const { t, bare } = await import('/kit/i18n.js'); return names.map(name => [t`Open ${name} (3 files)`, bare(t`${name} (copy)`)]); }""",
        [HEBREW, "Boat"],
    )
    assert made == [
        [f"Open \u2068{HEBREW}\u2069 (3 files)", f"{HEBREW} (copy)"],
        ["Open Boat (3 files)", "Boat (copy)"],
    ]


def test_the_sign_of_the_tab_follows_the_theme(open_page: OpenPage) -> None:
    page = open_page("#/notes", color_scheme="dark")
    sign = "decodeURIComponent(document.querySelector('link[rel=icon]').href)"
    first = page.evaluate(sign)
    assert first.startswith("data:image/svg+xml,<svg") and "#0c1211" in first
    page.evaluate("import('/kit/prefs.js').then(({ setPrefs }) => setPrefs({ theme: 'amoled' }))")
    colours = page.evaluate(
        """async () => {
      const { PRESETS } = await import('/kit/theme.js'); const { setPrefs } = await import('/kit/prefs.js'); const { contrast } = await import('/kit/theme.js');
      const all = [];
      for (const theme of Object.keys(PRESETS)) {
        setPrefs({ theme }); await new Promise(done => setTimeout(done));
        const link = document.querySelector('link[rel=icon]'); const mark = /<path[^>]* stroke="(#[0-9a-f]{6})"/i.exec(decodeURIComponent(link.href))[1];
        const image = new Image(); image.src = link.href; await image.decode();
        all.push([theme, mark, contrast(mark, '#0c1211') >= 4.5]);
      }
      return all;
    }"""
    )
    assert len({mark for _, mark, _ in colours}) > 2
    assert all(clear for *_, clear in colours), colours
