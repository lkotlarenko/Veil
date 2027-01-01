# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The statistics of everybody and the server health of the owner, in a real browser."""

from __future__ import annotations

import threading
import time
from typing import Any

import pytest

from tests.browser import CHECK_DESIGN, OpenPage, playwright  # type: ignore[attr-defined]
from tests.helpers import Browser
from tests.household import invite
from veil.app import Application
from veil.core.diagnostics.faults import Fault
from veil.core.governor import Load
from veil.core.job import JobHandler
from veil.core.lifecycle import RESTING, WARM

expect = playwright.expect
PHONE = {"viewport": {"width": 360, "height": 740}, "has_touch": True, "is_mobile": True}
SIZES = pytest.mark.parametrize("size", [{}, PHONE], ids=["desktop", "phone"])
LARGEST = "() => localStorage.setItem('veil.prefs', JSON.stringify({ textSize: 150 }))"


def use_veil(app: Application, browser: Browser) -> None:
    today = time.time()
    statistics = app.own.statistics
    for days in range(25):
        statistics._clock = lambda days=days: today - days * 86400  # type: ignore[misc]
        for addon in ("cards", "math", "notes")[: days % 4]:
            statistics.opened(addon)
    statistics._clock = time.time
    answers = [{"id": kana, "skill": "read", "right": True} for kana in ("h-a", "h-i", "k-a")]
    assert browser.post("/api/addons/kana/answer", {"answers": answers}).status == 200


@SIZES
def test_the_statistics_show_charts_and_can_start_again(
    open_page: OpenPage, filled: Application, browser: Browser, size: dict[str, Any]
) -> None:
    use_veil(filled, browser)
    page = open_page("#/settings/statistics", **size)
    chart = page.get_by_role("group", name="Tools opened on each day")
    expect(chart).to_be_visible()
    expect(page.get_by_role("link", name="Cards 18 times")).to_be_visible()
    expect(page.get_by_role("heading", name="Kana")).to_be_visible()
    expect(page.get_by_text("Texts, lists and settings")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    # The values can be read without a mouse, and in a table.
    chart.focus()
    tip = chart.locator(".chart-tip")
    expect(tip).to_be_visible()
    last = tip.inner_text()
    page.keyboard.press("ArrowLeft")
    expect(tip).not_to_have_text(last)
    page.locator(".chart-table summary").first.click()
    expect(page.locator(".chart-table tbody tr").first).to_be_visible()
    page.get_by_text("A year", exact=True).click()
    expect(page.get_by_role("group", name="Tools opened in each week")).to_be_visible()
    page.evaluate(LARGEST)
    page.reload()
    expect(page.locator(".chart").first).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    page.get_by_role("button", name="Reset my usage statistics").click()
    page.get_by_role("dialog").get_by_role("button", name="Reset").click()
    expect(page.get_by_text("There is nothing to show yet.")).to_be_visible()


@SIZES
def test_a_tool_can_be_looked_at_closely(
    open_page: OpenPage, filled: Application, browser: Browser, size: dict[str, Any]
) -> None:
    use_veil(filled, browser)
    page = open_page("#/settings/statistics", **size)
    page.get_by_role("link", name="Details: Kana").click()
    expect(page.get_by_role("heading", name="Kana", exact=True)).to_be_focused()
    answers = page.get_by_role("region", name="Answers", exact=True)
    expect(answers.locator(".tool-total")).to_contain_text("3")
    expect(answers.get_by_text("Same time before: 0")).to_be_visible()
    expect(page.get_by_role("region", name="Characters you know well")).to_contain_text("Hiragana")
    assert page.evaluate(CHECK_DESIGN) == []
    page.get_by_role("button", name="All time").click()
    expect(page.get_by_text("Same time before")).to_have_count(0)
    # The time stays chosen while somebody goes from one tool to the next.
    page.get_by_role("link", name="All statistics").click()
    page.locator("[data-card=each-tool]").get_by_role("link", name="Cards").click()
    expect(page.get_by_role("heading", name="Cards", exact=True)).to_be_focused()
    expect(page.get_by_role("button", name="All time")).to_have_attribute("aria-pressed", "true")
    expect(page.get_by_role("region", name="Opened")).to_be_visible()
    page.evaluate(LARGEST)
    page.reload()
    expect(page.get_by_role("region", name="Opened")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    page.get_by_role("link", name="All statistics").click()
    expect(page.get_by_text("Track how often I open tools")).to_be_visible()


@SIZES
def test_the_owner_sees_how_the_server_is_doing(
    open_page: OpenPage, filled: Application, browser: Browser, size: dict[str, Any]
) -> None:
    browser.get("/api/addons/kana/overview")
    filled.faults.soon("timeout", about="compressor")
    filled.faults.soon("waiting", detail="graphics")
    filled.faults.keep(Fault("stopped", time.time() - 100, "cards", "safe"))
    page = open_page("#/settings", **size)
    page.get_by_role("link", name="Server health", exact=True).first.click()
    expect(page.locator(".chart-now").first).to_contain_text("%", timeout=15_000)
    expect(page.get_by_text("Normal", exact=True)).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    stand = filled.own.addons.stands["kana"]
    assert stand.state == WARM
    expect(page.get_by_text("2 problems in the last six months")).to_be_visible()
    expect(page.locator(".fault")).to_have_count(3)
    expect(page.locator(".fault", has_text="Veil stopped by itself")).to_contain_text(
        "This was in safe mode."
    )
    page.get_by_role("button", name="Build redacted bug report: A task got stuck").click()
    page.get_by_role("button", name="Create", exact=True).click()
    expect(page.locator("pre.report")).to_contain_text("timeout, in compressor")
    page.keyboard.press("Escape")
    page.get_by_role("button", name="Keep awake: Kana").click()
    expect(page.get_by_text("Awake, pinned")).to_be_visible()
    assert stand.pinned
    page.get_by_role("button", name="Keep awake: Kana").click()
    page.get_by_role("button", name="Hibernate now: Kana").click()
    expect(page.locator(".rest-row", has_text="Kana").get_by_text("Hibernated")).to_be_visible()
    assert stand.state == RESTING
    page.evaluate(LARGEST)
    page.reload()
    expect(page.locator(".chart").first).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []


def test_nothing_is_measured_after_the_page_is_left(open_page: OpenPage) -> None:
    page = open_page("#/settings/health")
    expect(page.locator(".chart-now").first).to_contain_text("%", timeout=15_000)
    asked: list[str] = []
    page.evaluate("location.hash = '#/settings/general'")
    expect(page.locator(".chart-now")).to_have_count(0)
    page.wait_for_timeout(500)
    page.on("request", lambda request: asked.append(request.url))
    page.wait_for_timeout(5000)
    assert [url for url in asked if "/api/computer" in url] == []


def test_waiting_work_says_why_and_can_start_at_once(
    open_page: OpenPage, filled: Application, monkeypatch: pytest.MonkeyPatch
) -> None:
    governor, go = filled.own.jobs.governor, threading.Event()
    monkeypatch.setattr(governor, "_look", lambda: Load("processor", 99.0))
    governor.forget()

    def work(job: Any, params: dict[str, Any]) -> dict[str, Any]:
        go.wait(20)
        return {}

    filled.jobs.register("math", {"try": JobHandler(run=work)})
    job = filled.jobs.submit("math", "try", {}, title="Tidy up", background=True)
    page = open_page("")
    page.get_by_role("button", name="1 waiting").click()
    try:
        expect(page.get_by_text("Waits until this computer has time")).to_be_visible()
        page.get_by_role("button", name="Start now: Tidy up").click()
        expect(page.get_by_text("slower, because this computer is busy")).to_be_visible()
        running = filled.jobs.get(job.id)
        assert running and running.state == "running"
    finally:
        go.set()


def test_a_member_has_own_statistics_and_no_server_health(
    open_page: OpenPage, filled: Application, browser: Browser
) -> None:
    use_veil(filled, browser)
    anna = invite(filled, browser, "Anna")
    page = open_page("", login=False, expect="401")
    page.get_by_role("button", name="Anna", exact=True).click()
    page.get_by_label("Password", exact=True).fill(anna.password)
    page.get_by_role("button", name="Log in", exact=True).click()
    expect(page.locator(".addon-card").first).to_be_visible()
    asked: list[str] = []
    page.on("request", lambda request: asked.append(request.url))
    page.evaluate("location.hash = '#/settings/statistics'")
    expect(page.get_by_text("There is nothing to show yet.")).to_be_visible()
    expect(page.get_by_text("As soon as you learn with Cards or Kana")).to_be_visible()
    for place in ("health", "advanced"):
        page.evaluate("place => { location.hash = `#/settings/${place}`; }", place)
        page.wait_for_timeout(300)
        expect(page.get_by_text("Server health")).to_have_count(0)
    assert [url for url in asked if "/api/computer" in url] == []


def test_the_look_of_the_statistics_stays_with_them(open_page: OpenPage) -> None:
    look = "() => { const list = document.createElement('dl'); list.className = 'facts'; document.body.append(list); const { gridTemplateColumns, gap } = getComputedStyle(list); list.remove(); return [gridTemplateColumns, gap]; }"
    page = open_page("#/settings")
    page.get_by_role("heading", name="Settings", exact=True).wait_for()
    before = page.evaluate(look)
    page.evaluate("location.hash = '#/settings/statistics'")
    page.get_by_text("Track how often I open tools").wait_for()
    assert page.evaluate(look) == before, "lists of facts on other pages keep their columns"
