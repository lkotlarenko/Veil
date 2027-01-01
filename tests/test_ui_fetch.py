# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Fetch in a real browser: links, the choice, the list and its menus."""

from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path
from typing import Any

import pytest

from tests.browser import CHECK_DESIGN, FAKE_PAD, OpenPage, Pad, playwright  # type: ignore[attr-defined]
from tests.helpers import Answer, Browser, FakeWeb
from tests.looks import CHECK_STRUCTURE
from tests.test_fetch import DATA, Desk, Site, packed
from tests.test_fetch_sites import Window, members_only
from veil.addons.fetch import loader, runner
from veil.addons.gallery.addon import GalleryAddon
from veil.app import Application
from veil.security import window
from veil.security.window import Found

expect = playwright.expect
START = re.compile("^Download( all with these settings)?$")
PHONE: dict[str, Any] = {"viewport": {"width": 320, "height": 640}, "has_touch": True, "is_mobile": True}


@pytest.fixture
def desk(veil: Application, browser: Browser, web: FakeWeb, gallery: GalleryAddon, monkeypatch: pytest.MonkeyPatch) -> Desk:  # fmt: skip
    monkeypatch.setattr(loader, "AGAIN", (0.05,) * 6)
    monkeypatch.setattr(runner, "TICK", 0.05)
    return Desk(veil, browser, web, gallery.context.folders("folders")[0])


def saved(desk: Desk) -> dict[str, bytes]:
    """What Fetch put next to the pictures that were there."""
    return {name: data for name, data in desk.saved().items() if name.startswith("Downloads/")}


def look_up(page: Any, text: str) -> None:
    page.get_by_label("Links", exact=True).fill(text)
    page.get_by_role("button", name="Look up links").click()


def test_from_links_to_files(desk: Desk, open_page: OpenPage) -> None:
    Site(desk.web)
    data = packed(a=b"1")
    Site(desk.web, data, path="files.example/trip.zip")
    desk.web.pages["pages.example"] = Answer(200, {"Content-Type": "text/html"}, b"<html>")
    page = open_page("#/fetch")
    expect(page.get_by_role("region", name="Downloads")).to_have_count(0)
    look_up(
        page,
        "See https://files.example/big.iso and https://files.example/trip.zip, https://pages.example/a https://gone.example/x",
    )
    expect(page.get_by_role("heading", name="2 of 4 files chosen, 9 MB")).to_be_visible()
    expect(page.get_by_role("checkbox", name="x", exact=True)).to_be_disabled()
    expect(
        page.get_by_role("listitem").filter(has_text="A web page").get_by_role("checkbox")
    ).not_to_be_checked()
    page.get_by_role("button", name="More: trip.zip").click()
    page.get_by_role("dialog").get_by_role("button", name="Rename").click()
    page.get_by_label("File name").fill("Our trip.zip")
    page.get_by_role("dialog").get_by_role("button", name="Rename").click()
    page.get_by_label("Name of this group").fill("Summer")
    page.get_by_role("switch", name="Unpack archives").check()
    page.get_by_role("button", name=START).click()
    region = page.get_by_role("region", name="Downloads")
    expect(region.get_by_role("heading", name="Summer")).to_be_visible()
    expect(region.get_by_text("2 of 2 files finished")).to_be_visible(timeout=20_000)
    expect(region.get_by_text("Unpacked into “Our trip”")).to_be_visible()
    assert saved(desk) == {
        "Downloads/big.iso": DATA,
        "Downloads/Our trip.zip": data,
        "Downloads/Our trip/a": b"1",
    }
    expect(page.get_by_label("Links", exact=True)).to_have_value("")
    region.get_by_role("button", name="Remove finished").click()
    expect(page.get_by_role("region", name="Downloads")).to_have_count(0)
    assert len(saved(desk)) == 3


def test_a_text_file_with_links(desk: Desk, open_page: OpenPage, tmp_path: Path) -> None:
    for number in range(7):
        Site(desk.web, b"x" * 100, path=f"files.example/part{number}.bin")
    links = tmp_path / "links.txt"
    links.write_text("\n".join(f"https://files.example/part{number}.bin" for number in range(7)), "utf-16")
    page = open_page("#/fetch")
    page.get_by_role("button", name="Open a text file").click()
    with page.expect_file_chooser() as chooser:
        page.get_by_role("button", name="From this device").click()
    chooser.value.set_files(links)
    expect(page.get_by_role("heading", name="7 of 7 files chosen")).to_be_visible()
    page.get_by_label("Filter by name or website").fill("part3")
    expect(page.get_by_role("checkbox")).to_have_count(1)
    page.get_by_role("button", name="Choose none").click()
    page.get_by_label("Filter by name or website").fill("nothing")
    expect(page.get_by_text("No link fits this filter.")).to_be_visible()
    page.get_by_label("Filter by name or website").fill("")
    expect(page.get_by_role("heading", name="6 of 7 files chosen")).to_be_visible()
    page.get_by_role("button", name="Only add to the list").click()
    expect(page.get_by_role("heading", name="6 files")).to_be_visible()
    assert {item["state"] for item in desk.items()} == {"paused"} and len(desk.items()) == 6


@pytest.mark.parametrize("size", [{}, PHONE], ids=["desktop", "phone"])
def test_a_whole_group_with_the_same_settings(desk: Desk, open_page: OpenPage, size: dict[str, Any]) -> None:
    for number in range(3):
        Site(desk.web, b"x" * 100, path=f"files.example/part{number}.bin")
    links = " ".join(f"https://files.example/part{number}.bin" for number in range(3))
    page = open_page("#/fetch", **size)
    look_up(page, "https://files.example/part1.bin")
    page.get_by_role("button", name="Download", exact=True).click()
    region = page.get_by_role("region", name="Downloads")
    expect(region.get_by_role("button", name="More: part1.bin")).to_be_visible()
    desk.ended()
    look_up(page, links)
    page.get_by_text("Speed, connections and files that are there").click()
    page.get_by_role("group", name="Connections per file").get_by_role("button", name="2").click()
    page.get_by_role("group", name="If the file already exists").get_by_role("button", name="Skip it").click()
    page.get_by_role("button", name="Change: Speed limit per file").click()
    page.get_by_role("dialog").get_by_role("button", name="5 MB per second").click()
    assert page.evaluate(CHECK_DESIGN) == [] and page.evaluate(CHECK_STRUCTURE) == []
    page.get_by_role("button", name="Download all with these settings").click()
    expect(page.get_by_role("heading", name="1 file was left out")).to_be_visible()
    expect(page.get_by_text("2 files are on the list.")).to_be_visible()
    expect(page.get_by_text("This file is there already.")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == [] and page.evaluate(CHECK_STRUCTURE) == []
    assert sorted(item["limit"] for item in desk.ended(3)) == [0, 5000, 5000]
    page.get_by_role("button", name="Close", exact=True).click()
    # The next group begins with the same choice.
    look_up(page, links)
    page.get_by_text("Speed, connections and files that are there").click()
    expect(page.get_by_role("button", name="Skip it")).to_have_attribute("aria-pressed", "true")
    expect(page.get_by_text("5 MB per second", exact=True)).to_be_visible()


def test_the_place_of_the_files(desk: Desk, open_page: OpenPage) -> None:
    Site(desk.web, b"hello", path="files.example/a.txt")
    page = open_page("#/fetch")
    look_up(page, "https://files.example/a.txt")
    page.get_by_role("button", name="Change: Where the files go").click()
    page.get_by_role("dialog").get_by_role("button", name="In Fetch").click()
    page.get_by_role("button", name=START).click()
    region = page.get_by_role("region", name="Downloads")
    with page.expect_download() as download:
        region.get_by_role("button", name="Save on this device: a.txt").click()
    assert (
        Path(download.value.path()).read_bytes() == b"hello" and download.value.suggested_filename == "a.txt"
    )
    region.get_by_role("button", name="More: a.txt").click()
    page.get_by_role("dialog").get_by_role("button", name="Use in another tool").click()
    page.get_by_role("dialog").get_by_role("button", name="Open as text").click()
    expect(page.get_by_role("heading", name="Text", level=1)).to_be_visible()
    page.go_back()
    look_up(page, "https://files.example/a.txt")
    expect(page.get_by_text("In Fetch").first).to_be_visible()  # It is remembered.
    region.get_by_role("button", name="More: a.txt").click()
    page.get_by_role("dialog").get_by_role("button", name="Remove").click()
    page.get_by_role("dialog").get_by_role("button", name="Remove").click()
    expect(page.get_by_role("region", name="Downloads")).to_have_count(0)


def test_pausing_order_and_speed(desk: Desk, open_page: OpenPage) -> None:
    site = Site(desk.web)
    site.first = 1_000_000
    site.gate.clear()
    desk.add(site.url)
    desk.loading(desk.one()["id"], 1_000_000)
    desk.add("https://a.example/1", "https://a.example/2", "https://a.example/3", start=False)
    page = open_page("#/fetch")
    region = page.get_by_role("region", name="Downloads")
    expect(region.get_by_text("Loading 1 file")).to_be_visible()
    region.get_by_role("button", name="Pause: big.iso").click()
    expect(region.get_by_role("button", name="Continue: big.iso")).to_be_focused()
    expect(region.get_by_text("Nothing is loading")).to_be_visible()
    region.get_by_role("button", name="More: 3", exact=True).click()
    page.get_by_role("dialog").get_by_role("button", name="To the top").click()
    expect(region.get_by_role("listitem").nth(1)).to_contain_text("3")
    region.get_by_role("button", name="More: group 3 files").click()
    page.get_by_role("dialog").get_by_role("button", name="Up").click()
    expect(region.get_by_role("heading", level=3).first).to_have_text("3 files")
    region.get_by_role("button", name="Speed").click()
    page.get_by_role("dialog").get_by_role("button", name="Custom speed…").click()
    page.get_by_label("MB per second").fill("fast")
    page.get_by_role("button", name="Use it").click()
    expect(page.get_by_text("Enter a number from")).to_be_visible()
    page.get_by_label("MB per second").fill("2,5")
    page.get_by_role("button", name="Use it").click()
    expect(region.get_by_text("Limited to 2.5 MB per second")).to_be_visible()
    site.gate.set()
    region.get_by_role("button", name="More: big.iso").click()
    page.get_by_role("dialog").get_by_role("button", name="Speed limit").click()
    page.get_by_role("dialog").get_by_role("button", name="No limit").click()
    region.get_by_role("button", name="Continue: big.iso").click()
    expect(region.get_by_text("1 of 1 file finished")).to_be_visible(timeout=20_000)
    assert saved(desk) == {"Downloads/big.iso": DATA}


def test_a_wrong_checksum_is_clear(desk: Desk, open_page: OpenPage) -> None:
    site = Site(desk.web, b"hello", path="files.example/a.iso")
    desk.add(site.url, checksum="0" * 64)
    desk.ended()
    page = open_page("#/fetch")
    region = page.get_by_role("region", name="Downloads")
    expect(region.get_by_text("checksum")).to_be_visible()
    region.get_by_role("button", name="More: a.iso").click()
    page.get_by_role("dialog").get_by_role("button", name="Keep the file anyway").click()
    expect(region.get_by_text("1 of 1 file finished")).to_be_visible()
    for text, answer in (
        ("1" * 32, "not the file that belongs"),
        (hashlib.sha256(b"hello").hexdigest(), "The checksum is right"),
    ):
        region.get_by_role("button", name="More: a.iso").click()
        page.get_by_role("dialog").get_by_role("button", name="checksum").click()
        page.get_by_label("SHA-256 or MD5").fill("no")
        page.get_by_role("button", name="Use it").click()
        expect(page.get_by_text("This is not a SHA-256 or MD5 checksum.")).to_be_visible()
        page.get_by_label("SHA-256 or MD5").fill(text)
        page.get_by_role("button", name="Use it").click()
        expect(page.get_by_text(answer)).to_be_visible()


def test_a_web_page_goes_to_the_video_downloader(desk: Desk, open_page: OpenPage) -> None:
    desk.web.pages["pages.example"] = Answer(200, {"Content-Type": "text/html"}, b"<html>")
    page = open_page("#/fetch")
    look_up(page, "https://pages.example/watch?v=1")
    expect(page.get_by_role("checkbox")).to_be_visible()
    expect(page.get_by_role("button", name="Look for a video")).to_have_count(0)  # It is not switched on.
    desk.veil.addons.addons["downloader"].context.settings.set("enabled", True)
    page.reload()
    look_up(page, "https://pages.example/watch?v=1")
    page.get_by_role("button", name="Look for a video").click()
    expect(page.get_by_role("heading", name="Media Downloader")).to_be_visible()


@pytest.mark.parametrize("size", [{}, PHONE], ids=["desktop", "phone"])
@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_everything_can_be_seen_and_touched(
    desk: Desk, open_page: OpenPage, size: dict[str, Any], scheme: str
) -> None:
    for number in range(7):
        Site(
            desk.web,
            b"x" * 100,
            path=f"files.example/a-very-long-name-without-any-space-in-it-{number}.tar.gz",
        )
    desk.web.pages["pages.example"] = Answer(200, {"Content-Type": "text/html"}, b"<html>")
    desk.add("https://files.example/a-very-long-name-without-any-space-in-it-1.tar.gz")
    desk.add("https://gone.example/a", checksum="0" * 64)
    desk.add("https://a.example/1", "https://a.example/2", start=False)
    desk.ended(2)
    desk.veil.addons.addons["downloader"].context.settings.set("enabled", True)
    page = open_page("#/fetch", color_scheme=scheme, **size)

    def check(place: str) -> None:
        assert page.evaluate(CHECK_DESIGN) == [], place
        assert page.evaluate(CHECK_STRUCTURE) == [], place

    expect(page.get_by_role("heading", name="2 files")).to_be_visible()
    check("list")
    text = " ".join(
        f"http://files.example/a-very-long-name-without-any-space-in-it-{number}.tar.gz"
        for number in range(7)
    )
    look_up(page, f"{text} https://pages.example/a https://gone.example/x")
    expect(page.get_by_role("button", name="Look for a video")).to_be_visible()
    expect(page.get_by_text("Some of these links begin with http://")).to_be_visible()
    check("review")
    page.get_by_role("button", name="More: a-very-long").first.click()
    check("menu")


def test_everything_with_a_gamepad(desk: Desk, open_page: OpenPage) -> None:
    Site(desk.web, b"hello", path="files.example/a.iso")
    desk.add("https://files.example/a.iso", start=False)
    page = open_page("#/fetch")
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    region = page.get_by_role("region", name="Downloads")
    expect(region.get_by_role("button", name="Continue: a.iso")).to_be_visible()
    pad = Pad(page)
    pad.walk_to("More: a.iso")
    pad.press("A")
    pad.walk_to("Rename")
    pad.press("B")
    pad.walk_to("Continue: a.iso")
    pad.press("A")
    expect(region.get_by_text("1 of 1 file finished")).to_be_visible()
    pad.walk_to("Remove finished")
    pad.press("A")
    expect(page.get_by_role("region", name="Downloads")).to_have_count(0)
    expect(page.get_by_label("Links", exact=True)).to_be_focused()


def test_a_late_answer_does_not_bring_back_an_old_state(desk: Desk, open_page: OpenPage) -> None:
    """The file is finished before the answer to the click arrives."""
    Site(desk.web, b"hello", path="files.example/a.iso")
    desk.add("https://files.example/a.iso", start=False)
    page = open_page("#/fetch")
    region = page.get_by_role("region", name="Downloads")

    def late(route: Any) -> None:
        answer = route.fetch()
        desk.ended()
        page.evaluate("() => new Promise(done => setTimeout(done, 400))")
        route.fulfill(response=answer)

    page.route("**/api/addons/fetch/resume", late)
    region.get_by_role("button", name="Continue: a.iso").click()
    expect(region.get_by_text("1 of 1 file finished")).to_be_visible()
    page.wait_for_timeout(600)
    expect(region.get_by_text("1 of 1 file finished")).to_be_visible()


def test_pages_logins_and_batches(desk: Desk, open_page: OpenPage, monkeypatch: pytest.MonkeyPatch) -> None:
    """Links of pages become files. One login is enough for all files of a site."""
    monkeypatch.setattr(window, "offered", lambda: "")
    html = {"Content-Type": "text/html"}
    desk.web.pages["pages.example/a"] = Answer(
        200, html, b"<title>Our trip</title><video src='/1.mp4'></video>"
    )
    Site(desk.web, DATA[:5000], path="pages.example/1.mp4")
    for number in "12":
        Site(desk.web, DATA[:3000], path=f"club.example/{number}.mp4").change = members_only
    page = open_page("#/fetch", viewport={"width": 360, "height": 740}, expect="400")
    look_up(page, "https://pages.example/a https://club.example/1.mp4 https://club.example/2.mp4")
    expect(page.get_by_role("heading", name="1 of 3 files chosen")).to_be_visible()
    expect(page.get_by_text("Found on pages.example")).to_be_visible()
    note = page.get_by_text("club.example only gives out 2 of these files to people who are signed in.")
    expect(note).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    shot(page, "fetch-login")
    page.get_by_role("button", name="Sign in to site: club.example").click()
    dialog = page.get_by_role("dialog", name="Sign in to club.example")
    dialog.get_by_label("Cookies").fill("nothing")
    dialog.get_by_role("button", name="Save").click()
    expect(dialog.get_by_role("alert")).to_contain_text("These are no cookies")
    assert page.evaluate(CHECK_DESIGN) == []
    shot(page, "fetch-cookies")
    dialog.get_by_label("Cookies").fill("member=yes")
    dialog.get_by_role("button", name="Save").click()
    expect(page.get_by_role("heading", name="3 of 3 files chosen")).to_be_visible()
    expect(note).to_have_count(0)
    page.get_by_role("button", name=START).click()
    expect(page.get_by_text("3 of 3 files finished")).to_be_visible(timeout=20_000)
    assert "Downloads/Our trip.mp4" in saved(desk)
    page.get_by_role("button", name="Sites with a login").click()
    sites = page.get_by_role("dialog", name="Sites with a login")
    expect(sites.get_by_text("club.example", exact=True)).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    shot(page, "fetch-sites")
    sites.get_by_role("button", name="Sign out: club.example").click()
    expect(sites.get_by_text("Fetch is not signed in anywhere.")).to_be_visible()


@pytest.mark.parametrize("way", ["done", "closed"])
def test_signing_in_with_a_window(
    desk: Desk, open_page: OpenPage, monkeypatch: pytest.MonkeyPatch, way: str
) -> None:
    opened = Window(monkeypatch)
    opened.wait = way == "done"
    opened.cookies = (Found("club.example", "member", "yes"),) if way == "done" else ()
    page = open_page("#/fetch")
    page.get_by_role("button", name="Sites with a login").click()
    page.get_by_label("Address of the site").fill("club.example")
    page.get_by_role("dialog").get_by_role("button", name="Sign in to site").click()
    dialog = page.get_by_role("dialog", name="Sign in to club.example")
    if way == "done":
        expect(dialog.get_by_text("A window of Firefox opens on this computer.")).to_be_visible()
        assert page.evaluate(CHECK_DESIGN) == []
        shot(page, "fetch-window")
        dialog.get_by_role("button", name="I am signed in").click()
        expect(page.get_by_text("Fetch now uses your login for club.example.")).to_be_visible()
        expect(dialog).to_have_count(0)
        assert desk.addon.accounts.headers("https://club.example/")["Cookie"] == "member=yes"
    else:
        expect(dialog.get_by_text("The site did not set a login. Nothing was changed.")).to_be_visible()
        dialog.get_by_role("button", name="Enter cookies by hand").click()
        expect(page.get_by_label("Cookies")).to_be_visible()


def shot(page: Any, name: str) -> None:
    if folder := os.environ.get("SHOTS"):
        page.screenshot(path=f"{folder}/{name}.png")
