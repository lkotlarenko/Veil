# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Drop in a real browser: two devices, bad connections, and every way to use it."""

from __future__ import annotations

import os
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
from tests.files import picture
from tests.helpers import wait_for
from veil.addons.drop import store as store_module
from veil.addons.drop.addon import DropAddon
from veil.addons.drop.store import DropStore
from veil.app import Application

expect = playwright.expect
DESKTOP = {"viewport": {"width": 1280, "height": 800}}
PHONE = {"viewport": {"width": 360, "height": 740}, "has_touch": True, "is_mobile": True}
SMALL_PHONE = {"viewport": {"width": 320, "height": 640}, "has_touch": True, "is_mobile": True}
DRAG = """([name, text]) => {
  const data = new DataTransfer();
  data.items.add(new File([text], name));
  for (const type of ['dragover', 'drop']) document.querySelector('h1').dispatchEvent(new DragEvent(type, { dataTransfer: data, bubbles: true, cancelable: true }));
}"""


@pytest.fixture
def store(filled: Application) -> DropStore:
    addon = filled.addons.addons["drop"]
    assert isinstance(addon, DropAddon)
    return addon.store


def file(name: str, data: bytes = b"data") -> dict[str, Any]:
    return {"name": name, "mimeType": "", "buffer": data}


def drop(page: Any, *files: dict[str, Any]) -> None:
    page.locator("input[type=file]").set_input_files(list(files))


def row(page: Any, name: str) -> Any:
    return page.locator(".drop-files > li").filter(has_text=name)


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_a_file_from_the_computer_is_on_the_phone_at_once(
    open_page: OpenPage, store: DropStore, theme: str
) -> None:
    computer = open_page("#/drop", color_scheme=theme, **DESKTOP)
    phone = open_page("#/drop", color_scheme=theme, **PHONE)
    for page in (computer, phone):
        expect(page.get_by_role("heading", name="Nothing here yet")).to_be_visible()
        assert page.evaluate(CHECK_DESIGN) == [], "empty"
    data = os.urandom(200_000)
    drop(computer, file("Letter to everyone.pdf", data), file("beach.png", picture(1)))
    for page in (computer, phone):
        expect(page.get_by_role("heading", name="2 files")).to_be_visible()
        expect(row(page, "Letter").get_by_text("200 KB")).to_be_visible()
        assert page.evaluate(CHECK_DESIGN) == [], "with files"
    with phone.expect_download() as download:
        phone.get_by_role("link", name="Download Letter to everyone.pdf").click()
    assert download.value.suggested_filename == "Letter to everyone.pdf"
    assert Path(download.value.path()).read_bytes() == data
    # And the other way round.
    drop(phone, file("from the phone.txt"))
    expect(row(computer, "from the phone.txt")).to_be_visible()
    phone.get_by_role("button", name="Delete beach.png").click()
    assert phone.evaluate(CHECK_DESIGN) == [], "question"
    phone.get_by_role("button", name="Delete", exact=True).click()
    expect(row(computer, "beach.png")).to_have_count(0)
    computer.get_by_role("button", name="Clear all").click()
    computer.get_by_role("button", name="Delete all").click()
    expect(phone.get_by_role("heading", name="Nothing here yet")).to_be_visible()
    assert list(store._folder.iterdir()) == []


def test_the_bar_of_a_small_phone_has_room_for_drop(open_page: OpenPage, filled: Application) -> None:
    drop_addon = filled.addons.addons["drop"]
    drop_addon.context.submit("save", {"files": [], "folder": "x"}, title="Shows the button for tasks")
    page = open_page("#/", **SMALL_PHONE)
    page.get_by_role("navigation", name="Main").get_by_role("link", name="Drop").click()
    expect(page.get_by_role("button", name="Drop files")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    lines = page.evaluate(
        "() => [...document.querySelectorAll('.rail .nav-item')].filter(item => item.checkVisibility()).map(item => item.scrollHeight <= item.clientHeight + 1)"
    )
    assert lines == [True] * 6


def test_a_page_from_another_device_is_only_ever_a_download(open_page: OpenPage, store: DropStore) -> None:
    page = open_page("#/drop")
    drop(page, file("trap.html", b"<script>document.title = 'taken over'</script>"))
    link = page.get_by_role("link", name="Download trap.html")
    expect(link).to_be_visible()
    address = link.evaluate("element => element.href")
    with page.expect_download() as download:
        page.evaluate("address => { location.href = address; }", address)
    assert download.value.suggested_filename == "trap.html"
    assert "taken over" not in page.title()


def test_large_files_go_in_parts_and_survive_bad_wifi(open_page: OpenPage, store: DropStore) -> None:
    page = open_page("#/drop", expect="Failed to load resource")
    data = os.urandom(store_module.PART * 2 + 1000)
    sent: list[str] = []

    def shaky(route: Any) -> None:
        sent.append(route.request.url.split("from=")[1].split("&")[0])
        if len(sent) == 2:
            route.abort("connectionreset")
        elif len(sent) == 4:
            route.fetch()  # It arrives, but the answer gets lost.
            route.abort("connectionreset")
        else:
            route.continue_()

    page.route("**/api/addons/drop/part/**", shaky)
    drop(page, file("film.mkv", data))
    expect(page.get_by_text("The connection was lost. Trying again…")).to_be_visible()
    expect(page.get_by_role("heading", name="1 file", exact=True)).to_be_visible(timeout=20_000)
    second, third = str(store_module.PART), str(store_module.PART * 2)
    assert sent == ["0", second, second, third], "only the lost part is sent again"
    (saved,) = store._folder.iterdir()
    assert saved.read_bytes() == data


def test_sending_can_be_stopped(open_page: OpenPage, store: DropStore) -> None:
    page = open_page("#/drop")
    held: list[Any] = []
    page.route(
        "**/api/addons/drop/part/**",
        lambda route: held.append(route) if "from=0" not in route.request.url else route.continue_(),
    )
    page.evaluate("() => { performance.now = () => 0; }")  # As if the first part took no time at all.
    drop(page, file("film.mkv", bytes(store_module.PART + 5)), file("second.txt"), file("third.txt"))
    expect(page.get_by_role("heading", name="Sending 3 files")).to_be_visible()
    wait_for(lambda: page.evaluate("1") and held)
    expect(page.get_by_text("8 MB of 8 MB").first).to_be_visible()
    expect(page.get_by_text("8 MB arriving")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == [], "sending"
    page.get_by_role("button", name="Stop sending film.mkv").click()
    expect(page.get_by_role("heading", name="2 files", exact=True)).to_be_visible()
    expect(page.get_by_text("arriving")).to_have_count(0)
    assert len(list(store._folder.iterdir())) == 2
    assert sorted(entry["name"] for entry in store.public()["files"]) == ["second.txt", "third.txt"]


def test_stopping_at_the_last_moment_only_stops_that_file(open_page: OpenPage, store: DropStore) -> None:
    page = open_page("#/drop")
    held: list[Any] = []

    def hold_first(route: Any) -> None:
        if held:
            route.continue_()
        else:
            held.append(route)

    page.route("**/api/addons/drop/finish", hold_first)
    # Veil completes the file before it hears that nobody wants it any more.
    page.route("**/api/addons/drop/cancel", lambda route: route.fulfill(json={"ok": True}))
    drop(page, file("first.txt"), file("second.txt"), file("third.txt"))
    wait_for(lambda: page.evaluate("1") and held)
    page.get_by_role("button", name="Stop sending first.txt").click()
    held[0].continue_()
    expect(row(page, "second.txt")).to_be_visible()
    expect(row(page, "third.txt")).to_be_visible()
    expect(row(page, "first.txt")).to_have_count(0)
    assert sorted(entry["name"] for entry in store.public()["files"]) == ["second.txt", "third.txt"]


def test_the_meter_and_full_drop_are_explained(open_page: OpenPage, store: DropStore) -> None:
    store._capacity = lambda place: 1_000_000
    page = open_page("#/drop", expect="Failed to load resource")
    drop(page, file("a.bin", bytes(640_000)))
    expect(page.get_by_text("640 KB of 1 MB used")).to_be_visible()
    meter = page.get_by_role("progressbar", name="Used room in Drop")
    assert meter.evaluate("element => element.value / element.max") == 0.64
    drop(page, file("b.bin", bytes(400_000)), file("c.bin", bytes(300_000)))
    expect(page.get_by_text("940 KB of 1 MB used")).to_be_visible()
    expect(page.get_by_text("There is not enough room left in Drop.")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == [], "failed"
    page.get_by_role("button", name="Delete a.bin").click()
    page.get_by_role("button", name="Delete", exact=True).click()
    expect(row(page, "a.bin")).to_have_count(0)
    page.get_by_role("button", name="Try again").click()
    expect(page.get_by_text("700 KB of 1 MB used")).to_be_visible()


def test_files_can_be_dragged_onto_the_page(open_page: OpenPage) -> None:
    page = open_page("#/drop")
    expect(page.get_by_role("button", name="Drop files")).to_be_visible()
    page.evaluate(DRAG, ["dragged.txt", "text"])
    expect(row(page, "dragged.txt")).to_be_visible()
    assert page.evaluate("document.querySelector('.drop-zone').className") == "drop-zone"


def test_files_keep_going_while_the_owner_does_something_else(open_page: OpenPage, store: DropStore) -> None:
    page = open_page("#/drop")
    held: list[Any] = []
    page.route("**/api/addons/drop/part/**", held.append)
    drop(page, file("slow.txt"))
    expect(page.get_by_role("heading", name="Sending 1 file")).to_be_visible()
    wait_for(lambda: page.evaluate("1") and held)
    page.evaluate("location.hash = '#/settings/addons'")
    card = page.locator(".card").filter(has=page.get_by_role("switch", name="Drop", exact=True))
    card.get_by_text("Settings of Drop").click()
    card.get_by_role("button", name="7 days").click()
    assert page.evaluate(CHECK_DESIGN) == [], "settings"
    card.get_by_role("button", name="Save").click()
    expect(page.get_by_text("Saved.")).to_be_visible()
    held[0].continue_()
    page.evaluate("location.hash = '#/drop'")
    expect(row(page, "slow.txt")).to_be_visible()
    expect(page.get_by_text("Deleted in 7 days")).to_be_visible()


def test_the_room_has_buttons_and_a_free_choice(open_page: OpenPage, filled: Application) -> None:
    page = open_page("#/drop", expect="Failed to load resource", **PHONE)
    settings = filled.addons.addons["drop"].context.settings
    page.get_by_role("button", name="Drop settings").click()
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_role("button", name="2 GB")).to_have_attribute("aria-pressed", "true")
    dialog.get_by_role("button", name="Other").click()
    dialog.get_by_role("spinbutton", name="Room on this computer in GB").fill("3")
    assert page.evaluate(CHECK_DESIGN) == [], "settings"
    dialog.get_by_role("button", name="Save").click()
    expect(page.get_by_text("of 3 GB used")).to_be_visible()
    assert settings.get("capacity") == 3
    page.get_by_role("button", name="Drop settings").click()
    expect(dialog.get_by_role("spinbutton", name="Room on this computer in GB")).to_have_value("3")
    dialog.get_by_role("spinbutton", name="Room on this computer in GB").fill("10000")
    dialog.get_by_role("button", name="Save").click()
    expect(dialog.get_by_role("alert")).to_contain_text("The disk of this computer")


@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_pictures_go_on_to_other_addons(
    open_page: OpenPage, filled: Application, tmp_path: Path, size: dict[str, Any]
) -> None:
    page = open_page("#/drop", **size)
    drop(page, file("sunset.png", picture(3)), file("plan.xyz"))
    expect(row(page, "sunset.png")).to_be_visible()
    expect(page.get_by_role("button", name="Use plan.xyz")).to_have_count(0)
    page.get_by_role("button", name="Use sunset.png").click()
    dialog = page.get_by_role("dialog")
    for action in ("Save to a folder", "Make smaller", "Change the format", "Edit"):
        expect(dialog.get_by_role("button", name=action).first).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == [], "choices"
    dialog.get_by_role("button", name="Save to a folder").click()
    expect(page.get_by_text("Saved in “media / Dropped”.")).to_be_visible()
    assert (tmp_path / "media" / "Dropped" / "sunset.png").read_bytes() == picture(3)
    page.get_by_role("button", name="Use sunset.png").click()
    dialog.get_by_role("button", name="Change the format").click()
    expect(page.get_by_text("1 file, ")).to_be_visible()
    expect(page.get_by_text("sunset.png")).to_be_visible()
    page.get_by_role("button", name="WebP").click()
    page.get_by_role("button", name="Convert", exact=True).click()
    expect(page.get_by_role("heading", name="Finished")).to_be_visible()
    assert (tmp_path / "media" / "Converted" / "sunset.webp").is_file()


def test_a_file_can_still_be_opened_after_others_arrived(open_page: OpenPage, store: DropStore) -> None:
    page = open_page("#/drop")
    drop(page, file("first.png", picture(1)))
    expect(row(page, "first.png")).to_be_visible()
    page.evaluate("() => { document.querySelector('.drop-files > li').dataset.old = 'yes'; }")
    drop(page, file("second.png", picture(2)), file("notes.txt"))
    expect(page.get_by_role("heading", name="3 files")).to_be_visible()
    expect(page.locator("li[data-old]")).to_have_count(1)  # The row is the same as before.
    page.get_by_role("button", name="Open first.png").click()
    viewer = page.get_by_role("dialog", name="Viewer")
    expect(viewer.get_by_text("first.png")).to_be_visible()
    page.keyboard.press("Escape")
    expect(viewer).to_have_count(0)
    page.get_by_role("button", name="Open second.png").click()
    expect(viewer.get_by_text("second.png")).to_be_visible()


def test_drop_works_with_a_gamepad(open_page: OpenPage, store: DropStore) -> None:
    page = open_page("#/drop")
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    expect(page.get_by_role("heading", name="Nothing here yet")).to_be_visible()
    drop(page, *[file(f"file {number:02}.txt") for number in range(14)], file("beach.png", picture(1)))
    expect(page.get_by_role("heading", name="15 files", exact=True)).to_be_visible()
    pad = Pad(page)
    pad.press("UP")
    pad.go_to("Search by name")
    pad.press("A")
    pad.type("beach")
    pad.press("START")
    expect(page.locator(".drop-files > li")).to_have_count(1)
    pad.go_to("Open beach.png", ("DOWN",))
    pad.go_to("Use beach.png", ("RIGHT",))
    pad.go_to("Download beach.png", ("RIGHT",))
    with page.expect_download() as download:
        pad.press("A")
    assert download.value.suggested_filename == "beach.png"
    pad.go_to("Delete beach.png", ("RIGHT",))
    pad.press("A")
    pad.walk_to("Delete")
    pad.press("A")
    expect(page.get_by_text("Nothing matches.")).to_be_visible()
    assert pad.focused() != "nothing"
    pad.go_to("Drop settings", ("UP",))
    pad.press("A")
    pad.walk_to("5 GB")
    pad.press("A", "B")
    expect(page.get_by_role("dialog")).to_have_count(0)


def test_the_focus_stays_on_the_page_when_a_file_has_arrived(open_page: OpenPage) -> None:
    page = open_page("#/drop")
    held: list[Any] = []
    page.route("**/api/addons/drop/part/**", held.append)
    drop(page, file("one.txt"), file("two.txt"))
    page.get_by_role("button", name="Stop sending one.txt").focus()
    wait_for(lambda: page.evaluate("1") and held)
    held[0].continue_()
    expect(page.get_by_role("button", name="Stop sending two.txt")).to_be_focused()
    wait_for(lambda: page.evaluate("1") and len(held) == 2)
    held[1].continue_()
    expect(page.get_by_role("button", name="Drop files")).to_be_focused()


def test_an_open_list_keeps_its_place_when_another_device_adds_something(
    open_page: OpenPage, store: DropStore
) -> None:
    page, other = open_page("#/drop"), open_page("#/drop")
    drop(page, file("one.txt"), file("two.txt"))
    expect(row(page, "two.txt")).to_be_visible()
    link = page.get_by_role("link", name="Download one.txt")
    link.focus()
    drop(other, file("three.txt"))
    expect(row(page, "three.txt")).to_be_visible()
    expect(link).to_be_focused()
