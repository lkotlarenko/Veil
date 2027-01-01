# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The interface in a real browser. Every test also fails on console and CSP errors."""

from __future__ import annotations

import hashlib
import io
import json
import os
import time
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from tests.browser import (  # type: ignore[attr-defined]
    CHECK_DESIGN,
    FAKE_PAD,
    OpenPage,
    Pad,
    playwright,
)
from tests.conftest import Serve, booru_of
from tests.files import picture
from tests.helpers import PASSWORD, Answer, Browser, FakeWeb, Seen, finish, open_api_page
from veil.app import ADDONS, Application
from veil.core import picker
from veil.core.folders import Folders
from veil.core.packages import Package, Source
from veil.core.startup import BackgroundService, MacStartup
from veil.web import qr

expect = playwright.expect
DESKTOP = {"viewport": {"width": 1280, "height": 800}}
PHONE = {"viewport": {"width": 360, "height": 740}, "has_touch": True, "is_mobile": True}
OPEN_API = "#/booru/openapi"


def texts(page: Any, selector: str) -> list[str]:
    return [str(text) for text in page.locator(selector).all_inner_texts()]


# --- Look ---


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_every_screen_is_readable_and_easy_to_touch(
    open_page: OpenPage, theme: str, size: dict[str, Any]
) -> None:
    page = open_page(color_scheme=theme, **size)

    def check(place: str) -> None:
        assert page.evaluate(CHECK_DESIGN) == [], place

    expect(page.locator("html")).to_have_attribute("data-theme", theme)
    expect(page.locator(".addon-card")).to_have_count(len([addon for addon in ADDONS if not addon.aside]))
    check("home")
    page.get_by_role("button", name="Connect a phone").click()
    expect(page.get_by_text("Allow devices on my Wi-Fi")).to_be_visible()
    check("connect")
    page.get_by_role("button", name="Close").click()
    page.get_by_role("link", name="Gallery").first.click()
    expect(page.locator(".tile img.ready").first).to_be_visible()
    check("gallery")
    page.locator(".tile").first.click()
    expect(page.locator(".stage img")).to_be_visible()
    check("viewer")
    page.get_by_role("button", name="Details", exact=True).click()
    check("details")
    page.get_by_role("button", name="Close details").click()
    page.get_by_role("button", name="Close", exact=True).click()
    boards = page.get_by_role("navigation", name="Main").get_by_role("link", name="Boards")
    if (
        not boards.is_visible()
    ):  # The bar of a phone only holds as many tools as there is room for their names.
        page.get_by_role("button", name="More").click()
        boards = page.get_by_role("dialog").get_by_role("link", name="Boards")
    boards.click()
    expect(page.get_by_role("button", name="Open API")).to_be_visible()
    check("sources")
    page.get_by_role("button", name="Open API").click()
    expect(page.locator(".tile img.ready").first).to_be_visible()
    check("posts")
    page.get_by_role("button", name="Sources").click()
    check("manage sources")
    page.get_by_role("button", name="Close").click()
    if size["viewport"]["width"] < 768:  # At the bottom of a phone, the settings are under "More".
        page.get_by_role("button", name="More").click()
        check("all tools")
    page.get_by_role("link", name="Settings").click()
    for part, text in (("General", "Run Veil automatically"), ("Addons", "Built-in addons"),
                       ("Advanced", "Helper programs"), ("Phone & Remote Access", "Logged in now"), ("Privacy & Security", "Change password")):  # fmt: skip
        page.evaluate("location.hash = '#/settings'")
        page.locator(".settings").get_by_role("link", name=part).first.click()
        expect(page.locator(".settings-part").get_by_text(text).first).to_be_visible()
        page.evaluate("document.querySelectorAll('details').forEach(item => { item.open = true; })")
        check(f"settings: {part}")


def test_an_idle_page_asks_for_nothing(open_page: OpenPage) -> None:
    page = open_page(OPEN_API)
    page.get_by_role("link", name="Gallery").first.click()
    expect(page.locator(".tile img.ready").first).to_be_visible()
    expect(page.locator(".tile img:not(.ready)")).to_have_count(0)
    page.wait_for_load_state("load")
    page.wait_for_timeout(700)
    requests: list[str] = []
    page.on("request", lambda request: requests.append(request.url))
    page.wait_for_timeout(1500)
    assert requests == []


def test_a_short_task_ends_even_if_answers_overtake_each_other(
    open_page: OpenPage, filled: Application
) -> None:
    """The list of tasks was asked for before the search for files began, but arrives after it ended."""
    page = open_page("#/")
    held: dict[str, tuple[Any, Any]] = {}

    def hold(route: Any) -> None:
        name = route.request.url.rsplit("/", 1)[1]
        if name in held:
            route.continue_()
        else:
            held[name] = route, route.fetch()

    page.route("**/api/jobs", hold)
    page.route("**/browse", hold)
    page.reload()
    until = time.monotonic() + 5
    while "jobs" not in held and time.monotonic() < until:
        page.wait_for_timeout(20)
    page.evaluate("location.hash = '#/gallery'")
    while "browse" not in held and time.monotonic() < until:
        page.wait_for_timeout(20)
    (job,) = [job for job in filled.jobs.all() if job.kind == "scan"]  # Previews are made as well.
    finish(filled.jobs, job.id)
    page.wait_for_timeout(300)  # The news about the end arrives.
    for name in ("jobs", "browse"):
        route, reply = held[name]
        route.fulfill(response=reply)
        page.wait_for_timeout(100)
    expect(page.locator(".tile img.ready").first).to_be_visible()
    expect(page.get_by_text("Looking for files")).to_have_count(0)


def test_the_last_address_wins_while_a_tool_opens(open_page: OpenPage) -> None:
    page = open_page()
    page.get_by_role("heading", level=1).wait_for()
    held: list[Any] = []
    page.route("**/addons/cards/style.css*", held.append)
    with page.expect_request("**/addons/cards/style.css*"):
        page.evaluate("() => { location.hash = '#/cards'; }")
    page.evaluate("() => { location.hash = '#/cards/stats'; }")
    page.wait_for_timeout(500)  # Enough for a second try that does not wait for the first.
    held[0].continue_()
    tab = page.get_by_role("group", name="Parts of Cards").get_by_role("button", name="Statistics")
    expect(tab).to_have_attribute("aria-current", "page")
    page.wait_for_timeout(500)
    expect(tab).to_have_attribute("aria-current", "page")
    expect(page.locator(".addon-cards")).to_have_count(1)
    expect(page.get_by_role("heading", level=1)).to_be_focused()


def test_loading_never_takes_the_focus_from_somebody_who_types(open_page: OpenPage) -> None:
    page = open_page("#/")
    held: list[Any] = []
    page.route("**/browse", held.append)
    page.get_by_role("link", name="Gallery").first.click()
    page.get_by_role("searchbox").click()
    page.keyboard.type("pict")
    until = time.monotonic() + 5
    while not held and time.monotonic() < until:
        page.wait_for_timeout(20)
    page.unroute("**/browse")  # This also lets the held request go on.
    expect(page.locator(".tile img.ready").first).to_be_visible()
    page.keyboard.type("ure")
    expect(page.get_by_role("searchbox")).to_have_value("picture")


def test_a_source_never_shows_the_tags_of_the_one_before(open_page: OpenPage, filled: Application) -> None:
    booru_of(filled).library.avoid("openapi", ["old_tag"])
    page = open_page(OPEN_API, expect="Failed to load resource")
    expect(page.get_by_role("button", name="Remove old_tag")).to_be_visible()
    held: list[Any] = []
    page.route("**/library?*", held.append)
    page.evaluate("location.hash = '#/booru/gallery'")
    expect(page.get_by_role("button", name="Source: Gallery")).to_be_visible()
    expect(page.get_by_role("button", name="Remove old_tag")).to_have_count(0)
    expect(page.get_by_label("Excluded tags")).to_be_hidden()  # It could not be saved correctly yet.
    page.unroute("**/library?*")
    page.get_by_label("Excluded tags").fill("new_tag")
    page.get_by_label("Excluded tags").press("Enter")
    expect(page.get_by_role("button", name="Remove new_tag")).to_be_visible()
    assert booru_of(filled).library.avoided("openapi") == ["old_tag"]
    # If that fails, the same source can be chosen again.
    page.route("**/library?*", lambda route: route.fulfill(json={"error": "Please try again."}, status=400))
    page.evaluate("location.hash = '#/booru/openapi'")
    choice = page.locator(".booru-sources").get_by_role("button", name="Open API")
    expect(choice).to_be_visible()
    page.unroute("**/library?*")
    choice.click()
    expect(page.get_by_role("button", name="Remove old_tag")).to_be_visible()


# --- First start and login ---


def test_first_setup_and_a_forgotten_password(chromium: Any, folders: Folders, serve: Serve) -> None:
    opened: list[str] = []
    app = Application(folders, open_browser=opened.append)
    try:
        port = serve(app).port
        context = chromium.new_context()
        page = context.new_page()
        page.goto(f"http://127.0.0.1:{port}/")
        page.get_by_role("button", name="Open setup page").click()
        expect(page.get_by_text("opened in a new tab")).to_be_visible()
        page.goto("about:blank")
        page.goto(opened[-1])
        # The look comes first, and shows at once.
        page.get_by_role("button", name="Dark", exact=True).click()
        expect(page.locator("html")).to_have_attribute("data-theme", "dark")
        page.wait_for_function(
            "() => document.getAnimations().every(one => one.playState !== 'running')"
        )  # The colours fade.
        assert page.evaluate(CHECK_DESIGN) == []
        page.get_by_role("button", name="Next").click()
        expect(page.get_by_label("Your name")).to_be_focused()
        page.get_by_label("Your name").fill("Robin")
        page.get_by_role("button", name="Pink").click()
        assert page.evaluate(CHECK_DESIGN) == []
        page.get_by_label("Password", exact=True).fill(PASSWORD)
        page.get_by_label("Repeat the password").fill("something else")
        page.get_by_role("button", name="Finish").click()
        expect(page.get_by_role("alert")).to_have_text("The two passwords are different.")
        page.get_by_label("Repeat the password").fill(PASSWORD)
        page.get_by_role("button", name="Finish").click()
        expect(page.get_by_role("heading", name="Welcome, Robin")).to_be_visible()
        assert "setup" not in page.url
        owner = app.household.people.owner
        assert (owner.name, owner.colour) == ("Robin", "pink")
        assert page.evaluate(CHECK_DESIGN) == []
        page.reload()
        expect(page.get_by_role("heading", name="Welcome, Robin")).to_be_visible()
        page.get_by_role("button", name="Start using Veil").click()
        expect(page.locator(".addon-card").first).to_be_visible()
        expect(page.locator("html")).to_have_attribute("data-theme", "dark")
        # The gallery explains what is missing.
        page.get_by_role("link", name="Gallery").first.click()
        expect(page.get_by_role("button", name="Choose folder")).to_be_visible()

        app._setup_opened = -1000.0
        context.clear_cookies()
        page.goto(f"http://127.0.0.1:{port}/")
        page.reload()
        page.get_by_role("button", name="Forgot your password?").click()
        page.get_by_role("button", name="Choose a new password").click()
        expect(page.get_by_text("opened in a new tab")).to_be_visible()
        assert "#reset=" in opened[-1]
        page.goto("about:blank")
        page.goto(opened[-1])
        page.get_by_label("Password", exact=True).fill("a brand new password")
        page.get_by_label("Repeat the password").fill("a brand new password")
        page.get_by_role("button", name="Save password").click()
        expect(page.locator(".addon-card").first).to_be_visible()
        assert app.owner.verify("a brand new password") and not app.owner.verify(PASSWORD)
        context.close()
    finally:
        app.close()


def test_a_new_login_continues_where_the_user_was(open_page: OpenPage, filled: Application) -> None:
    # 401 asks for the login. Lists belong to a login, so the old one may be answered with 409 after that.
    page = open_page("#/gallery", expect="responded with a status of 4")
    expect(page.locator(".tile").first).to_be_visible()
    filled.end_session(None, filled.own.profile.id)
    page.get_by_role("searchbox").fill("beach")
    page.get_by_label("Password").fill("wrong password")
    page.get_by_role("button", name="Log in").click()
    expect(page.get_by_role("alert")).to_have_text("Wrong password.")
    page.get_by_label("Password").fill(PASSWORD)
    page.get_by_role("button", name="Log in").click()
    expect(page.locator(".tile")).to_have_count(1)


def test_the_back_button_does_not_take_the_login_away(open_page: OpenPage, filled: Application) -> None:
    page = open_page("#/gallery", expect="responded with a status of 4")
    page.evaluate("location.hash = '#/booru'")
    expect(page.get_by_role("heading", name="Boards", level=1)).to_be_visible()
    filled.end_session(None, filled.own.profile.id)
    page.evaluate("fetch('/api/addons').then(() => {})")
    page.evaluate("location.hash = '#/gallery'")
    login = page.get_by_role("dialog", name="Log in")
    expect(login).to_be_visible()
    page.evaluate("history.back()")
    page.wait_for_timeout(300)
    expect(login).to_be_visible()


def test_the_menu_fits_into_a_low_window(open_page: OpenPage) -> None:
    page = open_page(viewport={"width": 1280, "height": 480})
    menu = page.get_by_role("navigation", name="Main")
    box = menu.get_by_role("link", name="Settings").bounding_box()
    assert box is not None and box["y"] >= 0 and box["y"] + box["height"] <= 480
    link = menu.get_by_role("link", name="Media Downloader")
    link.scroll_into_view_if_needed()
    link.click()
    expect(page.get_by_role("heading", name="Media Downloader")).to_be_visible()
    page.keyboard.press("Alt+ArrowLeft")
    # Whoever comes from somewhere else sees where they are.
    page.evaluate("location.hash = '#/editor'")
    expect(page.get_by_role("heading", name="Editor")).to_be_visible()
    expect(menu.get_by_role("link", name="Editor")).to_be_in_viewport(ratio=0.95)
    page.evaluate("location.hash = '#/'")
    expect(menu.get_by_role("link", name="Home")).to_be_in_viewport(ratio=0.95)
    menu.get_by_role("link", name="Settings").click()
    expect(page.get_by_role("heading", name="Settings")).to_be_visible()


# --- Gallery ---


def test_gallery_from_search_to_zip(open_page: OpenPage, filled: Application) -> None:
    page = open_page("#/gallery")
    expect(page.get_by_text("62 files")).to_be_visible()
    page.get_by_role("searchbox").fill("picture 01")
    expect(page.locator(".tile")).to_have_count(11)
    page.locator(".tile").first.click()
    expect(page.get_by_text("1 of 11")).to_be_visible()
    first = page.locator(".stage-bar.top p").inner_text()
    page.keyboard.press("ArrowRight")
    expect(page.get_by_text("2 of 11")).to_be_visible()
    assert page.locator(".stage-bar.top p").inner_text() != first
    page.keyboard.press("s")
    expect(page.get_by_role("button", name="Remove from saved")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.locator(".tile .badge")).to_have_count(1)
    page.get_by_role("button", name="Saved", exact=True).click()
    expect(page.locator(".tile")).to_have_count(1)
    page.get_by_role("button", name="Download all").click()
    with page.expect_download() as download:
        page.locator(".toast").get_by_role("button", name="Download").click()
    names = zipfile.ZipFile(io.BytesIO(Path(download.value.path()).read_bytes())).namelist()
    assert len(names) == 1 and names[0].startswith("picture 01")
    page.get_by_role("button", name="Tasks").click()
    expect(page.get_by_role("dialog")).to_contain_text("Done")


def test_videos_play_and_broken_files_are_explained(open_page: OpenPage) -> None:
    page = open_page("#/gallery")
    page.get_by_role("searchbox").fill("holiday/")
    expect(page.locator(".tile")).to_have_count(2)
    page.get_by_role("button", name="beach.webm").click()
    expect(page.get_by_role("button", name="Play or pause")).to_be_visible()
    page.wait_for_function("() => document.querySelector('.stage video')?.currentTime > 0.1")
    page.keyboard.press(" ")
    page.wait_for_function("() => document.querySelector('.stage video').paused")
    page.keyboard.press("Escape")
    page.get_by_role("button", name="broken.jpg").click()
    expect(page.get_by_text("This file cannot be shown here.")).to_be_visible()
    expect(page.get_by_role("link", name="Download", exact=True)).to_be_visible()


def test_a_slideshow_waits_until_a_video_ends(open_page: OpenPage) -> None:
    page = open_page("#/gallery")
    page.evaluate("import('/kit/prefs.js').then(({ setPrefs }) => setPrefs({ slideSeconds: 0.3 }))")
    page.get_by_role("searchbox").fill("beach")
    page.keyboard.press("Enter")
    expect(page.locator(".tile")).to_have_count(1)
    page.get_by_role("searchbox").fill("holiday/")
    expect(page.locator(".tile")).to_have_count(2)
    page.get_by_role("button", name="beach.webm").click()
    video = page.locator(".viewer video")
    expect(video).to_be_visible()
    video.evaluate("one => { one.pause(); one.playbackRate = 1; }")
    page.get_by_role("button", name="Slideshow", exact=True).click()
    expect(page.get_by_text("Slideshow: the next one comes when this video ends.")).to_be_visible()
    assert not video.evaluate("one => one.loop")
    video.evaluate("one => one.pause()")
    page.wait_for_timeout(900)  # Three pictures would have come and gone.
    expect(video).to_be_visible()
    page.get_by_role("button", name="Details", exact=True).click()
    expect(page.get_by_text("The next one comes when this video ends.", exact=True)).to_be_visible()
    before = page.locator(".stage-bar").first.inner_text()
    video.evaluate("one => { one.currentTime = 0; return one.play(); }")
    page.wait_for_function("before => document.querySelector('.stage-bar').innerText !== before", arg=before)


def test_a_video_the_browser_does_not_know_is_explained(
    open_page: OpenPage, filled: Application, tmp_path: Path
) -> None:
    (tmp_path / "media" / "old film.avi").write_bytes(b"RIFF" + bytes(500))
    page = open_page("#/gallery")
    page.get_by_role("button", name="old film.avi").click()
    expect(page.get_by_text("This browser cannot play this video.")).to_be_visible()
    expect(page.get_by_text("open it with a video player")).to_be_visible()


def test_folders_are_chosen_by_clicking(
    open_page: OpenPage, filled: Application, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    summer = tmp_path / "Pictures" / "Summer"
    summer.mkdir(parents=True)
    (summer / "sun.png").write_bytes(picture(7))
    heif = pytest.importorskip("pillow_heif")
    heif.from_pillow(Image.new("RGB", (300, 200), (9, 99, 200))).save(summer / "phone.heic")
    monkeypatch.setattr(picker, "places", lambda: [tmp_path / "Pictures"])
    filled.addons.addons["gallery"].context.settings.set("folders", [])
    page = open_page("#/gallery")
    page.get_by_role("button", name="Choose folder").click()
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_role("button", name="Pictures")).to_be_focused()
    expect(dialog.get_by_role("button", name="Choose this folder")).to_be_disabled()
    page.keyboard.press("Enter")
    dialog.get_by_role("button", name="Summer").click()
    expect(dialog.get_by_text("There are no more folders inside.")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    dialog.get_by_role("button", name="Back").click()
    expect(dialog.get_by_role("button", name="Summer")).to_be_focused()
    page.keyboard.press("Enter")
    dialog.get_by_role("button", name="Choose this folder").click()
    expect(page.locator(".tile img.ready")).to_have_count(2)
    # A photo of an iPhone is shown in a browser that does not know its format.
    page.get_by_role("button", name="phone.heic").click()
    page.wait_for_function("() => document.querySelector('.stage img')?.naturalWidth === 300")
    page.keyboard.press("Escape")
    page.get_by_role("button", name="Sort and filter").click()
    assert page.evaluate(CHECK_DESIGN) == []
    page.get_by_role("button", name="Change folders").click()
    page.get_by_role("button", name="Remove Summer").click()
    page.get_by_role("button", name="Save", exact=True).click()
    expect(page.get_by_role("button", name="Choose folder")).to_be_visible()


def test_order_filter_and_folder(open_page: OpenPage, tmp_path: Path) -> None:
    page = open_page("#/gallery")
    expect(page.locator(".tile").first).to_have_attribute("aria-label", "picture 000.png")
    page.get_by_role("button", name="Sort and filter").click()
    page.get_by_role("button", name="Oldest first", exact=True).click()
    page.get_by_role("dialog").get_by_role("button", name="Videos", exact=True).click()
    page.get_by_role("button", name="Close").click()
    expect(page.locator(".tile")).to_have_count(1)
    page.reload()
    expect(page.locator(".tile")).to_have_count(1)  # The choice is kept.
    page.locator(".tile").first.click()
    page.get_by_role("button", name="Details", exact=True).click()
    page.get_by_role("button", name="Show this folder").click()
    expect(page.get_by_role("navigation", name="Current location").get_by_text("holiday")).to_be_visible()
    expect(page.locator(".tile")).to_have_count(2)  # Everything in the folder, not only the videos.
    page.get_by_role("link", name="media", exact=True).click()
    page.get_by_role("link", name="All items").click()
    expect(page.get_by_text("62 files")).to_be_visible()
    # New files appear, but never while somebody is looking at others.
    (tmp_path / "media" / "new.png").write_bytes(picture(99))
    page.locator(".tile").nth(3).focus()
    page.get_by_role("button", name="Refresh folder").click()
    expect(page.get_by_text("63 files")).to_be_visible()


def test_the_homepage_loads_nothing_twice(open_page: OpenPage, filled: Application) -> None:
    page = open_page("")
    address = page.url
    page.goto("about:blank")  # So that no question of the first visit is still on its way.
    asked: list[str] = []
    page.on("request", lambda request: asked.append(request.url.partition("/api/")[2].partition("?")[0]))
    with page.expect_response("**/api/jobs"):  # The last one, after the live news.
        page.goto(address)
    expect(page.locator(".addon-card").first).to_be_visible()
    page.wait_for_load_state("load")
    page.wait_for_timeout(300)
    asked = [path for path in asked if path]
    twice = {path for path in asked if asked.count(path) > 1}
    assert not twice, asked
    # News still arrive.
    with page.expect_response("**/api/addons"):
        filled.events.publish("addons", {})


def test_a_long_list_loads_only_what_is_visible(
    open_page: OpenPage, filled: Application, tmp_path: Path
) -> None:
    many = tmp_path / "media" / "many"
    many.mkdir()
    for number in range(3000):
        (many / f"{number:04}.png").touch()
        os.utime(many / f"{number:04}.png", (1_800_000_000 - number, 1_800_000_000 - number))
    index = filled.addons.addons["gallery"].index  # type: ignore[attr-defined]
    index.scan(lambda: None, lambda seen: None)
    asked: list[str] = []
    page = open_page()
    page.on("request", lambda request: asked.append(request.url) if "/items?" in request.url else None)
    page.get_by_role("link", name="Gallery").first.click()
    expect(page.get_by_text("3,062 files")).to_be_visible()
    expect(page.get_by_role("button", name="0000.png")).to_be_visible()
    page.evaluate("() => scrollTo(0, document.documentElement.scrollHeight)")
    expect(page.get_by_role("button", name="picture 059.png")).to_be_visible()
    assert len(asked) <= 4, "the middle of the list is never loaded"
    assert page.locator(".tile").count() < 120
    page.get_by_role("button", name="picture 059.png").click()
    for _ in range(3):
        page.keyboard.press("ArrowLeft")
    expect(page.get_by_text("3,057 of 3,062")).to_be_visible()


def test_touch_opens_swipes_and_zooms(open_page: OpenPage) -> None:
    page = open_page("#/gallery", **PHONE)
    page.locator(".tile").nth(1).tap()
    expect(page.get_by_text("2 of 62")).to_be_visible()
    touch = page.context.new_cdp_session(page)

    def drag(*points: tuple[int, int]) -> None:
        for number, (x, y) in enumerate(points):
            kind = "touchStart" if not number else "touchMove"
            touch.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": [{"x": x, "y": y}]})
        touch.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})

    drag((300, 300), (200, 300), (100, 300))
    expect(page.get_by_text("3 of 62")).to_be_visible()
    page.touchscreen.tap(180, 300)
    page.touchscreen.tap(180, 300)
    page.wait_for_function(
        "() => document.querySelector('.stage img').style.transform.includes('scale(2.5)')"
    )
    page.touchscreen.tap(180, 300)
    page.touchscreen.tap(180, 300)
    page.wait_for_function("() => !document.querySelector('.stage img').style.transform")
    drag((180, 250), (180, 350), (180, 450))
    expect(page.get_by_role("dialog")).to_have_count(0)


# --- Boards ---


def test_booru_from_search_to_saved(open_page: OpenPage, filled: Application) -> None:
    page = open_page(OPEN_API)
    expect(page.locator(".tile img.ready").first).to_be_visible()
    search = page.get_by_label("Search tags")
    search.fill("two words, cat")
    search.press("Enter")
    expect(page.get_by_role("button", name="Remove two_words")).to_be_visible()
    page.get_by_role("button", name="Pin this search").click()
    expect(page.get_by_role("group", name="Pinned searches")).to_contain_text("two_words, cat")
    expect(page.locator(".tile").first).to_be_visible()
    page.locator(".tile").first.click()
    page.get_by_role("button", name="Save", exact=True).click()
    page.get_by_role("button", name="Details", exact=True).click()
    link = page.get_by_role("link", name="Open the original page").get_attribute("href")
    assert link == "https://open.example/index.php?page=post&s=view&id=900000"
    page.get_by_role("button", name="Exclude tag_0").click()
    expect(page.get_by_role("button", name="Remove tag_0")).to_be_visible()
    expect(page.get_by_role("button", name="tag_0", exact=True)).to_have_count(0)
    page.get_by_role("button", name="Saved", exact=True).click()
    expect(page.locator(".tile")).to_have_count(1)
    library = booru_of(filled).library.everything("openapi")
    assert library["pinned"] == [["two_words", "cat"]] and library["avoid"] == ["tag_0"]
    page.get_by_role("button", name="Remove all").click()
    page.get_by_role("dialog").get_by_role("button", name="Remove all").click()
    expect(page.get_by_text("Nothing saved yet")).to_be_visible()


def rate(web: FakeWeb, rating: Callable[[int], str], total: int) -> None:
    """Give every post of the example source a rating and a matching tag."""

    def page(seen: Seen) -> Answer:
        if "/index.php" not in seen.path:
            return Answer(headers={"Content-Type": "image/png"}, body=picture(1))
        body = open_api_page(seen.path, total).decode()
        for number in range(total):
            word = rating(number)
            body = body.replace(f'tags="tag_{number}"', f'tags="{word}_{number} {word}" rating="{word}"')
        return Answer(headers={"Content-Type": "text/xml"}, body=body.encode())

    web.pages["open.example"] = page


def test_a_post_is_saved_into_a_gallery_folder(
    open_page: OpenPage, filled: Application, tmp_path: Path
) -> None:
    page = open_page(OPEN_API, **PHONE)
    page.locator(".tile").first.tap()
    page.get_by_role("button", name="Save to a Gallery folder").tap()
    expect(page.get_by_text("Saved to “media”.")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    (saved,) = (tmp_path / "media" / "Open API").iterdir()
    assert saved.name.startswith("900000 ")
    page.get_by_role("button", name="Save to a Gallery folder").tap()
    expect(page.get_by_text("This post is already in “media”.")).to_be_visible()
    page.get_by_role("button", name="Close", exact=True).tap()

    # With two folders, Veil asks once and remembers the answer.
    (tmp_path / "second").mkdir()
    folders = filled.addons.addons["gallery"].context.settings
    folders.set("folders", [str(tmp_path / "media"), str(tmp_path / "second")])
    page.locator(".tile").nth(1).tap()
    page.evaluate("localStorage.removeItem('veil.last-folder')")
    page.get_by_role("button", name="Save to a Gallery folder").focus()
    page.keyboard.press("Enter")
    expect(page.get_by_role("button", name="media")).to_be_focused()
    assert page.evaluate(CHECK_DESIGN) == []
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Enter")
    expect(page.get_by_text("Saved to “second”.")).to_be_visible()
    page.get_by_role("button", name="Next", exact=True).last.tap()
    page.get_by_role("button", name="Save to a Gallery folder").tap()
    expect(page.get_by_text("Saved to “second”.")).to_have_count(2)
    assert len(list((tmp_path / "second" / "Open API").iterdir())) == 2
    page.get_by_role("button", name="Close", exact=True).tap()
    page.get_by_role("link", name="Gallery").first.tap()
    page.get_by_role("searchbox").fill("open api")
    expect(page.locator(".tile img.ready")).to_have_count(3)

    # The Gallery stays open in the background, but shows what was added in the meantime.
    page.goto(page.url.split("#")[0] + OPEN_API)
    # The messages of the posts before must be gone. Otherwise they look like the one for this post.
    expect(page.get_by_text("Saved to “second”.")).to_have_count(0, timeout=20_000)
    page.locator(".tile").nth(4).tap()
    page.get_by_role("button", name="Save to a Gallery folder").tap()
    expect(page.get_by_text("Saved to “second”.")).to_be_visible()
    page.get_by_role("button", name="Close", exact=True).tap()
    page.get_by_role("link", name="Gallery").first.tap()
    expect(page.locator(".tile img.ready")).to_have_count(4)

    folders.set("folders", [])
    page.goto(page.url.split("#")[0] + OPEN_API)
    page.locator(".tile").first.tap()
    page.get_by_role("button", name="Save to a Gallery folder").tap()
    page.get_by_role("button", name="Open Gallery").tap()
    expect(page.get_by_role("button", name="Choose folder")).to_be_visible()


def test_hidden_posts_never_look_like_an_empty_search(open_page: OpenPage, web: FakeWeb) -> None:
    rate(web, lambda number: "safe" if number >= 60 else "explicit", 70)
    page = open_page(OPEN_API)
    expect(page.locator(".tile").first).to_be_visible()
    # With the keyboard alone, as with a gamepad.
    page.get_by_role("button", name="Filter by rating").focus()
    page.keyboard.press("Enter")
    expect(page.get_by_role("dialog").get_by_role("button", name="Everything")).to_be_focused()
    page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowRight")
    page.keyboard.press("Enter")
    assert page.evaluate(CHECK_DESIGN) == []
    page.keyboard.press("Escape")
    expect(page.locator(".tile")).to_have_count(10)
    expect(page.get_by_text("10 posts · 60 hidden by your filters")).to_be_visible()
    page.reload()
    expect(page.locator(".tile")).to_have_count(10)
    # Tags to avoid work the same way.
    page.get_by_label("Excluded tags").fill("safe")
    page.get_by_label("Excluded tags").press("Enter")
    expect(page.get_by_text("Your filters hide all 70 posts")).to_be_visible()
    page.get_by_role("button", name="Remove safe").click()
    expect(page.locator(".tile")).to_have_count(10)


def test_looking_for_posts_that_are_not_hidden_can_go_on(open_page: OpenPage, web: FakeWeb) -> None:
    rate(web, lambda number: "safe" if number >= 460 else "explicit", 470)
    page = open_page(OPEN_API)
    page.get_by_label("Excluded tags").fill("explicit")
    page.get_by_label("Excluded tags").press("Enter")
    expect(page.get_by_text("Your filters hide everything that was found so far.")).to_be_visible()
    page.get_by_role("button", name="Try again").click()
    expect(page.locator(".tile")).to_have_count(10)


LATE_ANSWERS = """
async first => {
  const { createFeed } = await import('/kit/feed.js');
  const answer = (names, more) => ({ items: names, cursor: 'c', reset: false, more: false, loading: false, hidden: 0, ...more });
  const waiting = [];
  const seen = [];
  const feed = createFeed({ load: () => new Promise(done => waiting.push(done)), changed: () => seen.push(...feed.items()) });
  const pause = () => new Promise(done => setTimeout(done, 20));
  if (first === 'search') {
    let done;
    void feed.start(new Promise(resolve => { done = resolve; }));
    feed.replace(answer(['good']));   // The filter changed while the search was under way.
    done(answer(['good', 'avoided']));
    await pause();
    waiting.shift()?.(answer(['good']));
  } else {
    await feed.start(Promise.resolve(answer(['good'])));
    feed.need(0);
    feed.replace(answer(['good']));   // The filter changed while more posts were under way.
    waiting.shift()(answer(['avoided']));
  }
  await pause();
  return { items: feed.items(), seen, loading: feed.state.loading };
}
"""


@pytest.mark.parametrize("late", ["search", "more"])
def test_a_late_answer_does_not_bring_hidden_posts_back(late: str, open_page: OpenPage) -> None:
    result = open_page().evaluate(LATE_ANSWERS, late)
    assert result["items"] == ["good"] and "avoided" not in result["seen"]
    assert not result["loading"]


def test_sources_are_added_and_removed(open_page: OpenPage) -> None:
    page = open_page("#/booru")
    page.get_by_role("button", name="Add a source").click()
    page.get_by_label("Addresses").fill("https://nowhere.example/")
    page.get_by_role("button", name="Add", exact=True).click()
    expect(page.get_by_role("dialog").locator("li")).to_contain_text("https://nowhere.example/")
    expect(page.get_by_role("dialog").locator("li .spinner")).to_have_count(0)
    page.get_by_role("button", name="Close").click()
    page.get_by_role("button", name="Sources").click()
    page.get_by_role("button", name="Remove Open API").click()
    page.get_by_role("button", name="Remove", exact=True).click()
    page.get_by_role("button", name="Close").click()
    expect(page.locator(".booru-sources button")).to_have_count(3)


def test_lists_of_older_versions_are_taken_over(open_page: OpenPage, filled: Application) -> None:
    page = open_page(expect="400")
    post = "https://open.example//images/2601/old.jpg"
    page.evaluate(
        "values => { for (const [key, value] of Object.entries(values)) localStorage.setItem(key, JSON.stringify(value)); }",
        {
            "veil.saved.openapi.v1": [{"id": "p1", "url": post, "source": "openapi", "tags": ["cat"]}],
            "veil.pinned.openapi.v1": [{"tags": ["cat", "dog"]}],
            "veil.avoid.openapi.v1": ["rain"],
            "veil.saved.gallery.v1": [{"url": "https://gone.example/a.jpg"}],
            "veil.saved.local.v1": [{"relative": "holiday/beach.webm"}],
        },
    )
    page.goto(page.url + OPEN_API)
    expect(page.get_by_role("group", name="Pinned searches")).to_contain_text("cat, dog")
    library = booru_of(filled).library.everything("openapi")
    assert [item["url"] for item in library["saved"]] == [post]
    assert library["avoid"] == ["rain"]
    page.get_by_role("link", name="Gallery").first.click()
    page.get_by_role("button", name="Saved", exact=True).click()
    expect(page.get_by_role("button", name="beach.webm, saved")).to_be_visible()
    assert not json.loads(
        page.evaluate("JSON.stringify(Object.keys(localStorage).filter(k => k.endsWith('.v1')))")
    )


# --- Another device ---


def test_a_phone_joins_with_the_qr_code_and_gets_help(
    open_page: OpenPage, filled: Application, chromium: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    links: list[str] = []
    draw = qr.qr_code

    def keep(text: str) -> Any:
        links.append(text)
        return draw(text)

    monkeypatch.setattr(qr, "qr_code", keep)
    page = open_page()
    page.get_by_role("button", name="Connect a phone").click()
    page.get_by_text("Allow devices on my Wi-Fi").click()
    page.wait_for_selector(".qr, .pairing .problem")
    if not filled.network.public()["address"]:
        pytest.skip("this computer has no network")
    code = page.locator(".code").inner_text()
    agent = "Mozilla/5.0 (iPhone; CPU iPhone OS 26_0 like Mac OS X) AppleWebKit/605.1.15 Version/26.0 Mobile Safari/604.1"
    context = chromium.new_context(ignore_https_errors=True, user_agent=agent, **PHONE)
    phone = context.new_page()
    try:
        assert links[-1].startswith("https://")
        phone.goto(links[-1])
        assert "pair" not in phone.url
        phone.get_by_role("button", name="Connect this device").tap()
        expect(phone.get_by_text("This device is connected")).to_be_visible()
        expect(page.locator(".toast")).to_contain_text("Safari on iPhone is connected.")
        expect(page.get_by_role("dialog")).to_have_count(0)
        expect(page.get_by_role("button", name="Open to your Wi-Fi")).to_be_visible()
        phone.get_by_role("button", name="Show me how").tap()
        expect(phone.locator(".steps li")).to_have_count(3)
        expect(phone.locator(".steps")).to_contain_text("Certificate Trust Settings")
        assert phone.evaluate(CHECK_DESIGN) == []
        with phone.expect_download() as download:
            phone.get_by_role("link", name="Download certificate").tap()
        assert b"PRIVATE" not in Path(download.value.path()).read_bytes()
        # The short code belonged to the same pairing, so it is used up as well.
        context.clear_cookies()
        phone.reload()
        phone.get_by_role("button", name="Use a code instead").tap()
        phone.get_by_label("Six-digit code").fill(code)
        phone.get_by_role("button", name="Connect", exact=True).tap()
        expect(phone.get_by_role("alert")).to_contain_text("wrong or too old")
    finally:
        context.close()
        filled.network.switch(False)


# --- Settings ---


def test_settings_are_changed_with_clicks(open_page: OpenPage, filled: Application, tmp_path: Path) -> None:
    filled.background = BackgroundService(MacStartup(tmp_path / "agents"), ["/opt/veil"])
    page = open_page("#/settings", color_scheme="light")
    switch = page.get_by_role("switch", name="Run Veil automatically in the background")
    page.get_by_text("Run Veil automatically in the background").click()
    expect(switch).to_be_checked()
    expect(page.get_by_text("Veil starts when you log in")).to_be_visible()
    assert filled.background.state() == "on"
    page.get_by_text("Run Veil automatically in the background").click()
    expect(page.get_by_text("Veil only runs after you open it.")).to_be_visible()
    assert not list((tmp_path / "agents").iterdir())
    page.get_by_role("link", name="Appearance").click()
    page.get_by_role("button", name="Dark", exact=True).click()
    page.reload()
    expect(page.locator("html")).to_have_attribute("data-theme", "dark")
    page.get_by_role("link", name="Privacy & Security").click()
    page.get_by_role("button", name="Change password").click()
    page.get_by_label("Current password").fill(PASSWORD)
    page.get_by_label("New password", exact=True).fill("a brand new password")
    page.get_by_label("Repeat the new password").fill("a brand new password")
    page.get_by_role("dialog").get_by_role("button", name="Change password").click()
    expect(page.get_by_role("dialog")).to_have_count(0)
    assert filled.owner.verify("a brand new password")
    page.get_by_role("link", name="General", exact=True).click()
    page.get_by_role("button", name="Quit Veil").click()
    page.get_by_role("button", name="Quit", exact=True).click()
    expect(page.get_by_text("Veil has quit")).to_be_visible()


# --- Keyboard and gamepad ---


def test_a_program_is_set_up_with_one_click(
    open_page: OpenPage, filled: Application, web: FakeWeb, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = b"example"
    source = Source("https://programs.example/demo.zip", len(data), hashlib.sha256(data).hexdigest())
    demo = Package(
        "demo", "Demo", "Does nothing.", "3.1", "MIT", "https://demo.example", ("demo",), {"any": (source,)}
    )
    monkeypatch.setattr(filled.binaries, "_packages", {"demo": demo})
    web.pages["programs.example"] = Answer(body=b"3xample")
    page = open_page("#/settings/advanced")
    section = page.locator("section", has=page.get_by_role("heading", name="Helper programs"))
    expect(section).to_contain_text("Not set up")
    section.get_by_role("button", name="Set up").click()
    expect(section.get_by_role("heading", name="That did not work")).to_be_visible()
    expect(section).to_contain_text("not the expected file")
    assert page.evaluate(CHECK_DESIGN) == []
    web.pages["programs.example"] = Answer(body=data)
    section.get_by_role("button", name="Try again").click()
    expect(section).to_contain_text("Set up by Veil")
    section.get_by_role("button", name="Remove Demo").click()
    page.get_by_role("button", name="Remove", exact=True).click()
    expect(section).to_contain_text("Not set up")


def test_everything_works_with_the_keyboard(open_page: OpenPage) -> None:
    page = open_page()
    expect(page.locator(".addon-card").first).to_be_visible()
    page.keyboard.press("ArrowDown")
    expect(page.locator(".addon-card").first).to_be_focused()
    page.keyboard.press("Enter")
    expect(page.locator(".tile").first).to_be_visible()
    page.keyboard.press("/")  # The search over everything, and once more the one of this page.
    expect(page.get_by_role("searchbox", name="Search in Veil")).to_be_focused()
    page.keyboard.press("/")
    expect(page.get_by_role("searchbox")).to_be_focused()
    page.keyboard.press("ArrowDown")  # The quick filters come first.
    page.keyboard.press("ArrowDown")
    expect(page.locator(".tile").first).to_be_focused()
    page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowDown")
    # One row below the second picture. How many are in a row depends on how wide they are.
    below = 1 + page.evaluate(
        "[...document.querySelectorAll('.tile')].filter((tile, _, all) => tile.offsetTop === all[0].offsetTop && tile.getBoundingClientRect().top === all[0].getBoundingClientRect().top).length"
    )
    expect(page.locator(f'.tile[data-index="{below}"]')).to_be_focused()
    page.keyboard.press("Enter")
    expect(page.get_by_text(f"{below + 1} of 62")).to_be_visible()
    page.keyboard.press("ArrowRight")
    page.keyboard.press("Escape")
    expect(page.locator(f'.tile[data-index="{below + 1}"]')).to_be_focused()
    page.keyboard.press("]")
    expect(page.get_by_role("heading", name="Boards")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.locator(".addon-card").first).to_be_focused()


def test_veil_can_be_used_with_a_gamepad_alone(chromium: Any, filled: Application, server: Browser) -> None:
    """From the login to every screen, without a single touch, click or key."""
    filled.owner.set("Canção 7!")
    context = chromium.new_context(**DESKTOP, reduced_motion="reduce")
    context.add_init_script(FAKE_PAD)
    context.set_default_timeout(8000)
    page = context.new_page()
    problems: list[str] = []
    page.on("pageerror", lambda error: problems.append(str(error)))
    try:
        page.goto(f"http://127.0.0.1:{server.port}/")
        expect(page.get_by_label("Password")).to_be_focused()
        pad = Pad(page)

        # Log in with the on-screen keyboard, with accents, capitals and signs.
        pad.press("A")
        expect(page.locator(".keys")).to_be_visible()
        expect(page.locator(".prompts")).to_contain_text("LB")
        pad.type("Canção 7!x")
        pad.press("X")
        assert page.get_by_label("Password").input_value() == "Canção 7!"
        expect(page.locator(".keys-preview")).to_have_text("•" * 9)
        pad.press("START")
        expect(page.locator(".addon-card").first).to_be_focused()

        # Homepage, connect dialog and back.
        pad.go_to("Connect a phone", ("UP", "RIGHT"))
        pad.press("A")
        expect(page.get_by_role("dialog")).to_contain_text("Allow devices")
        for _ in range(12):  # The focus stays inside the dialog.
            pad.press("DOWN")
            assert page.evaluate("() => !!document.activeElement.closest('dialog')")
        pad.press("B")
        expect(page.get_by_role("dialog")).to_have_count(0)
        assert "Connect a phone" in pad.focused()

        # Gallery: search, open, zoom, save, details, slide over to a video.
        pad.press("RB")
        expect(page.locator(".tile").first).to_be_visible()
        pad.press("Y", "Y")  # The search over everything, and once more the one of this page.
        expect(page.get_by_role("searchbox", name="Search in Veil")).to_have_count(0)
        pad.type("holiday")
        pad.press("START")
        expect(page.locator(".tile")).to_have_count(2)
        pad.go_to("beach.webm", ("DOWN", "RIGHT", "LEFT"))
        expect(page.locator(".prompts")).to_contain_text("Open")
        pad.press("X")
        expect(page.get_by_role("button", name="beach.webm, saved")).to_be_focused()
        pad.press("A")
        page.wait_for_function("() => document.querySelector('.stage video')?.readyState > 1")
        pad.press("A")
        page.wait_for_function("() => document.querySelector('.stage video').paused")
        pad.press("DOWN")
        assert pad.focused() == "Play or pause"
        pad.press("RIGHT")
        assert pad.focused() == "Subtitles"
        pad.press("RIGHT")
        assert pad.focused() == "Position"
        pad.press("UP", "Y")
        expect(page.locator(".stage-panel")).to_be_visible()
        pad.press("B")
        expect(page.locator(".stage-panel")).to_have_count(0)
        pad.press("B")
        expect(page.get_by_role("dialog")).to_have_count(0)
        assert "beach.webm" in pad.focused()

        # Boards: choose a source, search, open a picture and zoom.
        pad.press("RB")
        expect(page.get_by_role("button", name="Open API")).to_be_visible()
        pad.go_to("Open API")
        pad.press("A")
        expect(page.locator(".tile").first).to_be_visible()
        pad.press("Y", "Y")
        pad.type("maçã")
        with page.expect_response("**/api/addons/booru/search"):
            pad.press("START")
        expect(page.get_by_role("button", name="Remove maçã")).to_be_visible()
        expect(page.locator(".tile").first).to_be_visible()
        pad.go_to("tag_", ("DOWN",))
        pad.press("A")
        expect(page.locator(".stage img")).to_be_visible()
        pad.press("RT")
        page.wait_for_function("() => document.querySelector('.stage img').style.transform.includes('scale')")
        pad.press("LT", "RB")
        expect(page.get_by_text("2 of")).to_be_visible()
        pad.press("DOWN")
        pad.go_to("Save to a Gallery folder", ("RIGHT",))
        pad.press("A")
        expect(page.get_by_text("Saved to “media”.")).to_be_visible()
        pad.press("B")
        expect(page.get_by_role("dialog")).to_have_count(0)
        pad.go_to("Filter by rating", ("UP", "RIGHT"))
        pad.press("A")
        expect(page.get_by_role("dialog").get_by_role("button", name="Everything")).to_be_focused()
        pad.press("RIGHT", "RIGHT", "A")
        expect(page.get_by_text("hide all")).to_be_visible()
        pad.press("LEFT", "LEFT", "A", "B")
        expect(page.get_by_role("dialog")).to_have_count(0)

        # Settings: every section can be reached, and the theme changed.
        pad.press("START")
        expect(page.get_by_role("heading", name="Settings")).to_be_visible()
        pad.go_to("Appearance", ("DOWN",))
        pad.press("A")
        pad.go_to("Match this device", ("RIGHT",))
        pad.walk_to("Dark")
        pad.press("A")
        expect(page.locator("html")).to_have_attribute("data-theme", "dark")
        pad.go_to("General")
        pad.press("A")
        pad.go_to("Quit Veil", ("RIGHT", "DOWN"))
        pad.press("B")
        expect(page.locator(".addon-card").first).to_be_focused()
        assert problems == []
    finally:
        context.close()


@pytest.mark.parametrize("dismissible", [True, False])
def test_escape_never_closes_a_window_that_wants_to_stay(open_page: OpenPage, dismissible: bool) -> None:
    """Browsers close a window at the second press, whatever it says. In a book, that once closed more than a panel."""
    page = open_page("#/")
    expect(page.locator(".addon-card").first).to_be_visible()
    page.evaluate(
        """dismissible => import('/kit/dialog.js').then(({ showModal }) => {
          const dialog = Object.assign(document.createElement('dialog'), { id: 'stays', innerHTML: '<button data-first>One</button>' });
          let left = 3;
          dialog.addEventListener('cancel', event => { if (dismissible && left) { left -= 1; event.preventDefault(); } });
          void showModal(dialog, { dismissible });
        })""",
        dismissible,
    )
    for _ in range(3):
        page.keyboard.press("Escape")
        expect(page.locator("#stays")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.locator("#stays")).to_have_count(0 if dismissible else 1)


def test_the_on_screen_keyboard_can_be_used_by_touch(open_page: OpenPage) -> None:
    page = open_page("#/settings/gamepad", **PHONE)
    page.get_by_role("group", name="On-screen keyboard").get_by_role("button", name="Always").tap()
    page.get_by_role("link", name="Gallery").first.tap()
    page.get_by_role("searchbox").tap()
    expect(page.locator(".keys")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    for char in "beach":
        page.locator(f'.key[data-key="{char}"]').tap()
    expect(page.get_by_role("searchbox")).to_have_value("beach")
    expect(page.locator(".tile")).to_have_count(1)
    page.locator('.key[data-key="Close keyboard"]').tap()
    expect(page.locator(".keys")).to_have_count(0)


def test_numbers_are_typed_with_the_keys_of_the_on_screen_keyboard(open_page: OpenPage) -> None:
    """A browser empties a field for numbers that holds a half finished one, such as "1." or "-"."""
    page = open_page("#/settings/gamepad", **PHONE)
    page.get_by_role("group", name="On-screen keyboard").get_by_role("button", name="Always").tap()
    page.evaluate("place => { location.hash = place; }", "#/meds/edit/new")
    dose = page.get_by_label("Strength per unit")
    dose.tap()
    keys, preview = page.locator(".keys"), page.locator(".keys-preview")
    for name, shown, value in (
        ("1", "1", "1"),
        (".", "1.", "1"),
        ("5", "1.5", "1.5"),
        ("Delete", "1.", "1"),
        ("2", "1.2", "1.2"),
    ):
        keys.locator(f'.key[data-key="{name}"]').tap()
        expect(preview).to_have_text(shown)
        expect(dose).to_have_value(value)
    assert page.evaluate(CHECK_DESIGN) == []
    expect(keys.locator('.key[data-key="g"], .key[data-key="-"], .key[data-key="Space"]')).to_have_count(0)
    keys.locator('.key[data-key="Clear"]').tap()
    expect(dose).to_have_value("")


def test_unknown_gamepads_get_a_picture_of_the_button(open_page: OpenPage) -> None:
    page = open_page()
    names = page.evaluate(
        "async () => { const { padFamily } = await import('/input/pad.js');"
        " return ['Xbox 360 (045e)', 'DualSense Wireless (054c)', 'Pro Controller (057e)', 'Some Pad (1234)'].map(padFamily); }"
    )
    assert names == ["xbox", "playstation", "nintendo", "generic"]


def test_a_fault_of_the_program_is_never_shown_as_code(open_page: OpenPage) -> None:
    page = open_page("#/", expect="Failed to load resource")
    page.route("**/addons/text/index.js*", lambda route: route.abort())
    page.evaluate("location.hash = '#/text'")
    main = page.locator("main")
    expect(main).to_contain_text("This page could not be opened")
    expect(main).to_contain_text("Something went wrong. Please try again.")
    page.unroute("**/addons/text/index.js*")
    page.get_by_role("button", name="Try again").click()
