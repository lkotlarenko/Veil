# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Fetch in a real browser: links, the choice, the list and its menus."""

from __future__ import annotations

import hashlib
import io
import os
import re
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from tests.browser import CHECK_DESIGN, FAKE_PAD, OpenPage, Pad, playwright  # type: ignore[attr-defined]
from tests.helpers import Answer, Browser, FakeWeb, wait_for
from tests.looks import CHECK_STRUCTURE
from tests.test_fetch import DATA, Desk, Site, packed
from tests.test_fetch_sites import Window, members_only
from veil.addons.fetch import loader, runner
from veil.addons.gallery.addon import GalleryAddon
from veil.app import Application
from veil.security import window
from veil.security.window import Found

expect = playwright.expect
PACKED = packed(**{"a.txt": b"inside"})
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
    page.get_by_role("button", name="Add links").first.click()
    page.get_by_label("Links", exact=True).fill(text)
    page.get_by_role("button", name="Look up links").click()
    expect(page.get_by_role("dialog")).to_have_count(0)


def settings(page: Any, name: str) -> None:
    page.get_by_role("button", name="Settings of Fetch").click()
    page.get_by_role("dialog").get_by_role("button", name=name).click()


def tab(page: Any, name: str) -> Any:
    return page.get_by_role("group", name="What is shown").get_by_role("button", name=name)


def checked(page: Any, place: str) -> None:
    assert page.evaluate(CHECK_DESIGN) == [], place
    assert page.evaluate(CHECK_STRUCTURE) == [], place
    shot(page, f"fetch-{place}")


def test_from_links_to_files(desk: Desk, open_page: OpenPage) -> None:
    """A batch is collected, changed, started as one package, and its files go on to other tools."""
    Site(desk.web)
    Site(desk.web, PACKED, path="files.example/trip.zip")
    desk.web.pages["pages.example"] = Answer(200, {"Content-Type": "text/html"}, b"<html>")
    page = open_page("#/fetch")
    expect(page.get_by_role("heading", name="Ready for your links")).to_be_visible()
    look_up(
        page,
        "https://files.example/big.iso https://files.example/trip.zip https://pages.example/a https://gone.example/x",
    )
    collector = page.get_by_role("region", name="Link collector")
    expect(collector.get_by_text("2 of 4 files chosen · 9 MB")).to_be_visible()
    expect(tab(page, "Link collector 4")).to_have_attribute("aria-pressed", "true")
    expect(page.get_by_role("checkbox", name="x", exact=True)).to_be_disabled()
    expect(page.get_by_role("checkbox", name="a.html")).not_to_be_checked()
    page.get_by_role("button", name="Rename: trip.zip").click()
    page.get_by_label("File name").fill("Our trip.zip")
    page.keyboard.press("Enter")
    expect(page.get_by_role("button", name="Rename: Our trip.zip")).to_be_focused()
    page.get_by_role("button", name=re.compile("^More: Batch of 4 links")).click()
    page.get_by_role("dialog").get_by_role("button", name="Rename").click()
    page.get_by_label("Name of this batch").fill("Summer")
    page.get_by_role("dialog").get_by_role("button", name="Rename").click()
    page.get_by_role("button", name="Unpack archives").click()
    page.get_by_role("button", name="Start batch (2 files)").click()
    region = page.get_by_role("region", name="Downloads")
    expect(region.get_by_role("heading", name="Summer")).to_be_visible()
    expect(region.get_by_text("2 of 2 files finished")).to_be_visible(timeout=20_000)
    expect(region.get_by_text("Unpacked into “Our trip”")).to_be_visible()
    expect(tab(page, "Completed 2")).to_be_visible()
    expect(tab(page, "Link collector 0")).to_be_visible()
    assert saved(desk) == {
        "Downloads/big.iso": DATA, "Downloads/Our trip.zip": PACKED, "Downloads/Our trip/a.txt": b"inside",
    }  # fmt: skip
    region.get_by_role("button", name="Remove finished").click()
    expect(page.get_by_role("heading", name="Ready for your links")).to_be_visible()
    assert len(saved(desk)) == 3


def test_links_can_be_pasted_and_dropped_anywhere(desk: Desk, open_page: OpenPage, tmp_path: Path) -> None:
    Site(desk.web, b"x" * 10, path="files.example/a.bin")
    page = open_page("#/fetch", expect="400")
    expect(page.get_by_role("heading", name="Ready for your links")).to_be_visible()

    def bring(event: str, kind: str, text: str) -> None:
        page.evaluate("""([event, kind, text]) => {
          const data = new DataTransfer();
          if (kind === 'file') data.items.add(new File([text], 'links.txt', { type: 'text/plain' })); else data.setData(kind, text);
          const options = { bubbles: true, cancelable: true };
          document.querySelector('main').dispatchEvent(event === 'paste' ? new ClipboardEvent('paste', { ...options, clipboardData: data }) : new DragEvent(event, { ...options, dataTransfer: data }));
        }""", [event, kind, text])  # fmt: skip

    bring("paste", "text/plain", "See https://files.example/a.bin, it is good")
    expect(tab(page, "Link collector 1")).to_have_attribute("aria-pressed", "true")
    expect(page.get_by_role("checkbox", name="a.bin")).to_be_checked()
    tab(page, "All").click()
    bring("dragover", "file", "")
    expect(page.locator(".drop-here")).to_have_count(1)
    bring("drop", "file", "https://files.example/b.bin\nhttps://files.example/c.bin")
    expect(tab(page, "Link collector 3")).to_be_visible()
    expect(page.locator(".drop-here")).to_have_count(0)
    bring("paste", "text/plain", "nothing to see")
    expect(page.get_by_text("There are no links in this text.")).to_be_visible()


def test_a_text_file_with_links(desk: Desk, open_page: OpenPage, tmp_path: Path) -> None:
    for number in range(7):
        Site(desk.web, b"x" * 10, path=f"files.example/part{number}.bin")
    file = tmp_path / "links.txt"
    file.write_text("\n".join(f"https://files.example/part{number}.bin" for number in range(7)))
    page = open_page("#/fetch")
    page.get_by_role("button", name="Add links").first.click()
    page.get_by_role("button", name="Open a text file").click()
    with page.expect_file_chooser() as chooser:
        page.get_by_role("button", name="From this device").click()
    chooser.value.set_files(file)
    expect(page.get_by_text("7 files · 70 B")).to_be_visible()
    page.get_by_label("Filter by name or website").fill("part3")
    everything = page.get_by_role("checkbox", name="All files of “files.example”")
    expect(page.get_by_role("checkbox")).to_have_count(2)
    everything.click()
    page.get_by_label("Filter by name or website").fill("nothing")
    expect(page.get_by_text("No link fits this filter.")).to_be_visible()
    page.get_by_label("Filter by name or website").fill("")
    expect(page.get_by_text("6 of 7 files chosen")).to_be_visible()
    page.get_by_role("button", name="Only add to the list").click()
    expect(page.get_by_text("0 of 6 files finished")).to_be_visible()
    expect(tab(page, "Queued and paused 6")).to_be_visible()
    assert desk.web.requests and saved(desk) == {}


@pytest.mark.parametrize("size", [{}, PHONE], ids=["desktop", "phone"])
def test_one_row_of_settings_for_a_whole_batch(desk: Desk, open_page: OpenPage, size: dict[str, Any]) -> None:
    for number in range(3):
        Site(desk.web, b"x" * (10 + number), path=f"files.example/part{number}.bin")
    desk.add("https://files.example/part0.bin")
    desk.ended()
    page = open_page("#/fetch", **size)
    look_up(page, " ".join(f"https://files.example/part{number}.bin" for number in range(3)))
    terms = page.get_by_role("region", name="Settings for these downloads")
    terms.get_by_role("button", name="Connections 4×").click()
    page.get_by_role("dialog").get_by_role("button", name="6×").click()
    terms.get_by_role("button", name="If a file exists").click()
    page.get_by_role("dialog").get_by_role("button", name="Skip it").click()
    terms.get_by_role("button", name="Speed per file").click()
    page.get_by_role("dialog").get_by_role("button", name="5 MB per second").click()
    expect(terms.get_by_role("button", name="Speed per file 5 MB per second")).to_be_focused()
    terms.get_by_role("button", name="Start batch (3 files)").click()
    dialog = page.get_by_role("dialog", name="1 file was left out")
    expect(dialog.get_by_text("2 files are on the list.")).to_be_visible()
    expect(dialog.get_by_text("This file is there already.")).to_be_visible()
    dialog.get_by_text("Close", exact=True).click()
    items = {item["name"]: item["limit"] for item in desk.ended(3)}
    assert items == {"part0.bin": 0, "part1.bin": 5000, "part2.bin": 5000}
    look_up(page, "https://files.example/part1.bin")
    expect(terms.get_by_role("button", name="Connections 6×")).to_be_visible()  # It is remembered.


def test_the_folder_of_a_site(desk: Desk, open_page: OpenPage) -> None:
    for site in ("films", "songs"):
        Site(desk.web, b"x", path=f"{site}.example/a.txt")
    page = open_page("#/fetch")
    look_up(page, "https://films.example/a.txt")
    terms = page.get_by_role("region", name="Settings for these downloads")
    terms.get_by_role("button", name="Save in").click()
    page.get_by_role("dialog").get_by_role("button", name="In Fetch").click()
    terms.get_by_role("button", name="Start batch (1 file)").click()
    region = page.get_by_role("region", name="Downloads")
    with page.expect_download() as download:
        region.get_by_role("button", name="Save on this device: a.txt").click()
    assert download.value.suggested_filename == "a.txt"
    look_up(page, "https://films.example/a.txt")
    expect(terms.get_by_text("Remembered for films.example")).to_be_visible()
    expect(terms.get_by_role("button", name="Save in In Fetch")).to_be_visible()
    settings(page, "Remembered folders")
    expect(page.get_by_role("dialog").get_by_text("films.example")).to_be_visible()
    checked(page, "remembered")
    page.get_by_role("button", name="Forget: films.example").click()
    expect(page.get_by_text("Fetch remembers no folder yet.")).to_be_visible()


def test_a_finished_file_goes_on(desk: Desk, open_page: OpenPage) -> None:
    picture = io.BytesIO()
    Image.new("RGB", (40, 30), "navy").save(picture, "PNG")
    Site(desk.web, picture.getvalue(), path="files.example/sea.png")
    Site(desk.web, b"text", path="files.example/a.txt")
    desk.add("https://files.example/sea.png")
    desk.add("https://files.example/a.txt", folder=False)
    desk.ended(2)
    page = open_page("#/fetch")
    region = page.get_by_role("region", name="Downloads")
    expect(region.get_by_role("button", name="Edit: sea.png")).to_be_visible()
    region.get_by_role("button", name="Use in another tool: a.txt").click()
    expect(page.get_by_role("dialog").get_by_role("button", name="Save in Drop")).to_be_visible()
    page.get_by_role("dialog").get_by_role("button", name="Open as text").click()
    expect(page.get_by_role("heading", name="Text", level=1)).to_be_visible()
    page.go_back()
    region.get_by_role("button", name="Open in Gallery: sea.png").click()
    page.wait_for_url(re.compile("#/gallery/file/"))
    page.go_back()
    region.get_by_role("button", name="More: a.txt").click()
    page.get_by_role("dialog").get_by_role("button", name="Remove").click()
    page.get_by_role("dialog").get_by_role("button", name="Remove").click()
    expect(region.get_by_text("a.txt", exact=True)).to_have_count(0)


def test_pausing_order_and_speed(desk: Desk, open_page: OpenPage) -> None:
    site = Site(desk.web)
    site.first = 1_000_000
    site.gate.clear()
    desk.add(site.url)
    desk.loading(desk.one()["id"], 1_000_000)
    desk.add("https://a.example/1", "https://a.example/2", "https://a.example/3", start=False)
    page = open_page("#/fetch")
    region = page.get_by_role("region", name="Downloads")
    strip = page.get_by_role("region", name="All downloads together")
    expect(strip.get_by_text("1 active")).to_be_visible()
    region.get_by_role("button", name="Pause: big.iso").click()
    expect(region.get_by_role("button", name="Continue: big.iso")).to_be_focused()
    expect(strip.get_by_text("Nothing is loading")).to_be_visible()
    region.get_by_role("button", name="More: 3", exact=True).click()
    page.get_by_role("dialog").get_by_role("button", name="To the top").click()
    expect(region.get_by_role("listitem").nth(1)).to_contain_text("3")
    region.get_by_role("button", name="More: group 3 files").click()
    page.get_by_role("dialog").get_by_role("button", name="Up").click()
    wait_for(lambda: [item["name"] for item in desk.items()] == ["3", "1", "2", "big.iso"])
    strip.get_by_role("button", name="Speed limit").click()
    page.get_by_role("dialog").get_by_role("button", name="Custom speed…").click()
    page.get_by_label("MB per second").fill("fast")
    page.get_by_role("button", name="Use it").click()
    expect(page.get_by_text("Enter a number from")).to_be_visible()
    page.get_by_label("MB per second").fill("2,5")
    page.get_by_role("button", name="Use it").click()
    expect(strip.get_by_role("button", name="Speed limit 2.5 MB per second")).to_be_visible()
    site.gate.set()
    region.get_by_role("button", name="More: big.iso").click()
    page.get_by_role("dialog").get_by_role("button", name="Speed limit").click()
    page.get_by_role("dialog").get_by_role("button", name="No limit").click()
    region.get_by_role("button", name="Continue: big.iso").click()
    expect(region.get_by_text("Done", exact=True)).to_be_visible(timeout=20_000)
    assert saved(desk) == {"Downloads/big.iso": DATA}


def test_what_loads_is_seen_live_and_then_everything_is_quiet(desk: Desk, open_page: OpenPage) -> None:
    """Every connection has its own piece of the bar, and the curve moves. Without downloads, the page does nothing at all."""
    site = Site(desk.web)
    desk.add(site.url, connections=3, speed=1500)
    desk.loading(desk.one()["id"])
    page = open_page("#/fetch")
    bar = page.get_by_role("progressbar", name="big.iso")
    expect(bar.locator("> span")).to_have_count(3, timeout=10_000)
    expect(page.get_by_text("3×")).to_be_visible()
    curve = page.locator(".fetch-line")
    expect(curve).to_be_visible(timeout=10_000)
    before = curve.get_attribute("d"), int(bar.get_attribute("aria-valuenow"))
    page.wait_for_function(
        "old => document.querySelector('.fetch-line').getAttribute('d') !== old", arg=before[0]
    )
    expect(tab(page, "Downloading 1")).to_be_visible()
    checked(page, "loading")
    tab(page, "Completed").click()
    expect(page.get_by_text("Nothing is finished yet.")).to_be_visible()
    desk.do("limit", id=desk.one()["id"], speed=0)
    expect(page.get_by_text("Done", exact=True)).to_be_visible(timeout=20_000)
    expect(page.get_by_text("Nothing is loading", exact=True)).to_be_visible()
    expect(curve).to_be_hidden()
    desk.ended()
    page.wait_for_timeout(700)
    asked: list[str] = []
    page.on("request", lambda request: asked.append(request.url))
    page.evaluate("""() => {
      window.woken = 0;
      for (const name of ['setTimeout', 'setInterval', 'requestAnimationFrame']) { const real = window[name]; window[name] = (...all) => { window.woken += 1; return real.apply(window, all); }; }
      new MutationObserver(() => { window.woken += 1; }).observe(document.querySelector('main'), { subtree: true, childList: true, attributes: true, characterData: true });
    }""")
    page.wait_for_timeout(3000)
    assert page.evaluate(
        "[window.woken, document.getAnimations().filter(one => one.playState === 'running').length]"
    ) == [0, 0]
    assert asked == [] and not desk.addon.runner.running


def test_many_downloads_are_changed_at_once(desk: Desk, open_page: OpenPage) -> None:
    desk.add("https://a.example/1", "https://a.example/2", "https://a.example/3", start=False)
    desk.add("https://gone.example/x", "https://gone.example/y")
    desk.ended(2)
    page = open_page("#/fetch")
    page.get_by_role("button", name="Select", exact=True).click()
    bar = page.get_by_role("group", name="Selected downloads")
    expect(bar.get_by_role("button", name="Remove")).to_be_disabled()
    page.get_by_role("checkbox", name="3", exact=True).check()
    page.get_by_role("checkbox", name="y", exact=True).check()
    expect(bar.get_by_text("2 selected")).to_be_visible()
    expect(bar.get_by_role("button", name="Pause")).to_be_disabled()
    checked(page, "selection")
    bar.get_by_role("button", name="Move to top").click()
    wait_for(lambda: [item["name"] for item in desk.items()] == ["3", "1", "2", "y", "x"])
    Site(desk.web, b"back", path="gone.example/y")
    bar.get_by_role("button", name="Retry failed").click()
    wait_for(lambda: {item["name"]: item["state"] for item in desk.items()}["y"] == "done")
    tab(page, "Failed 1").click()
    page.get_by_role("checkbox", name="All files of “2 files”").check()
    page.get_by_role("button", name="Stop selecting").click()
    expect(page.get_by_role("button", name="Select", exact=True)).to_be_focused()
    page.get_by_role("button", name="Select", exact=True).click()
    bar.get_by_role("button", name="Choose all").click()
    bar.get_by_role("button", name="Remove").click()
    page.get_by_role("dialog").get_by_role("button", name="Remove").click()
    wait_for(lambda: [item["name"] for item in desk.items()] == ["3", "1", "2", "y"])


def test_a_wrong_checksum_is_clear(desk: Desk, open_page: OpenPage) -> None:
    site = Site(desk.web, b"hello", path="files.example/a.iso")
    desk.add(site.url, checksum="0" * 64)
    desk.ended()
    page = open_page("#/fetch")
    region = page.get_by_role("region", name="Downloads")
    expect(region.get_by_text("Wrong checksum")).to_be_visible()
    expect(region.get_by_role("button", name="Download it again: a.iso")).to_be_visible()
    region.get_by_role("button", name="More: a.iso").click()
    page.get_by_role("dialog").get_by_role("button", name="Keep the file anyway").click()
    expect(region.get_by_text("Done", exact=True)).to_be_visible()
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
    desk.look("https://pages.example/watch?v=1")
    page = open_page("#/fetch")
    expect(page.get_by_text("Web page")).to_be_visible()
    expect(page.get_by_role("button", name="Look for a video")).to_have_count(0)  # It is not switched on.
    desk.veil.addons.addons["downloader"].context.settings.set("enabled", True)
    page.reload()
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
    desk.add(
        "https://gone.example/a", "https://files.example/a-very-long-name-without-any-space-in-it-2.tar.gz"
    )
    desk.add("https://a.example/1", "https://a.example/2", start=False)
    desk.ended(3)
    desk.veil.addons.addons["downloader"].context.settings.set("enabled", True)
    name = f"{scheme}-{'phone' if size else 'desktop'}"
    page = open_page("#/fetch", color_scheme=scheme, **size)
    expect(page.get_by_role("heading", name="2 files").first).to_be_visible()
    checked(page, f"list-{name}")
    text = " ".join(
        f"http://files.example/a-very-long-name-without-any-space-in-it-{number}.tar.gz"
        for number in range(7)
    )
    look_up(page, f"{text} https://pages.example/a https://gone.example/x")
    expect(page.get_by_role("button", name="Look for a video")).to_be_visible()
    expect(page.get_by_text("Some of these links begin with http://")).to_be_visible()
    checked(page, f"collector-{name}")
    page.get_by_role("button", name="Rename: a-very-long").first.click()
    checked(page, f"rename-{name}")
    page.keyboard.press("Escape")
    page.get_by_role("button", name="More: a-very-long").first.click()
    checked(page, f"menu-{name}")


def test_everything_with_a_gamepad(desk: Desk, open_page: OpenPage) -> None:
    Site(desk.web, b"hello", path="files.example/a.iso")
    desk.look("https://files.example/a.iso")
    page = open_page("#/fetch")
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    expect(page.get_by_role("button", name="Start batch (1 file)")).to_be_visible()
    pad = Pad(page)
    pad.walk_to("Only add to the list")
    pad.press("A")
    region = page.get_by_role("region", name="Downloads")
    expect(region.get_by_role("button", name="Continue: a.iso")).to_be_visible()
    pad.walk_to("More: a.iso")
    pad.press("A")
    pad.walk_to("Rename")
    pad.press("B")
    pad.walk_to("Continue: a.iso")
    pad.press("A")
    expect(region.get_by_text("Done", exact=True)).to_be_visible()
    pad.walk_to("Remove finished")
    pad.press("A")
    expect(page.get_by_role("heading", name="Ready for your links")).to_be_visible()
    expect(page.get_by_role("button", name="Add links").first).to_be_focused()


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
    expect(region.get_by_text("Done", exact=True)).to_be_visible()
    page.wait_for_timeout(600)
    expect(region.get_by_text("Done", exact=True)).to_be_visible()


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
    expect(page.get_by_text("1 of 3 files chosen")).to_be_visible()
    expect(page.get_by_text("Found on pages.example")).to_be_visible()
    note = page.get_by_text("club.example only gives out 2 of these files to people who are signed in.")
    expect(note).to_be_visible()
    checked(page, "login")
    page.get_by_role("button", name="Sign in to club.example").click()
    dialog = page.get_by_role("dialog", name="Sign in to club.example")
    dialog.get_by_label("Cookies").fill("nothing")
    dialog.get_by_role("button", name="Save").click()
    expect(dialog.get_by_role("alert")).to_contain_text("These are no cookies")
    assert page.evaluate(CHECK_DESIGN) == []
    dialog.get_by_label("Cookies").fill("member=yes")
    dialog.get_by_role("button", name="Save").click()
    expect(page.get_by_text("3 files · 11 kB")).to_be_visible()
    expect(note).to_have_count(0)
    page.get_by_role("button", name="Start batch (3 files)").click()
    expect(page.get_by_text("3 of 3 files finished")).to_be_visible(timeout=20_000)
    assert "Downloads/Our trip.mp4" in saved(desk)
    settings(page, "Sites with a login")
    sites = page.get_by_role("dialog", name="Sites with a login")
    expect(sites.get_by_text("club.example", exact=True)).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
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
    settings(page, "Sites with a login")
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
