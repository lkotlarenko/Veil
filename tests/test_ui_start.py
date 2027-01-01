# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The first minutes: the look, the name, the password and good first steps. And Veil as an app of the device."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from tests.browser import CHECK_DESIGN, FAKE_PAD, OpenPage, Pad, playwright  # type: ignore[attr-defined]
from tests.conftest import Serve
from tests.helpers import PASSWORD, Browser, wait_for
from tests.household import invite
from tests.test_shortcut import COMMAND, fake_link
from veil.app import Application
from veil.core.folders import Folders
from veil.core.shortcut import DesktopIcon, WindowsShortcut

expect = playwright.expect
PHONE = {"viewport": {"width": 360, "height": 740}, "has_touch": True, "is_mobile": True}
# What a browser sends once if it could install the page.
OFFER = """() => {
  const offer = new Event('beforeinstallprompt', { cancelable: true });
  offer.prompt = async () => { window.asked = true; return { outcome: 'accepted' }; };
  dispatchEvent(offer);
  return offer.defaultPrevented;
}"""


@pytest.fixture
def new_veil(folders: Folders, serve: Serve) -> Iterator[tuple[Application, str]]:
    """A Veil without a password, and the address of its first page."""
    opened: list[str] = []
    app = Application(folders, open_browser=opened.append)
    serve(app)
    app.open_setup()
    yield app, opened[-1]
    app.close()


def test_a_gamepad_is_enough_for_the_first_steps(chromium: Any, new_veil: tuple[Application, str]) -> None:
    app, address = new_veil
    context = chromium.new_context(**PHONE)
    context.add_init_script(FAKE_PAD)
    page = context.new_page()
    page.goto(address)
    pad = Pad(page)
    expect(page.get_by_text("Step 1 of 2")).to_be_visible()
    pad.walk_to("Lavender")
    pad.press("A")
    expect(page.get_by_role("button", name="Lavender")).to_have_attribute("aria-pressed", "true")
    pad.go_to("Next")
    pad.press("A")
    expect(page.get_by_text("Step 2 of 2")).to_be_visible()
    pad.go_to("Back")
    pad.press("A")
    expect(page.get_by_text("Step 1 of 2")).to_be_visible()
    context.close()
    assert not app.owner.is_set


def test_a_bad_name_does_not_use_up_the_link(chromium: Any, new_veil: tuple[Application, str]) -> None:
    app, address = new_veil
    context = chromium.new_context()
    page = context.new_page()
    page.goto(address)
    page.get_by_role("button", name="Next").click()
    page.get_by_label("Your name").fill("\u202eevil")
    page.get_by_label("Password", exact=True).fill(PASSWORD)
    page.get_by_label("Repeat the password").fill(PASSWORD)
    page.get_by_role("button", name="Finish").click()
    expect(page.get_by_role("alert")).to_be_visible()
    assert not app.owner.is_set
    page.get_by_label("Your name").fill("Robin")
    page.get_by_role("button", name="Finish").click()
    expect(page.get_by_role("heading", name="Welcome, Robin")).to_be_visible()
    context.close()


@pytest.mark.parametrize("options", [{}, PHONE], ids=["computer", "phone"])
def test_the_first_steps_show_what_is_done(
    open_page: OpenPage, filled: Application, tmp_path: Path, options: dict[str, object]
) -> None:
    filled.desktop_icon = DesktopIcon(WindowsShortcut(tmp_path, fake_link), COMMAND)
    page = open_page("#/welcome", **options)
    steps = page.get_by_role("list", name="Getting started")
    step = steps.get_by_role("button", name="Put Veil on the desktop")
    expect(step).not_to_contain_text("Done")
    assert page.evaluate(CHECK_DESIGN) == []
    step.click()
    expect(step).to_contain_text("Done")
    expect(step).to_be_focused()
    assert (tmp_path / "Veil.lnk").is_file()
    # The Gallery has a folder already. Its step leads to the right place in the settings.
    expect(steps.get_by_role("button", name="Folders with your pictures")).to_contain_text("Done")
    steps.get_by_role("button", name="Folders with your pictures").click()
    expect(page.get_by_role("button", name="Add folder").first).to_be_visible()
    assert "/settings/addons/built-in-addons/gallery/" in page.url


def test_a_member_only_sees_what_a_member_can_do(
    open_page: OpenPage, filled: Application, browser: Browser
) -> None:
    anna = invite(filled, browser, "Anna")
    page = open_page()
    name, _, value = anna.browser.cookie.partition("=")
    page.context.add_cookies([{"name": name, "value": value, "url": page.url.split("#")[0]}])
    page.goto("about:blank")
    page.goto(f"http://127.0.0.1:{browser.port}/#/welcome")
    expect(page.get_by_role("heading", name="Welcome, Anna")).to_be_visible()
    steps = page.get_by_role("list", name="Getting started")
    expect(steps.get_by_role("button", name="Restore a backup")).to_be_visible()
    assert steps.get_by_role("button", name="Put Veil on the desktop").count() == 0


def test_the_button_for_the_desktop_is_in_the_settings(
    open_page: OpenPage, filled: Application, tmp_path: Path
) -> None:
    filled.desktop_icon = DesktopIcon(WindowsShortcut(tmp_path, fake_link), COMMAND)
    page = open_page("#/settings/general")
    page.get_by_role("button", name="Put Veil on the desktop").click()
    remove = page.get_by_role("button", name="Remove Veil from the desktop")
    expect(remove).to_be_focused()
    assert page.evaluate(CHECK_DESIGN) == []
    remove.click()
    expect(page.get_by_role("button", name="Put Veil on the desktop")).to_be_focused()
    assert not (tmp_path / "Veil.lnk").exists()


# --- Veil as an app ---


def test_the_browser_installs_veil_with_one_click(open_page: OpenPage) -> None:
    page = open_page("#/settings/veil-as-an-app")
    card = page.locator("section", has=page.get_by_role("heading", name="Veil as an app"))
    expect(card.get_by_role("listitem").first).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    assert page.evaluate(OFFER), "the browser shows no bar of its own"
    card.get_by_role("button", name="Install Veil as an app").click()
    wait_for(lambda: page.evaluate("window.asked === true"))


ANDROID = "Mozilla/5.0 (Linux; Android 16; Pixel 9) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/150.0.0.0 Mobile Safari/537.36"


@pytest.mark.parametrize("trusted", [True, False], ids=["trusted", "only clicked away"])
def test_somebody_sees_why_a_phone_makes_no_app(open_page: OpenPage, trusted: bool) -> None:
    """Chrome says nothing if something is missing. Most often it is the certificate, which makes an app a mere bookmark."""
    page = open_page(
        "", attacks=True, user_agent=ANDROID, viewport={"width": 360, "height": 780}, has_touch=True
    )
    if not trusted:  # What a browser does after "Proceed anyway": the page opens, but it gets no helper.
        page.context.add_init_script("navigator.serviceWorker.register = () => Promise.reject(new DOMException('certificate', 'SecurityError'))")  # fmt: skip
    asked: list[dict[str, str]] = []
    page.goto(page.url.split("#")[0] + "#/settings/general/veil-as-an-app")
    page.reload()
    page.on("request", lambda request: asked.append(request.all_headers()) if "/icons/" in request.url or "webmanifest" in request.url else None)  # fmt: skip
    card = page.locator("section", has=page.get_by_role("heading", name="Veil as an app"))
    card.get_by_role("button", name="Check this device").click()
    rows = card.locator("[data-check]")
    expect(rows).to_have_count(4)
    fine = {row.get_attribute("data-check"): row.get_attribute("data-fine") for row in rows.all()}
    assert fine == {"secure": str(trusted).lower(), "about": "true", "pictures": "true", "offer": "false"}
    assert len(asked) >= 5 and not any("cookie" in headers for headers in asked), (
        "browsers ask without a login"
    )
    expect(card.get_by_text("On Android, the certificate belongs to the settings of the device")).to_have_count(0 if trusted else 1)  # fmt: skip
    assert page.evaluate(CHECK_DESIGN) == []
    if trusted:
        assert page.evaluate(OFFER)
        card.get_by_role("button", name="Check this device").click()
        expect(card.locator("[data-check=offer][data-fine=true]")).to_be_visible()
    else:
        card.get_by_role("button", name="Show all steps").click()
        expect(page.get_by_role("link", name="Download certificate")).to_be_visible()


@pytest.mark.parametrize("told", [True, False], ids=["the browser says so", "no one says so"])
def test_without_veil_the_app_shows_a_calm_page_and_nothing_private(
    open_page: OpenPage, filled: Application, told: bool
) -> None:
    page = open_page("#/settings/veil-as-an-app", expect="ERR_")
    if not told:  # As when Veil itself was away: the browser was online all the time.
        page.context.add_init_script("addEventListener('online', event => event.stopImmediatePropagation());")
    ready = "navigator.serviceWorker.ready.then(helper => helper.active?.state === 'activated')"
    wait_for(lambda: page.evaluate(ready))
    page.reload()
    page.goto(page.url.split("#")[0] + "#/gallery")
    expect(page.locator(".tile").first).to_be_visible()
    kept = page.evaluate(
        "caches.keys().then(async names => (await Promise.all(names.map(async name => (await (await caches.open(name)).keys()).map(one => new URL(one.url).pathname)))).flat())"
    )
    assert sorted(kept) == [
        "/base.css",
        "/favicon.svg",
        "/offline.html",
        "/offline.js",
        "/tab.svg",
        "/tokens.css",
    ]
    page.context.set_offline(True)
    page.reload()
    expect(page.get_by_role("heading", name="Veil cannot be reached")).to_be_visible()
    expect(page.get_by_role("button", name="Try again")).to_be_focused()
    assert page.evaluate(CHECK_DESIGN) == []
    page.context.set_offline(False)  # It comes back by itself.
    expect(page.locator(".tile").first).to_be_visible(timeout=20_000)


def test_a_browser_that_refuses_the_certificate_can_ask_again(
    open_page: OpenPage, filled: Application
) -> None:
    """The helper cannot tell a refused certificate from a computer that is off. It must not hide the question of the browser."""
    page = open_page("#/settings/veil-as-an-app", expect="ERR_")
    wait_for(
        lambda: page.evaluate(
            "navigator.serviceWorker.ready.then(helper => helper.active?.state === 'activated')"
        )
    )
    page.reload()
    (helper,) = [worker for worker in page.context.service_workers if "/worker.js" in worker.url]
    helper.evaluate("self.fetch = () => Promise.reject(new TypeError('The certificate is not valid.')); 0")
    page.reload()
    expect(page.get_by_role("heading", name="Veil cannot be reached")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    page.get_by_role("button", name="Confirm the connection").click()
    expect(page.get_by_role("heading", name="Veil as an app")).to_be_visible()


@pytest.mark.parametrize("busy", [False, True])
def test_the_owner_can_restart_veil(open_page: OpenPage, filled: Application, monkeypatch: pytest.MonkeyPatch, busy: bool) -> None:  # fmt: skip
    restarts: list[bool] = []
    monkeypatch.setattr(filled, "start_again", lambda: restarts.append(True))
    page = open_page("#/settings/advanced")
    if busy:
        page.route("**/api/update", lambda route: route.fulfill(json={**route.fetch().json(), "busy": True}))
    page.get_by_role("button", name="Restart Veil").click()
    dialog = page.get_by_role("dialog", name="Restart Veil?")
    expect(dialog).to_contain_text("would stop it" if busy else "continue by themselves")
    dialog.get_by_role("button", name="Cancel").click()
    assert not restarts
    page.get_by_role("button", name="Restart Veil").click()
    dialog.get_by_role("button", name="Restart", exact=True).click()
    expect(page.get_by_role("heading", name="Veil is restarting")).to_be_visible()
    assert restarts == [True]
