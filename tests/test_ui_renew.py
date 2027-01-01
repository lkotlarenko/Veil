# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A page that stayed open for a long time: Veil rested, started again or got a new version meanwhile."""

from __future__ import annotations

from typing import Any

from tests.browser import OpenPage, playwright  # type: ignore[attr-defined]
from veil.app import Application

expect = playwright.expect
# The page of an older Veil does not offer everything that a newer addon needs.
TOO_NEW = "export default host => host.somethingThatIsNotThereYet();"


def go(page: Any, place: str) -> None:
    page.evaluate("place => { location.hash = `#/${place}`; }", place)


def outlive_an_update(page: Any) -> list[str]:
    """Let the open page be older than the program. The next one that is loaded is as new as the program again."""
    loaded: list[str] = []
    page.evaluate("import('/shell/renew.js').then(renew => renew.noteVersion('0.0.1'))")
    page.on("load", lambda _: loaded.append(page.url))
    return loaded


def test_chat_opens_in_a_page_that_is_older_than_veil(open_page: OpenPage) -> None:
    """Chat said "This page could not be opened" until somebody pressed F5, because the rest of the page was from before an update."""
    page = open_page("", attacks=True)
    expect(page.get_by_role("link", name="Chat").first).to_be_visible()

    def older(route: Any) -> None:
        answer = route.fetch()
        route.fulfill(
            response=answer, body=answer.text().replace('"version": "', '"version": "9').replace('"version":"', '"version":"9')
        )  # fmt: skip

    old = {"still": True}
    chat = "**/addons/chat/index.js"
    page.route(chat, lambda route: route.fulfill(body=TOO_NEW, content_type="text/javascript") if old["still"] else route.continue_())  # fmt: skip
    page.route("**/api/addons", lambda route: older(route) if old["still"] else route.continue_())
    page.on("domcontentloaded", lambda _: old.update(still=False))
    go(page, "chat")
    expect(page.get_by_role("heading", name="Chat needs a model first")).to_be_visible()
    assert page.url.endswith("#/chat")


def test_an_old_page_loads_again_with_the_next_place(open_page: OpenPage) -> None:
    page = open_page("#/kana")
    expect(page.get_by_role("heading", name="Kana").first).to_be_visible()
    loaded = outlive_an_update(page)
    page.evaluate("window.still = true")
    go(page, "chat")
    expect(page.get_by_role("heading", name="Chat needs a model first")).to_be_visible()
    assert len(loaded) == 1 and page.evaluate("window.still") is None


def test_what_somebody_wrote_is_not_lost_for_a_new_version(open_page: OpenPage) -> None:
    page = open_page("#/text", attacks=True)
    field = page.locator("textarea").first
    field.fill("Not saved yet")
    page.evaluate("window.still = true")
    page.route("**/addons/chat/index.js", lambda route: route.fulfill(body=TOO_NEW, content_type="text/javascript"))  # fmt: skip
    outlive_an_update(page)
    page.route("**/api/addons", lambda route: route.abort())
    go(page, "chat")
    expect(page.get_by_role("heading", name="Veil has a new version")).to_be_visible()
    go(page, "text")
    expect(field).to_have_value("Not saved yet")
    assert page.evaluate("window.still")


def test_chat_wakes_up_after_a_long_rest(open_page: OpenPage, veil: Application) -> None:
    page = open_page("#/chat")
    first = page.get_by_role("heading", name="Chat needs a model first")
    expect(first).to_be_visible()
    for place in ("kana", "cards", "notes", "calendar", "math"):  # So many that the page of Chat is closed.
        go(page, place)
        expect(page.locator(f".addon-{place}")).to_be_visible()
    for _ in range(3):
        veil.lifecycle.rest(everything=True)
        go(page, "chat")
        expect(first).to_be_visible()
        go(page, "")
        expect(first).to_be_hidden()


def test_a_page_that_could_not_load_opens_with_the_button(open_page: OpenPage) -> None:
    page = open_page("", attacks=True)
    expect(page.get_by_role("link", name="Chat").first).to_be_visible()
    page.route("**/addons/chat/talk.js", lambda route: route.abort())
    go(page, "chat")
    expect(page.get_by_role("heading", name="This page could not be opened")).to_be_visible()
    page.unroute("**/addons/chat/talk.js")
    page.get_by_role("button", name="Try again").click()
    expect(page.get_by_role("heading", name="Chat needs a model first")).to_be_visible()


def test_a_page_that_could_not_load_opens_by_itself(open_page: OpenPage) -> None:
    """Nobody has to press anything once Veil answers again."""
    page = open_page("", attacks=True)
    expect(page.get_by_role("link", name="Chat").first).to_be_visible()
    back: dict[str, bool] = {}
    port = page.url.split(":")[2].split("/")[0]
    hello = f'retry: 200\nevent: hello\ndata: {{"complete": false, "port": {port}}}\n\n'
    page.route("**/api/events*", lambda route: route.fulfill(body=hello if back.pop("now", False) else "retry: 200\n\n", content_type="text/event-stream"))  # fmt: skip
    page.reload()
    page.route("**/addons/chat/talk.js", lambda route: route.abort())
    go(page, "chat")
    expect(page.get_by_role("heading", name="This page could not be opened")).to_be_visible()
    page.unroute("**/addons/chat/talk.js")
    back["now"] = True
    expect(page.get_by_role("heading", name="Chat needs a model first")).to_be_visible()
