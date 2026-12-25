# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""After a crash, in a real browser: a calm word on the homepage, the safe mode, and a report that people read first."""

from __future__ import annotations

from typing import Any

import pytest

from tests.browser import CHECK_DESIGN, OpenPage, playwright  # type: ignore[attr-defined]
from tests.test_ui_drop import DESKTOP, PHONE, SMALL_PHONE
from veil.app import Application

expect = playwright.expect
SIZES = pytest.mark.parametrize("size", [DESKTOP, PHONE, SMALL_PHONE], ids=["desktop", "phone", "small"])


def crash(app: Application) -> None:
    app.crashes.begin()
    try:
        raise ValueError("holiday-in-rome.jpg")
    except ValueError as exc:
        app.crashes.fail(exc)


@SIZES
def test_after_a_crash_there_is_a_calm_word_and_a_report(
    filled: Application, open_page: OpenPage, size: dict[str, Any]
) -> None:
    crash(filled)
    page = open_page("", **size)
    notice = page.get_by_role("region", name="Veil is back")
    expect(notice).to_contain_text("Your data is safe")
    assert page.evaluate(CHECK_DESIGN) == []
    notice.get_by_role("button", name="Create a bug report").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_label("What were you doing when it happened?").fill("I looked at pictures.")
    dialog.get_by_role("button", name="Create", exact=True).click()
    report = dialog.get_by_role("region", name="This is the whole report")
    expect(report).to_contain_text("I looked at pictures.")
    expect(report).to_contain_text("ValueError")
    expect(report).not_to_contain_text("holiday-in-rome")
    assert page.evaluate(CHECK_DESIGN) == []
    assert "bug.yml" in dialog.get_by_role("link", name="Open GitHub").get_attribute("href")
    with page.expect_download() as download:
        dialog.get_by_role("button", name="Download").click()
    assert download.value.suggested_filename == "veil-bug-report.md"
    page.keyboard.press("Escape")
    notice.get_by_role("button", name="OK").click()
    expect(notice).to_have_count(0)
    page.reload()
    expect(page.get_by_role("heading", level=1)).to_be_visible()
    expect(notice).to_have_count(0)


@SIZES
def test_the_settings_say_what_happened_and_lead_out_of_the_safe_mode(
    filled: Application, open_page: OpenPage, size: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    started: list[bool] = []
    monkeypatch.setattr(filled, "start_differently", lambda *, careful: started.append(careful))
    monkeypatch.setattr(filled, "careful", True)
    crash(filled)
    page = open_page("#/settings/diagnostics", **size)
    card = page.locator("section.card").filter(
        has=page.get_by_role("heading", name="Diagnostics and bug reports")
    )
    expect(card).to_contain_text("Veil is running in safe mode")
    expect(card.get_by_role("listitem")).to_have_count(1)
    assert page.evaluate(CHECK_DESIGN) == []
    card.get_by_role("button", name="Start normally").click()
    expect(page.get_by_text("Veil is restarting")).to_be_visible()
    assert started == [False]
