# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What works next to the page of Text speaks the language of the page."""

from __future__ import annotations

from tests.browser import OpenPage, playwright  # type: ignore[attr-defined]


def test_the_work_next_to_the_page_speaks_its_language(open_page: OpenPage) -> None:
    page = open_page("#/text", locale="pt-BR")
    page.locator("main textarea").first.fill("a\u200bb")
    found = page.locator("main").get_by_text("Caracteres sem largura")
    playwright.expect(found.first).to_be_visible()
