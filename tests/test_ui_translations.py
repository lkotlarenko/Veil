# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Every page in every language that Veil really speaks, on a small phone, with normal and with the largest text."""

from __future__ import annotations

import i18n_check
import pytest

from tests.browser import CHECK_DESIGN, OpenPage
from tests.helpers import Browser
from tests.test_ui_languages import PHONE, PLACES
from veil.app import Application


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
