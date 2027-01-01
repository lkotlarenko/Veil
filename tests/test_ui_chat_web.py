# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Chat with the web: the choice next to the question, numbers that lead to their sources, and the list of them."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from tests.browser import CHECK_DESIGN, OpenPage
from tests.helpers import FakeWeb
from tests.looks import CHECK_STRUCTURE
from tests.speaking import says
from tests.test_chat import Talk, talk
from tests.test_chat_web import online
from tests.test_ui_gallery import DESKTOP, PHONE, dialog, expect

__all__ = ["online", "talk"]


def look(page: Any, name: str) -> None:
    if folder := os.environ.get("VEIL_SCREENS"):
        page.wait_for_timeout(300)
        page.screenshot(path=Path(folder) / f"{name}.png")
    assert page.evaluate(CHECK_DESIGN) == [], name
    assert page.evaluate(CHECK_STRUCTURE) == [], name


def test_an_answer_with_its_sources(open_page: OpenPage, online: Talk) -> None:
    online.mouth.answers = lambda question: says("It opened in 1871 [1], and `list[1]` is code. Nobody knows [9].")  # fmt: skip
    for size, name in ((DESKTOP, "desktop"), (PHONE, "phone")):
        page = open_page("#/chat", **size)
        page.get_by_role("button", name="Search the web", exact=True).click()
        look(page, f"chat-web-choice-{name}")
        dialog(page).get_by_role("button", name="Always").click()
        expect(page.get_by_role("button", name="Search the web: on")).to_have_attribute("aria-pressed", "true")  # fmt: skip
        page.get_by_role("textbox", name="Your question").fill("When did the harbour open?")
        page.get_by_role("button", name="Send", exact=True).click()
        link = page.locator(".chat-words").get_by_role("link")
        expect(link).to_have_count(1)
        expect(link).to_have_text("1")
        assert link.get_attribute("href") == "https://one1.example/page"
        assert "noopener" in (link.get_attribute("rel") or "")
        expect(page.locator(".chat-words code")).to_have_text("list[1]")
        page.get_by_text("6 sources").click()
        expect(page.locator(".chat-sources li")).to_have_count(6)
        look(page, f"chat-web-{name}")
        send, attach = (page.locator(".chat-line").get_by_role("button", name=label, exact=True).bounding_box() for label in ("Send", "Attach files"))  # fmt: skip
        assert send and attach and abs(send["y"] - attach["y"]) < 8, "all buttons are in one line"


def test_without_an_engine_veil_says_where_they_are(open_page: OpenPage, talk: Talk, web: FakeWeb) -> None:
    page = open_page("#/chat", **DESKTOP)
    page.get_by_role("button", name="Search the web", exact=True).click()
    dialog(page).get_by_role("button", name="Search engines").click()
    expect(page.get_by_role("button", name="Add a search engine")).to_be_visible()
    assert web.requests == []
