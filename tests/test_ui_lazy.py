# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The page loads what somebody uses, and lets go of what nobody looks at any more."""

from __future__ import annotations

from typing import Any

import pytest

from tests.browser import OpenPage, playwright  # type: ignore[attr-defined]

expect = playwright.expect
FILES = "performance.getEntriesByType('resource').map(item => new URL(item.name).pathname).filter(name => /\\.(js|css)$/.test(name))"
MOST_SCRIPTS = 36  # The shell with what it needs on the homepage. Think twice before making this larger.
LATER = {
    "/shell/settings.js", "/shell/host.js", "/shell/guest.js", "/shell/login.js", "/shell/search.js", "/shell/themes.js", "/shell/connect.js",
    "/shell/upkeep.js", "/input/gamepad.js", "/input/keyboard.js", "/kit/viewer.js", "/kit/viewer.css", "/kit/form.js",
}  # fmt: skip


def go(page: Any, place: str, title: str) -> None:
    page.evaluate("place => { location.hash = `#/${place}`; }", place)
    expect(page.locator("main h1:visible").first).to_have_text(title)


def test_the_homepage_only_loads_the_shell(open_page: OpenPage) -> None:
    page = open_page("")
    expect(page.locator(".addon-card").first).to_be_visible()
    files = page.evaluate(FILES)
    assert not LATER.intersection(files)
    assert not [name for name in files if name.startswith("/addons/")]
    assert len([name for name in files if name.endswith(".js")]) <= MOST_SCRIPTS


def test_files_come_with_the_first_visit_and_only_once(open_page: OpenPage) -> None:
    page = open_page("")
    go(page, "math", "Math")
    files = page.evaluate(FILES)
    assert (
        "/addons/math/index.js" in files and "/addons/math/style.css" in files and "/shell/host.js" in files
    )
    assert not [
        name for name in files if name.startswith("/addons/") and not name.startswith("/addons/math/")
    ]
    go(page, "", "What would you like to do?")
    go(page, "math", "Math")
    page.evaluate("location.hash = '#/settings'")
    expect(page.locator(".settings-rail")).to_be_visible()
    again = page.evaluate(FILES)
    assert len(again) == len(set(again))


def test_hidden_pages_make_room_but_nothing_unsaved_is_lost(open_page: OpenPage) -> None:
    page = open_page("")
    go(page, "text", "Text")
    page.locator("main textarea").first.fill("Do not lose this")
    go(page, "guide", "Guide")
    page.evaluate("document.querySelector('.addon-guide').dataset.first = 'yes'")
    for place, title in (("calendar", "Calendar"), ("gallery", "Gallery"), ("cards", "Cards")):
        go(page, place, title)
    go(page, "guide", "Guide")
    expect(page.locator(".addon-guide")).to_have_attribute(
        "data-first", "yes"
    )  # It was one of the last three.
    for place, title in (
        ("calendar", "Calendar"),
        ("gallery", "Gallery"),
        ("cards", "Cards"),
        ("kana", "Kana"),
    ):
        go(page, place, title)
    go(page, "guide", "Guide")
    assert page.locator(".addon-guide").get_attribute("data-first") is None
    go(page, "text", "Text")
    expect(page.locator("main textarea").first).to_have_value("Do not lose this")


def test_a_closed_page_hears_nothing_any_more(open_page: OpenPage) -> None:
    """Whatever listens outside of its own page has to stop with it."""
    page = open_page("")
    page.add_init_script("""
      const [add, remove] = [EventTarget.prototype.addEventListener, EventTarget.prototype.removeEventListener];
      window.heard = new Set();
      const key = (target, kind, handler) => `${target === window ? 'window' : 'document'} ${kind} ${handler.number ||= Math.random()}`;
      EventTarget.prototype.addEventListener = function (kind, handler, options) {
        const self = this ?? window;
        // A browser does not listen for a page that was closed while it was still loading.
        if (handler && !options?.signal?.aborted && (self === window || self === document)) {
          window.heard.add(key(self, kind, handler));
          options?.signal?.addEventListener('abort', () => window.heard.delete(key(self, kind, handler)));
        }
        return add.call(self, kind, handler, options);
      };
      EventTarget.prototype.removeEventListener = function (kind, handler, options) {
        const self = this ?? window;
        if (handler) window.heard.delete(key(self, kind, handler));
        return remove.call(self, kind, handler, options);
      };
    """)
    page.reload()
    # What all pages share is there after the first ones.
    round_trip = [("gallery", "Gallery"), ("kana", "Kana"), ("cards", "Cards"), ("notes", "Notes"), ("calendar", "Calendar"), ("meds", "Meds"), ("drop", "Drop"), ("guide", "Guide")]  # fmt: skip
    for place, title in round_trip:
        go(page, place, title)
    first = page.evaluate("window.heard.size")
    for _ in range(2):
        for place, title in round_trip:
            go(page, place, title)
    for _ in range(40):  # Something may only end a moment after its page. What stays is a leak.
        if len(now := page.evaluate("[...window.heard]")) <= first:
            return
        page.wait_for_timeout(200)
    pytest.fail("\n".join(now))


def test_nothing_is_lost_that_somebody_types_while_the_search_is_loading(open_page: OpenPage) -> None:
    page = open_page("")
    expect(page.locator(".addon-card").first).to_be_visible()
    page.route("**/shell/search.js", lambda route: (page.wait_for_timeout(400), route.continue_()))
    page.keyboard.press("Control+k")
    page.keyboard.type("rule of")
    expect(page.get_by_role("searchbox", name="Search in Veil")).to_have_value("rule of")
    page.keyboard.press("Enter")
    expect(page.get_by_role("heading", name="Rule of three")).to_be_visible()


def test_the_search_button_can_be_pressed_twice_while_the_search_is_loading(open_page: OpenPage) -> None:
    page = open_page("#/notes")
    own = page.locator("main [data-search]")
    expect(own).to_be_visible()
    page.route("**/shell/search.js", lambda route: (page.wait_for_timeout(400), route.continue_()))
    page.keyboard.press("Control+k")
    page.keyboard.press("Control+k")
    expect(own).to_be_focused()
    expect(page.get_by_role("dialog")).to_have_count(0)
