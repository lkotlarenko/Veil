# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Every page in every language that Veil really speaks, on a small phone, with normal and with the largest text."""

from __future__ import annotations

import i18n_check
import pytest

from tests.browser import CHECK_DESIGN, OpenPage, playwright  # type: ignore[attr-defined]
from tests.helpers import Browser
from tests.test_ui_languages import PHONE, PLACES
from veil.app import Application

expect = playwright.expect


@pytest.mark.parametrize("place", PLACES)
@pytest.mark.parametrize("language", i18n_check.languages())
def test_every_translation_fits(
    filled: Application, browser: Browser, open_page: OpenPage, language: str, place: str
) -> None:
    browser.post("/api/language", {"language": language})
    page = open_page(place, locale=language, **PHONE)
    page.locator("main h1, main .addon, dialog[open]").first.wait_for()
    page.wait_for_load_state("networkidle")
    assert page.locator("html").get_attribute("lang") == language
    for size in (100, 150):
        page.evaluate(
            "size => import('/kit/prefs.js').then(({ setPrefs }) => setPrefs({ textSize: size }))", size
        )
        assert not (wrong := page.evaluate(CHECK_DESIGN)), "\n".join(wrong)


def test_what_only_a_screen_reader_says_is_translated_too(
    filled: Application, browser: Browser, open_page: OpenPage
) -> None:
    browser.post("/api/language", {"language": "es"})
    event = {"calendar": 1, "title": "Lago", "start": "2026-12-24T09:00", "finish": "2026-12-24T10:00"}
    number = browser.post("/api/addons/calendar/save", event).json["event"]["id"]
    page = open_page("#/settings/bar", locale="es", viewport={"width": 1100, "height": 800})
    page.get_by_role("button", name="Las más usadas primero").click()
    page.get_by_role("button", name="Mantener delante: Matemáticas").click()
    expect(page.get_by_role("button", name="No mantener delante: Matemáticas")).to_be_focused()
    page.evaluate("location.hash = '#/cards/browse'")
    expect(page.get_by_role("button", name="Todos los mazos")).to_be_visible()
    page.evaluate(f"location.hash = '#/calendar/event/{number}'")
    expect(page.get_by_role("heading", name="Evento", exact=True)).to_be_visible()
    page.evaluate("location.hash = '#/gallery'")
    page.locator(".tile").first.click()
    expect(page.locator("dialog.viewer")).to_be_visible()
    page.keyboard.press("s")
    expect(page.get_by_role("button", name="Quitar de guardados")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.get_by_role("button", name=", guardado").first).to_be_visible()
