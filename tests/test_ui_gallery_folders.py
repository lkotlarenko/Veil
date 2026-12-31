# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The folders of the Gallery in a real browser: by mouse, touch, keyboard and gamepad."""

from __future__ import annotations

import re
import threading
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
from veil.addons.gallery import disk
from veil.app import Application

expect = playwright.expect
DESKTOP = {"viewport": {"width": 1366, "height": 850}, "color_scheme": "light"}
PHONE = {"viewport": {"width": 320, "height": 740}, "has_touch": True, "is_mobile": True, "color_scheme": "dark"}  # fmt: skip
SIZES = pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
NIGHT = "Trips/Portugal 2024/Porto/Ribeira at night"


@pytest.fixture
def media(filled: Application, tmp_path: Path) -> Path:
    root = tmp_path / "media"
    for number, name in enumerate(
        ("Trips/a", "Trips/Portugal 2024/b", f"{NIGHT}/c", f"{NIGHT}/d", "Family/e")
    ):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / f"{name}.png").write_bytes(picture(number + 90, 80, 40))
    filled.addons.addons["gallery"].index.scan(lambda: None, lambda seen: None)  # type: ignore[attr-defined]
    return root


def folder(page: Any, name: str) -> Any:
    return page.get_by_role("button", name=re.compile(f"^{name}, "))


def where(page: Any) -> Any:
    return page.get_by_role("navigation", name="Current location")


def view(page: Any, name: str) -> Any:
    return page.get_by_role("navigation", name="View").get_by_role("link", name=name, exact=True)


def open_night(page: Any) -> None:
    for name in ("Trips", "Portugal 2024", "Porto", "Ribeira at night"):
        folder(page, name).click()
    expect(page.get_by_text("2 files", exact=True)).to_be_visible()


@SIZES
def test_folders_open_one_by_one(open_page: OpenPage, media: Path, size: dict[str, Any]) -> None:
    page = open_page("#/gallery", **size)
    expect(page.get_by_text("67 files", exact=True)).to_be_visible()
    view(page, "Folders").click()
    expect(page.get_by_text("3 folders · 60 files", exact=True)).to_be_visible()
    expect(folder(page, "Trips").locator("img")).to_have_count(4)
    open_night(page)
    expect(where(page).locator("[aria-current]")).to_have_text("Ribeira at night")
    assert page.evaluate(CHECK_DESIGN) == []
    page.reload()
    expect(page.get_by_text("2 files", exact=True)).to_be_visible()
    # Everything at once, and folders again, in the same place.
    page.go_back()
    expect(folder(page, "Ribeira at night")).to_be_visible()
    view(page, "All items").click()
    expect(page.locator(".tile:visible")).to_have_count(2)
    expect(view(page, "All items")).to_have_attribute("aria-current", "page")
    view(page, "Folders").click()
    expect(folder(page, "Ribeira at night")).to_be_visible()
    # The way back up, which has no room for every folder on a phone.
    if size is PHONE:
        page.get_by_role("button", name="Parent folders").click()
        page.get_by_role("dialog").get_by_role("button", name="Trips", exact=True).click()
    else:
        where(page).get_by_role("link", name="Trips", exact=True).click()
    expect(page.get_by_text("1 folder · 1 file", exact=True)).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_a_search_says_where_it_looks(open_page: OpenPage, media: Path) -> None:
    page = open_page("#/gallery/folders", **DESKTOP)
    folder(page, "Trips").click()
    expect(folder(page, "Portugal 2024")).to_be_visible()  # Opening a folder clears the search.
    page.get_by_role("searchbox").fill("png")
    expect(page.get_by_text("4 files in “Trips” and the folders inside it", exact=True)).to_be_visible()
    page.get_by_role("searchbox").fill("e.png")
    expect(
        page.get_by_text("There is nothing like this in “Trips” and the folders inside it.")
    ).to_be_visible()
    page.get_by_role("button", name="Show all files").click()
    expect(folder(page, "Portugal 2024")).to_be_visible()
    # A viewer opens and closes as everywhere, and other pages bring you back to the folder.
    page.get_by_role("button", name="a.png").click()
    expect(page.locator("dialog.viewer")).to_be_visible()
    page.keyboard.press("Escape")
    page.get_by_role("button", name="Saved", exact=True).click()
    expect(where(page)).to_be_hidden()
    page.get_by_role("button", name="All files", exact=True).click()
    expect(folder(page, "Portugal 2024")).to_be_visible()


@SIZES
def test_a_new_folder_is_made_and_taken_back(open_page: OpenPage, media: Path, size: dict[str, Any]) -> None:
    page = open_page("#/gallery/folders", expect="400", **size)
    folder(page, "Trips").click()
    make = page.get_by_role("button", name="New folder", exact=True)
    make.click()
    name = page.get_by_role("dialog").get_by_role("textbox")
    name.fill("../out")
    name.press("Enter")
    expect(page.get_by_role("dialog").get_by_role("alert")).to_be_visible()
    name.fill("Oslo")
    page.get_by_role("button", name="Create folder").click()
    expect(folder(page, "Oslo")).to_be_focused()
    assert (media / "Trips/Oslo").is_dir()
    folder(page, "Oslo").click()
    expect(page.get_by_text("This folder is empty")).to_be_visible()
    page.go_back()
    page.get_by_role("button", name="Undo").click()
    expect(folder(page, "Oslo")).to_have_count(0)
    wait_for(lambda: not (media / "Trips/Oslo").exists())
    assert not (media.parent / "out").exists()


@SIZES
def test_files_move_to_a_folder_of_the_tree_and_back(open_page: OpenPage, media: Path, size: dict[str, Any]) -> None:  # fmt: skip
    page = open_page("#/gallery/folders", **size)
    folder(page, "Trips").click()
    page.get_by_role("button", name="Select", exact=True).click()
    page.get_by_role("button", name="a.png").click()
    page.get_by_role("group", name="Selected files").get_by_role("button", name="More", exact=True).click()
    page.get_by_role("button", name="Move to a folder").click()
    box = page.get_by_role("dialog").last
    expect(box.get_by_role("treeitem", selected=True)).to_contain_text("Trips")
    box.get_by_role("treeitem", name=re.compile("^Family")).click()
    assert page.evaluate(CHECK_DESIGN) == []
    box.get_by_role("button", name="Move 1 file").click()
    wait_for((media / "Family/a.png").exists)
    page.get_by_role("button", name="Undo").click()
    wait_for((media / "Trips/a.png").exists)
    expect(page.get_by_role("button", name="a.png")).to_be_visible()
    assert not (media / "Family/a.png").exists()


def test_the_tree_works_by_keyboard(open_page: OpenPage, media: Path) -> None:
    page = open_page("#/gallery/folders", **DESKTOP)
    page.get_by_role("button", name="Folder tree").click()
    tree = page.get_by_role("tree")
    top = tree.get_by_role("treeitem", name=re.compile("^media"))
    expect(top).to_have_attribute("aria-selected", "true")
    top.focus()
    expect(top).to_have_attribute("aria-expanded", "true")
    trips = tree.get_by_role("treeitem", name=re.compile("^Trips"))
    expect(trips).to_have_attribute("aria-level", "2")
    page.keyboard.press("End")
    expect(trips).to_be_focused()
    page.keyboard.press("ArrowRight")
    expect(trips).to_have_attribute("aria-expanded", "true")
    portugal = tree.get_by_role("treeitem", name=re.compile("^Portugal"))
    expect(portugal).to_be_visible()
    page.keyboard.press("ArrowRight")
    expect(portugal).to_be_focused()
    page.keyboard.press("Enter")
    expect(where(page).locator("[aria-current]")).to_have_text("Portugal 2024")
    expect(portugal).to_be_focused()  # Opening a folder leaves the focus in the tree.
    page.keyboard.press("ArrowLeft")
    expect(trips).to_be_focused()
    page.keyboard.press("ArrowLeft")
    expect(portugal).to_have_count(0)
    page.keyboard.press("Home")
    expect(top).to_be_focused()
    assert tree.locator("[tabindex='0']").count() == 1
    # The device remembers the tree, and small windows have no room for it.
    page.reload()
    expect(tree).to_be_visible()
    page.set_viewport_size({"width": 700, "height": 800})
    expect(tree).to_be_hidden()


def test_folders_by_gamepad(open_page: OpenPage, media: Path) -> None:
    page = open_page("#/gallery/folders", **DESKTOP)
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    expect(folder(page, "Trips")).to_be_visible()
    pad = Pad(page)
    pad.press("DOWN")
    folder(page, "Trips").focus()
    pad.press("A")
    expect(folder(page, "Portugal 2024")).to_be_focused()
    pad.press("A")
    expect(folder(page, "Porto")).to_be_focused()
    pad.press("B")
    expect(folder(page, "Portugal 2024")).to_be_focused()  # Where you came from.
    pad.press("B")
    expect(folder(page, "Trips")).to_be_focused()


def test_a_folder_that_is_gone_leads_to_all_folders(open_page: OpenPage, media: Path) -> None:
    page = open_page("#/gallery/folder/12345", expect="404", **DESKTOP)
    expect(page.get_by_text("This folder no longer exists.")).to_be_visible()
    expect(folder(page, "Trips")).to_be_visible()


def test_names_of_folders_are_only_text(open_page: OpenPage, media: Path, filled: Application) -> None:
    bad = "<img src=x onerror=alert(1)>"
    try:
        (media / bad).mkdir()
    except OSError:
        pytest.skip("This system does not allow such a name.")
    filled.addons.addons["gallery"].index.scan(lambda: None, lambda seen: None)  # type: ignore[attr-defined]
    page = open_page("#/gallery/folders", **DESKTOP)
    page.get_by_role("button", name="Folder tree").click()
    expect(page.locator(".gallery-tree-row", has_text=bad)).to_be_visible()
    page.locator(".tile", has_text=bad).click()
    expect(where(page).locator("[aria-current]")).to_have_text(bad)


@SIZES
def test_the_list_is_there_before_the_disk_was_read(
    open_page: OpenPage,
    filled: Application,
    media: Path,
    size: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    go, real = threading.Event(), disk._walk

    def slow(*args: Any) -> Any:
        go.wait(20)
        yield from real(*args)

    monkeypatch.setattr(disk, "_walk", slow)
    page = open_page("#/gallery/all/0", **size)
    try:
        expect(page.locator(".tile").first).to_be_visible()
        expect(page.get_by_text("Looking for files")).to_have_count(0)  # Nobody has to wait for anything.
        assert page.evaluate(CHECK_DESIGN) == []
        page.get_by_role("button", name="Refresh folder").click()
        expect(page.get_by_text("Looking for files")).to_be_visible()
    finally:
        go.set()
    expect(page.get_by_text("Nothing has changed in your folders.")).to_be_visible()
    expect(page.get_by_text("Looking for files")).to_have_count(0)
