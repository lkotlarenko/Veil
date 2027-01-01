# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The bell, the list behind it, the settings, and messages of the browser, in a real browser."""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any

import pytest

from tests.browser import (  # type: ignore[attr-defined]
    CHECK_DESIGN,
    FAKE_PAD,
    OpenPage,
    Pad,
    playwright,
)
from tests.conftest import Screen
from tests.helpers import wait_for
from tests.test_ui_bar import FITS
from veil.app import Application
from veil.core.notifications.notes import DONE, Note

expect = playwright.expect
WATCHED = "veil-watched"  # The lock of a page that somebody can see.
DESKTOP: dict[str, Any] = {"viewport": {"width": 1366, "height": 768}}
PHONE: dict[str, Any] = {"viewport": {"width": 320, "height": 640}, "has_touch": True, "is_mobile": True}
FAULTS = "status of 4"  # The browser writes refused requests down.
# Pages of a test are always in front. This lets them believe that somebody looks at something else.
AWAY = """away => { Object.defineProperty(document, 'hidden', { configurable: true, get: () => away });
  document.dispatchEvent(new Event('visibilitychange')); }"""
# The small browser of these tests has no screen for messages and always says "denied". This one remembers them.
SHOWS = """(() => { const known = () => JSON.parse(localStorage.getItem('test.shown') || '[]');
  const keep = all => localStorage.setItem('test.shown', JSON.stringify(all));
  Object.defineProperty(Notification, 'permission', { configurable: true, get: () => localStorage.getItem('test.allowed') || 'default' });
  Notification.requestPermission = async () => { localStorage.setItem('test.allowed', 'granted'); return 'granted'; };
  window.shown = 0;
  ServiceWorkerRegistration.prototype.showNotification = async (title, { body, tag, data }) => { window.shown += 1; keep([...known().filter(item => item.tag !== tag), { title, body, tag, data }]); };
  ServiceWorkerRegistration.prototype.getNotifications = async () => known().map(item => ({ ...item, close: () => keep(known().filter(other => other.tag !== item.tag)) }));
})()"""
OUTSIDE = """async () => (await (await navigator.serviceWorker.getRegistration('/shell/alerts-worker.js'))?.getNotifications() || [])
  .map(item => [item.title, item.body, item.tag, item.data.place])"""


def look(page: Any, name: str) -> None:
    """Keep a picture for people, if somebody wants them."""
    if folder := os.environ.get("SHOTS"):
        page.screenshot(path=Path(folder) / f"notifications-{name}.png")


def say(veil: Application, title: str, text: str = "", private: str = "", **options: Any) -> None:
    veil.notifications.notify("veil", Note("backups", title, text, private, **{"path": "settings/backup", **options}))  # fmt: skip


@pytest.fixture
def on(filled: Application) -> Application:
    filled.notifications.change({"on": True, "host": False})
    return filled


def bell(page: Any) -> Any:
    return page.get_by_role("navigation", name="Main").get_by_role("button", name="Alerts")


def card(page: Any, title: str) -> Any:
    return page.locator("section.card").filter(has=page.get_by_role("heading", name=title, exact=True))


def test_there_is_no_bell_until_somebody_wants_it(open_page: OpenPage, filled: Application) -> None:
    page = open_page("#/settings/notifications", **DESKTOP)
    switch = page.get_by_role("switch", name="Notifications", exact=True)
    expect(switch).not_to_be_checked()
    expect(bell(page)).to_have_count(0)
    expect(page.locator("section.card")).to_have_count(1)  # Nothing else to decide yet.
    switch.click()
    expect(bell(page)).to_be_visible()
    expect(switch).to_be_focused()
    for title in ("Delivery", "Notification types", "Quiet times"):
        expect(card(page, title)).to_be_visible()
    assert filled.notifications.on
    switch.click()
    expect(bell(page)).to_have_count(0)
    expect(page.locator("section.card")).to_have_count(1)


@pytest.mark.parametrize("device", ["desktop", "phone"])
def test_the_list(open_page: OpenPage, on: Application, device: str) -> None:
    say(on, "An automatic backup did not work", "Veil tries again.", "The bucket does not answer.")
    on.notifications.notify("veil", Note("backups", "Time for your medicine", actions=(DONE,)))
    page = open_page(**(PHONE if device == "phone" else DESKTOP))
    expect(bell(page)).to_have_text("Alerts2")
    bell(page).click()
    dialog = page.get_by_role("dialog", name="Notifications")
    expect(dialog.locator("[data-note]")).to_have_count(2)
    expect(dialog.get_by_text("The bucket does not answer.")).to_be_visible()
    look(page, f"list-{device}")
    assert page.evaluate(CHECK_DESIGN) == []
    expect(bell(page).locator(".sign")).to_be_hidden()  # Somebody has seen them.
    assert on.notifications.public()["new"] == 0

    dialog.get_by_role("button", name="Snooze: Time for your medicine").click()
    expect(dialog.get_by_role("button", name="10 minutes")).to_be_focused()
    look(page, f"snooze-{device}")
    assert page.evaluate(CHECK_DESIGN) == []
    dialog.get_by_role("button", name="1 hour").click()
    expect(dialog.get_by_role("heading", name="Later")).to_be_visible()
    assert sorted(bool(note["returns"]) for note in on.notifications.public()["notes"]) == [False, True]

    dialog.get_by_role("link", name="Open: An automatic backup").click()
    expect(dialog).to_have_count(0)
    expect(page.get_by_role("heading", name="Make a backup")).to_be_visible()
    bell(page).click()
    dialog.get_by_role("button", name="Clear all").click()
    expect(dialog.get_by_text("Nothing new.")).to_be_visible()
    expect(dialog.get_by_role("link", name="Settings")).to_be_focused()
    assert on.notifications.public()["notes"] == []


@pytest.mark.parametrize("contrast", ["normal", "high"])
def test_the_list_in_the_dark(open_page: OpenPage, on: Application, contrast: str) -> None:
    say(on, "An automatic backup did not work", "Veil tries again.", "a-long-name-without-any-space-in-it-at-all-and-longer.tar.gz")  # fmt: skip
    page = open_page(**PHONE, color_scheme="dark")
    page.evaluate("look => localStorage.setItem('veil.prefs', JSON.stringify(look))", {"contrast": contrast, "textSize": 150})  # fmt: skip
    page.reload()
    bell(page).click()
    dialog = page.get_by_role("dialog", name="Notifications")
    dialog.get_by_role("button", name="Snooze: An automatic").click()
    expect(dialog.get_by_role("button", name="10 minutes")).to_be_focused()
    look(page, f"dark-{contrast}")
    assert page.evaluate(CHECK_DESIGN) == []


def test_the_focus_goes_on_to_the_next_one(open_page: OpenPage, on: Application) -> None:
    for number in range(3):
        say(on, f"Note {number}")
    page = open_page(**DESKTOP)
    bell(page).press("Enter")
    dialog = page.get_by_role("dialog", name="Notifications")
    titles = dialog.locator("[data-note] strong").all_text_contents()
    first = dialog.get_by_role("button", name=f"Clear: {titles[0]}")
    first.focus()
    page.keyboard.press("Enter")
    expect(first).to_have_count(0)
    assert page.evaluate("document.activeElement.closest('[data-note] , dialog').dataset.note !== undefined")
    page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)
    expect(bell(page)).to_be_focused()


def test_all_devices_follow_each_other(open_page: OpenPage, on: Application) -> None:
    desk, phone = open_page(**DESKTOP), open_page(**PHONE)
    wait_for(lambda: len(on.events._subscriptions) == 2)
    say(on, "Something happened")
    for page in (desk, phone):
        expect(page.get_by_role("status").filter(has_text="Veil: Something happened")).to_be_visible()
        expect(bell(page)).to_have_text("Alerts1")
    bell(desk).click()
    dialog = desk.get_by_role("dialog", name="Notifications")
    expect(dialog.locator("[data-note]")).to_have_count(1)
    expect(bell(phone)).to_have_text("Alerts")
    bell(phone).click()
    say(on, "Another one")  # While both lists are open.
    for page in (desk, phone):
        expect(page.locator("[data-note]")).to_have_count(2)
    phone.get_by_role("button", name="Clear all").click()
    expect(dialog.locator("[data-note]")).to_have_count(0)


def test_nothing_pops_up_while_it_is_quiet(open_page: OpenPage, on: Application) -> None:
    on.notifications.disturb("always")
    page = open_page(**DESKTOP)
    expect(bell(page)).to_be_visible()
    wait_for(lambda: len(on.events._subscriptions) == 1)
    say(on, "Something happened")
    expect(bell(page)).to_have_text("Alerts1")
    assert page.locator(".toast").count() == 0
    bell(page).click()
    expect(page.get_by_text("It is quiet time.")).to_be_visible()


def test_texts_of_others_stay_texts(open_page: OpenPage, on: Application) -> None:
    text = "<img src=x onerror=document.title='gone'><script>document.title='gone'</script>"
    page = open_page(**DESKTOP)
    expect(bell(page)).to_be_visible()
    wait_for(lambda: len(on.events._subscriptions) == 1)
    say(on, text, text, text)
    expect(page.locator(".toast")).to_contain_text("<img src=x")
    bell(page).click()
    expect(page.locator("[data-note]")).to_contain_text("<script>")
    assert page.locator("[data-note] img, .toast img").count() == 0 and page.title() == "Veil"


@pytest.mark.parametrize(("width", "size"), [(320, 100), (320, 150), (390, 130), (767, 100)])
def test_the_bar_still_fits(open_page: OpenPage, on: Application, width: int, size: int) -> None:
    on.addons.addons["drop"].context.submit("save", {"files": [], "folder": "x"}, title="Tasks")
    for number in range(12):
        say(on, f"Note {number}")
    page = open_page(**{**PHONE, "viewport": {"width": width, "height": 640}})
    page.evaluate(f"localStorage.setItem('veil.prefs', JSON.stringify({{ textSize: {size} }}))")
    page.reload()
    expect(bell(page)).to_have_text("Alerts9+")
    page.wait_for_timeout(500)
    assert page.evaluate(FITS) == []
    look(page, f"bar-{width}-{size}")


# --- The settings ---


@pytest.mark.parametrize("device", ["desktop", "phone"])
def test_the_settings(open_page: OpenPage, on: Application, screen: Screen, device: str) -> None:
    page = open_page("#/settings/notifications", expect=FAULTS, **(PHONE if device == "phone" else DESKTOP))
    what = card(page, "Notification types")
    expect(what.get_by_role("switch", name="Cards")).not_to_be_checked()
    what.get_by_role("switch", name="Cards").click()
    field = what.get_by_label("Time of the daily reminder")
    field.fill("25:00")
    what.get_by_role("button", name="Save").click()
    expect(what.get_by_role("alert").filter(has_text="time")).to_be_visible()
    field.fill("20:15")
    what.get_by_role("button", name="Save").click()
    expect(page.get_by_text("Saved.")).to_be_visible()
    assert on.addons.addons["cards"].context.settings.get("remind_at") == "20:15"

    daily = what.get_by_role("group", name="Daily reminder")
    daily.get_by_role("button", name="Only in the list").click()
    wait_for(lambda: ("cards", "daily") in on.notifications._store.calm())
    expect(daily.get_by_role("button", name="Only in the list")).to_have_attribute("aria-pressed", "true")
    page.reload()
    expect(daily.get_by_role("button", name="Only in the list")).to_have_attribute("aria-pressed", "true")
    daily.get_by_role("button", name="Pop up").click()
    wait_for(lambda: not on.notifications._store.calm())
    what.get_by_role("switch", name="Meds").click()
    supply = what.get_by_role("group", name="Running low")
    supply.get_by_role("button", name="Off", exact=True).click()
    wait_for(lambda: not on.notifications.wants("meds", "supply") and on.notifications.wants("meds", "dose"))

    quiet = card(page, "Quiet times")
    quiet.get_by_role("button", name="Nothing", exact=True).click()
    wait_for(lambda: on.notifications.options()["gaming"] == "nothing")
    quiet.get_by_role("switch", name="Quiet hours").click()
    quiet.get_by_label("Quiet from").fill("21:30")
    quiet.get_by_role("button", name="Save").click()
    wait_for(lambda: on.notifications.options()["from"] == "21:30")
    quiet.get_by_role("button", name="1 hour").click()
    expect(quiet.get_by_role("button", name="Until", exact=False).first).to_have_attribute("aria-pressed", "true")  # fmt: skip
    assert time.time() + 3000 < on.notifications.options()["disturb"] < time.time() + 3700
    quiet.get_by_role("button", name="Off", exact=True).click()
    wait_for(lambda: on.notifications.options()["disturb"] == 0)

    where = card(page, "Delivery")
    send = where.get_by_role("button", name="Send a test notification")
    send.click()
    expect(where.get_by_role("status")).to_contain_text("Messages on the computer are off.")
    where.get_by_role("switch", name="Messages on the computer that runs Veil").click()
    wait_for(lambda: on.notifications.options()["host"])
    send.click()
    expect(where.get_by_role("status")).to_contain_text("accepted the message")
    assert len(screen.shown) == 1
    screen.problem = "This computer did not show the message. No one is logged in."
    send.click()
    expect(where.get_by_role("status")).to_contain_text("No one is logged in.")
    look(page, f"settings-{device}")
    edges = page.evaluate("() => [...document.querySelectorAll('section.card [role=switch]')].map(item => Math.round(item.getBoundingClientRect().right))")  # fmt: skip
    assert len(set(edges)) == 1, "All switches are in one column."
    if os.environ.get("SHOTS"):
        page.screenshot(path=Path(os.environ["SHOTS"]) / f"notifications-settings-{device}-all.png", full_page=True)  # fmt: skip
    assert page.evaluate(CHECK_DESIGN) == []


def test_somebody_who_types_is_not_disturbed(open_page: OpenPage, on: Application) -> None:
    on.notifications.change({"quiet": True})
    page = open_page("#/settings/notifications", **DESKTOP)
    field = card(page, "Quiet times").get_by_label("Quiet from")
    field.fill("2")
    on.notifications.change({"to": "06:10"})
    on.notifications.change({"details": False})
    expect(page.get_by_role("switch", name="Show details")).not_to_be_checked()
    expect(field).to_have_value("2")
    expect(field).to_be_focused()


def test_everything_with_a_gamepad(open_page: OpenPage, filled: Application) -> None:
    page = open_page("#/settings/notifications", **DESKTOP)
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    expect(page.get_by_role("switch", name="Notifications", exact=True)).to_be_visible()
    pad = Pad(page)
    for _ in range(40):  # The link to this part has the same name.
        if page.evaluate("document.activeElement.matches('[role=switch]')"):
            break
        pad.press("RIGHT")
    pad.press("A")
    expect(card(page, "Quiet times")).to_be_visible()
    pad.walk_to("Quiet hours")
    pad.press("A")
    expect(page.get_by_label("Quiet from")).to_be_visible()
    wait_for(lambda: filled.notifications.options()["quiet"])
    filled.notifications.change({"quiet": False, "host": False})
    say(filled, "First", key="first")
    say(filled, "Second", key="second", actions=(DONE,))
    expect(bell(page)).to_have_text("Alerts2")
    pad.go_to("Alerts", ("LEFT", "DOWN", "UP"))
    pad.press("A")
    dialog = page.get_by_role("dialog", name="Notifications")
    expect(dialog.locator("[data-note]")).to_have_count(2)
    pad.walk_to("Snooze: First")
    pad.press("A")
    pad.walk_to("1 hour")
    pad.press("A")
    expect(dialog.get_by_role("heading", name="Later")).to_be_visible()
    pad.walk_to("Clear all")
    pad.press("A")
    expect(dialog.locator("[data-note]")).to_have_count(0)
    pad.press("B")
    expect(dialog).to_have_count(0)


# --- Messages of the browser ---


def allow(page: Any) -> None:
    page.context.add_init_script(SHOWS)
    page.reload()
    switch = page.get_by_role("switch", name="Messages in this browser")
    switch.click()
    expect(switch).to_be_checked()
    page.wait_for_function("async () => !!(await navigator.serviceWorker.getRegistration('/shell/alerts-worker.js'))?.active")  # fmt: skip


def outside(page: Any) -> list[list[str]]:
    return list(page.evaluate(OUTSIDE))


def test_messages_of_the_browser_only_appear_while_nobody_looks(open_page: OpenPage, on: Application) -> None:
    page = open_page("#/settings/notifications", **DESKTOP)
    assert page.evaluate("navigator.serviceWorker.getRegistrations().then(all => all.length)") == 0
    allow(page)
    say(on, "Seen", key="a")
    expect(page.locator(".toast").filter(has_text="Seen")).to_be_visible()
    assert outside(page) == []
    page.evaluate(AWAY, True)
    page.wait_for_timeout(300)
    say(on, "Missed", "A text", "Private", key="b")
    wait_for(lambda: len(outside(page)) == 1)
    ((title, body, tag, place),) = outside(page)
    assert (title, body, place) == ("Veil", "Missed: A text", "settings/backup") and tag
    on.notifications.clear()  # On another device.
    wait_for(lambda: outside(page) == [])
    on.notifications.disturb("always")
    say(on, "Quiet", key="c")
    page.wait_for_timeout(300)
    assert outside(page) == []


def test_an_old_list_never_takes_back_a_new_message(open_page: OpenPage, on: Application) -> None:
    page = open_page("#/settings/notifications", **DESKTOP)
    allow(page)
    before = set(on.events._subscriptions)
    page.evaluate(AWAY, True)
    unseen = f"navigator.locks.query().then(all => !all.held.some(lock => lock.name === '{WATCHED}'))"
    # The connection of the page that could be seen ends a little later than the new one begins, or the other way round.
    wait_for(lambda: page.evaluate(unseen) and len(set(on.events._subscriptions) - before) == 1)
    say(on, "First", key="a")
    wait_for(lambda: len(outside(page)) == 1)
    page.wait_for_timeout(300)
    held: list[Any] = []
    page.route("**/api/notifications", lambda route: held.append((route, route.fetch())), times=1)
    on.events.publish("notifications", {})
    wait_for(lambda: page.evaluate("1") and held)
    say(on, "Second", key="b")
    wait_for(lambda: len(outside(page)) == 2)
    route, answer = held[0]  # It was written before the second message.
    route.fulfill(response=answer)
    page.wait_for_timeout(500)
    assert len(outside(page)) == 2
    on.notifications.clear()
    wait_for(lambda: outside(page) == [])


def test_many_tabs_show_a_message_once_and_only_one_stays_connected(
    open_page: OpenPage, on: Application
) -> None:
    first = open_page("#/settings/notifications", **DESKTOP)
    allow(first)
    tabs = [first, *(first.context.new_page() for _ in range(3))]
    for page in tabs[1:]:
        page.goto(first.url)
        expect(bell(page)).to_be_visible()
    for page in tabs[:3]:
        page.evaluate(AWAY, True)
    first.wait_for_timeout(300)
    say(on, "Someone looks at the last tab", key="a")
    expect(tabs[3].locator(".toast").filter(has_text="last tab")).to_be_visible()
    first.wait_for_timeout(200)
    assert outside(first) == []
    tabs[3].evaluate(AWAY, True)
    wait_for(lambda: len(on.events._subscriptions) == 1)
    say(on, "No one looks", key="b")
    wait_for(lambda: len(outside(first)) == 1)
    first.wait_for_timeout(200)
    assert sum(page.evaluate("window.shown") for page in tabs) == 1
    # The one that was connected is closed. Another one takes over.
    connected = next(page for page in tabs if page.evaluate("window.shown"))
    before = set(on.events._subscriptions)
    connected.close()
    left = [page for page in tabs if page is not connected]
    wait_for(lambda: len(on.events._subscriptions) == 1 and set(on.events._subscriptions) != before)
    say(on, "Still no one", key="c")
    wait_for(lambda: len(outside(left[0])) == 2)


def test_without_messages_a_page_in_the_background_is_not_connected(open_page: OpenPage, on: Application) -> None:  # fmt: skip
    page = open_page(**DESKTOP)
    wait_for(lambda: len(on.events._subscriptions) == 1)
    page.evaluate(AWAY, True)
    wait_for(lambda: len(on.events._subscriptions) == 0)
    page.evaluate(AWAY, False)
    wait_for(lambda: len(on.events._subscriptions) == 1)


def test_the_computer_and_its_browser_do_not_both_say_it(
    open_page: OpenPage, filled: Application, screen: Screen
) -> None:
    filled.notifications.change({"on": True})
    page = open_page("#/settings/notifications", **DESKTOP)
    allow(page)
    page.evaluate(AWAY, True)
    page.wait_for_timeout(300)
    say(filled, "Once")
    wait_for(lambda: len(screen.shown) == 1)
    page.wait_for_timeout(300)
    assert outside(page) == []


def test_switching_them_off_leaves_nothing(open_page: OpenPage, on: Application) -> None:
    page = open_page("#/settings/notifications", **DESKTOP)
    allow(page)
    page.get_by_role("button", name="Send a test notification").click()
    expect(page.get_by_text("This browser got one, too.")).to_be_visible()
    assert len(outside(page)) == 1
    page.get_by_role("switch", name="Messages in this browser").click()
    wait_for(lambda: page.evaluate("navigator.serviceWorker.getRegistrations().then(all => all.length)") == 0)
    assert page.evaluate("localStorage.getItem('veil.background')") is None


def test_a_browser_that_refuses_says_so(open_page: OpenPage, on: Application) -> None:
    page = open_page("#/settings/notifications", **DESKTOP)
    page.evaluate("() => { Object.defineProperty(Notification, 'permission', { configurable: true, get: () => 'denied' }); }")  # fmt: skip
    page.evaluate("location.hash = '#/settings/program'")
    page.evaluate("location.hash = '#/settings/notifications'")
    switch = page.get_by_role("switch", name="Messages in this browser")
    expect(switch).to_be_disabled()
    expect(page.get_by_text("This browser does not allow messages from Veil.")).to_be_visible()


def test_pressing_a_message_opens_its_place(open_page: OpenPage, on: Application) -> None:
    page = open_page("#/settings/notifications", **DESKTOP)
    allow(page)
    page.evaluate("() => { navigator.serviceWorker.dispatchEvent(new MessageEvent('message', { data: { veil: 'open', place: 'settings/backup' } })); }")  # fmt: skip
    expect(page.get_by_role("heading", name="Make a backup")).to_be_visible()
