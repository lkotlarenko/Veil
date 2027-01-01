# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Connecting a cloud in a real browser, and Drop that keeps its files there."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

from tests.browser import (  # type: ignore[attr-defined]
    CHECK_DESIGN,
    FAKE_PAD,
    OpenPage,
    Pad,
    playwright,
)
from tests.captions import VisionServer
from tests.helpers import wait_for
from tests.storage_servers import BUCKET, DAV, KEY, PASSWORD, S3, SECRET, USER, Storage
from tests.test_drop import drop_of
from tests.test_ui_drop import DESKTOP, PHONE, SMALL_PHONE, drop, file, row
from veil.app import Application

expect = playwright.expect
FAULTS = "Failed to load resource"


@pytest.fixture
def storage(filled: Application) -> Iterator[Storage]:
    server = Storage()
    filled.services.client = server.client()
    yield server
    server.close()


def field(dialog: Any, name: str) -> Any:
    return dialog.get_by_label(name, exact=True)


@pytest.mark.parametrize("size", [DESKTOP, PHONE, SMALL_PHONE], ids=["desktop", "phone", "small"])
def test_a_device_at_home_is_connected_step_by_step(open_page: OpenPage, filled: Application, storage: Storage, size: dict[str, Any]) -> None:  # fmt: skip
    page = open_page("#/settings/services", expect=FAULTS, **size)
    expect(page.get_by_text("Nothing is connected. Veil works without it.")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == [], "empty"
    page.get_by_role("button", name="Connect a service").click()
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_role("button")).not_to_have_count(0)
    assert page.evaluate(CHECK_DESIGN) == [], "kinds"
    dialog.get_by_role("button", name="MinIO or another server at home").click()
    expect(dialog.get_by_role("switch", name="This device is in my home network")).to_be_checked()
    expect(field(dialog, "Name")).to_have_value("MinIO or another server at home")
    field(dialog, "Name").fill("Box in the hall")
    field(dialog, "Address").fill(S3["url"])
    field(dialog, "Bucket").fill(BUCKET)
    field(dialog, "Access key").fill(KEY)
    field(dialog, "Secret key").fill("wrong")
    dialog.get_by_role("button", name="Test connection").click()
    expect(dialog.get_by_text("The secret key does not fit. Copy it again, without spaces.")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == [], "a wrong key"
    field(dialog, "Secret key").fill(SECRET)
    dialog.get_by_role("button", name="Test connection").click()
    expect(dialog.get_by_text("It works.")).to_be_visible()
    expect(dialog.get_by_role("button", name="Test connection")).to_be_focused()
    plain = dialog.get_by_role("switch", name="Allow a connection without encryption")
    plain.check()
    expect(dialog.get_by_text("others in your network can read what Veil sends")).to_be_visible()
    plain.uncheck()
    dialog.get_by_role("button", name="Save").click()
    expect(dialog).to_be_hidden()
    card = page.get_by_role("listitem").filter(has_text="Box in the hall")
    expect(card.get_by_text("Nothing uses it yet.")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == [], "one service"
    # The key is not in the page any more, and can stay as it is.
    card.get_by_role("button", name="Change").click()
    expect(field(dialog, "Secret key")).to_have_value("")
    assert SECRET not in page.content()
    field(dialog, "Name").fill("Box in the kitchen")
    dialog.get_by_role("button", name="Save").click()
    card = page.get_by_role("listitem").filter(has_text="Box in the kitchen")
    card.get_by_role("button", name="Test connection").click()
    expect(page.get_by_text("Box in the kitchen works.")).to_be_visible()
    card.get_by_role("button", name="Remove").click()
    dialog.get_by_role("button", name="Remove").click()
    expect(page.get_by_text("Nothing is connected. Veil works without it.")).to_be_visible()
    expect(page.get_by_role("button", name="Connect a service")).to_be_focused()


def test_another_kind_and_all_open_pages(open_page: OpenPage, filled: Application, storage: Storage) -> None:
    other = open_page("#/settings/services", **DESKTOP)
    page = open_page("#/settings/services", **DESKTOP)
    page.get_by_role("button", name="Connect a service").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_role("button", name="Nextcloud Make").click()
    assert dialog.get_by_role("switch", name="Allow a connection without encryption").is_hidden()
    dialog.get_by_role("switch", name="This device is in my home network").check()
    for name, value in (("Address", DAV["url"]), ("Name", "Family cloud"), ("App password", PASSWORD)):
        dialog.get_by_label(name, exact=True).first.fill(value)
    dialog.get_by_label("Name", exact=True).nth(1).fill(USER)
    dialog.get_by_role("button", name="Save").click()
    expect(other.get_by_role("heading", name="Family cloud")).to_be_visible()


def test_a_service_is_connected_with_a_gamepad(open_page: OpenPage, storage: Storage) -> None:
    page = open_page("#/settings/services", **DESKTOP)
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    expect(page.get_by_role("button", name="Connect a service")).to_be_visible()
    pad = Pad(page)
    pad.walk_to("Connect a service")
    pad.press("A")
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_text("What would you like to connect?")).to_be_visible()
    pad.press("DOWN")
    pad.press("A")
    expect(dialog.get_by_role("button", name="Test connection")).to_be_visible()
    pad.press("B")
    expect(dialog).to_be_hidden()


@pytest.mark.parametrize("size", [DESKTOP, SMALL_PHONE], ids=["desktop", "small"])
def test_drop_keeps_its_files_at_a_service(open_page: OpenPage, filled: Application, storage: Storage, size: dict[str, Any]) -> None:  # fmt: skip
    filled.services.save("s3", "Family cloud", S3)
    page = open_page("#/drop", expect=FAULTS, **size)
    expect(page.get_by_text("This computer", exact=True)).to_be_visible()
    page.get_by_role("button", name="Drop settings").click()
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_role("group", name="Space at the service")).to_be_hidden()
    place = dialog.get_by_label("Keep files", exact=True)
    expect(place.get_by_role("option")).to_have_count(2)
    place.select_option(label="Family cloud")
    expect(dialog.get_by_role("group", name="Space at the service")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == [], "settings"
    dialog.get_by_role("button", name="Save").click()
    expect(page.get_by_text("They are kept at Family cloud.")).to_be_visible()
    expect(page.get_by_text("of 10 GB used")).to_be_visible()
    # Without a connection, the file waits.
    storage.trouble = lambda method, path: 503
    drop(page, file("plan.txt", b"hello"))
    expect(row(page, "plan.txt").get_by_text("Waits for Family cloud")).to_be_visible()
    expect(page.get_by_text("Until it works, the files wait on this computer.")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == [], "no connection"
    storage.trouble = lambda method, path: None
    page.get_by_role("button", name="Try again").click()
    expect(row(page, "plan.txt").get_by_text("At Family cloud")).to_be_visible()
    expect(page.get_by_text("Until it works, the files wait on this computer.")).to_be_hidden()
    store = drop_of(filled).store
    store.cloud.drop_copies(everything=True)
    with page.expect_download() as arriving:
        row(page, "plan.txt").get_by_role("link", name="Download plan.txt").click()
    assert arriving.value.path().read_bytes() == b"hello"
    # Another tool needs it here.
    page.get_by_role("button", name="Use plan.txt").click()
    expect(page.get_by_role("dialog").get_by_role("button").first).to_be_visible()
    wait_for(lambda: store._rows()[0]["here"] == 1)
    page.keyboard.press("Escape")
    # It tells which tool uses the service.
    page.evaluate("location.hash = '#/settings/services'")
    expect(page.get_by_text("Used by Drop.")).to_be_visible()
    page.get_by_role("button", name="Remove").click()
    page.get_by_role("dialog").get_by_role("button", name="Remove").click()
    expect(
        page.get_by_text("Drop still uses this service. Choose something else there first.")
    ).to_be_visible()


def test_the_way_from_drop_to_a_new_service(open_page: OpenPage) -> None:
    page = open_page("#/drop", **DESKTOP)
    page.get_by_role("button", name="Drop settings").click()
    page.get_by_role("dialog").get_by_role("link", name="Connect a cloud or a device at home").click()
    expect(page.get_by_role("button", name="Connect a service")).to_be_visible()
    expect(page.get_by_role("dialog")).to_have_count(0)


@pytest.mark.parametrize("size", [DESKTOP, SMALL_PHONE], ids=["desktop", "small"])
def test_a_program_on_this_computer(open_page: OpenPage, filled: Application, size: dict[str, Any]) -> None:
    eyes = VisionServer()
    filled.services.client = eyes.client()
    try:
        page = open_page("#/settings/services", expect=FAULTS, **size)
        page.get_by_role("button", name="Connect a service").click()
        dialog = page.get_by_role("dialog")
        dialog.get_by_role("region", name="Picture descriptions").get_by_role(
            "button", name="Program on this computer"
        ).click()
        here = dialog.get_by_role("switch", name="This program runs on this computer")
        home = dialog.get_by_role("switch", name="This device is in my home network")
        expect(here).to_be_checked()
        expect(home).to_be_hidden()
        assert page.evaluate(CHECK_DESIGN) == []
        field(dialog, "Model").fill("eyes")
        here.uncheck()
        expect(home).to_be_visible()
        dialog.get_by_role("button", name="Test connection").click()
        expect(dialog.get_by_text("begins with http://")).to_be_visible()
        assert not eyes.asked
        here.check()
        dialog.get_by_role("button", name="Test connection").click()
        expect(dialog.get_by_text("It works.")).to_be_visible()
        dialog.get_by_role("button", name="Save").click()
        expect(page.get_by_text("http://localhost:11434/v1")).to_be_visible()
    finally:
        eyes.close()
