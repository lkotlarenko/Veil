# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The Media Downloader in a real browser: lists, sound, subtitles, own choices and the way to other addons."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tests.browser import CHECK_DESIGN, FAKE_PAD, OpenPage, Pad, playwright  # type: ignore[attr-defined]
from tests.captions import pretend_translator
from tests.helpers import Answer, FakeWeb
from tests.looks import CHECK_STRUCTURE, LOOKS
from tests.test_downloader import MP4
from tests.test_downloader_more import playlist, rich
from tests.tools import film, needs_tools, pretend_speech, use_tools
from veil.app import Application

expect = playwright.expect
DESKTOP = {"viewport": {"width": 1280, "height": 800}}
PHONE = {"viewport": {"width": 320, "height": 640}, "has_touch": True, "is_mobile": True}
SIZES = pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
SLOW = 30_000


class Site:
    """A website whose pages the tests write themselves."""

    def __init__(self, web: FakeWeb) -> None:
        self.web = web

    def site(self, path: str, body: bytes | str, kind: str = "text/html") -> str:
        data = body.encode() if isinstance(body, str) else body
        self.web.pages[f"videos.example{path}"] = Answer(200, {"Content-Type": kind}, data)
        return f"http://videos.example{path}"


@pytest.fixture
def clip(tmp_path: Path) -> bytes:
    return film(tmp_path / "clip.mp4", *MP4).read_bytes()


@pytest.fixture
def site(web: FakeWeb, filled: Application) -> Any:
    use_tools(filled)
    filled.addons.addons["downloader"].context.settings.set("enabled", True)
    return Site(web)


@pytest.fixture
def songs(filled: Application, tmp_path: Path) -> Path:
    (tmp_path / "songs").mkdir()
    filled.addons.addons["tunes"].context.settings.set("folders", [str(tmp_path / "songs")])
    return tmp_path / "songs"


def look(page: Any, url: str, title: str) -> None:
    page.get_by_label("Address of the page").fill(url)
    page.get_by_role("button", name="Look for videos").click()
    expect(page.get_by_role("heading", name=title)).to_be_visible(timeout=SLOW)


def saved(page: Any) -> None:
    page.get_by_role("button", name="Save", exact=True).click()
    expect(page.get_by_role("heading", name="saved").or_(page.get_by_role("heading", name="Saved"))).to_be_visible(timeout=SLOW)  # fmt: skip


@needs_tools
@SIZES
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_some_videos_of_a_list_are_saved(
    open_page: OpenPage, site: Any, clip: bytes, tmp_path: Path, size: dict[str, Any], theme: str
) -> None:
    url = playlist(site, clip, 9)
    page = open_page("#/downloader", color_scheme=theme, **size)
    look(page, url, "All parts")
    expect(page.get_by_text("9 of 9 videos chosen")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == [], "list"
    page.get_by_role("button", name="Choose none").click()
    expect(page.get_by_role("button", name="Save", exact=True)).to_be_disabled()
    page.get_by_role("searchbox", name="Filter by name").fill("part 2")
    expect(page.get_by_role("checkbox", name="Part")).to_have_count(1)
    page.get_by_role("button", name="Choose all").click()
    page.get_by_role("searchbox", name="Filter by name").fill("")
    page.get_by_role("checkbox", name="Part 7").check()
    expect(page.get_by_text("2 of 9 videos chosen")).to_be_visible()
    page.get_by_text("Number the files").click()
    saved(page)
    expect(page.get_by_role("heading", name="2 of 2 videos saved")).to_be_visible()
    expect(page.get_by_text("In “media / Downloads”.")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == [], "saved"
    names = sorted(path.name for path in (tmp_path / "media" / "Downloads").iterdir())
    assert names == ["02 Part 2.mp4", "07 Part 7.mp4"]
    page.get_by_role("button", name="Use in another tool: 02 Part 2.mp4").click()
    expect(page.get_by_role("dialog").get_by_role("button", name="Change the format")).to_be_visible()


@needs_tools
@SIZES
def test_only_sound_goes_to_the_folder_with_the_music(
    open_page: OpenPage, site: Any, clip: bytes, songs: Path, size: dict[str, Any]
) -> None:
    page = open_page("#/downloader", **size)
    look(page, rich(site, clip), "Sea song")
    expect(page.get_by_text("The results appear in Gallery right away.")).to_be_visible()
    page.get_by_role("button", name="Audio only (M4A)").click()
    expect(page.get_by_role("button", name="Audio only (M4A)")).to_be_focused()
    expect(page.get_by_text("The results appear in Tunes right away.")).to_be_visible()
    page.get_by_text("More choices").click()
    expect(page.get_by_role("switch", name="Cover and names")).to_be_checked()
    expect(page.get_by_text("Subtitles", exact=True)).to_have_count(0)
    assert page.evaluate(CHECK_DESIGN) == [], "choices"
    saved(page)
    assert [path.name for path in songs.rglob("*.m4a")] == ["Sea song.m4a"]
    page.get_by_role("button", name="Open Tunes").click()
    expect(page.get_by_role("list", name="Songs")).to_contain_text("Sea song")
    assert page.evaluate(CHECK_DESIGN) == []


@needs_tools
def test_a_video_goes_straight_into_another_addon(
    open_page: OpenPage, site: Any, clip: bytes, filled: Application, tmp_path: Path
) -> None:
    page = open_page("#/downloader")
    look(page, rich(site, clip), "Sea song")
    page.get_by_role("group", name="Save to").get_by_role("button", name="Drop").click()
    expect(page.get_by_text("The results appear in Gallery right away.")).to_be_hidden()
    saved(page)
    expect(page.get_by_text("In Drop.")).to_be_visible()
    assert not (tmp_path / "media" / "Downloads").exists()
    page.get_by_role("button", name="Another video").click()
    look(page, "http://videos.example/rich", "Sea song")
    saved(page)
    page.get_by_role("button", name="Save to Drop").click()
    expect(page.get_by_text("is in Drop.")).to_be_visible()
    page.get_by_role("button", name="Edit", exact=True).click()
    expect(page.get_by_role("heading", name="Sea song.mp4")).to_be_visible()  # Open in the Editor already.


@needs_tools
@pytest.mark.parametrize("look_of", ["small-largest", "phone-wide-letters", "desktop-wide-letters"])
@pytest.mark.parametrize("language", ["es", "pt-BR"])
def test_long_words_and_large_letters_have_room(
    open_page: OpenPage, site: Any, clip: bytes, songs: Path, language: str, look_of: str
) -> None:
    options, prefs = LOOKS[look_of]
    page = open_page("#/downloader", locale=language, **options)
    page.evaluate("prefs => localStorage.setItem('veil.prefs', JSON.stringify(prefs))", {"guideSeen": True, **prefs})  # fmt: skip
    page.reload()
    for url, title in ((playlist(site, clip, 9), "All parts"), (rich(site, clip), "Sea song")):
        page.locator("main input:visible").first.fill(url)
        page.keyboard.press("Enter")
        expect(page.get_by_role("heading", name=title)).to_be_visible(timeout=SLOW)
        if font := prefs.get("font"):
            page.evaluate("font => document.documentElement.style.setProperty('--font', font)", font)
        page.locator("summary").click()
        assert [*page.evaluate(CHECK_DESIGN), *page.evaluate(CHECK_STRUCTURE)] == [], title
        if title == "All parts":
            page.locator(".dl-list input").first.wait_for()
            page.reload()


@needs_tools
@SIZES
def test_own_choices_are_kept_under_a_name(
    open_page: OpenPage, site: Any, clip: bytes, size: dict[str, Any]
) -> None:
    page = open_page("#/downloader", **size)
    url = rich(site, clip)
    look(page, url, "Sea song")
    page.get_by_text("More choices").click()
    page.get_by_role("group", name="Kind of file").get_by_role("button", name="MKV").click()
    page.get_by_role("switch", name="Chapters").click()
    page.get_by_role("button", name="My choices").click()
    page.get_by_role("dialog").get_by_text("Save as preset…").click()
    page.get_by_label("Name", exact=True).fill("For the train")
    page.get_by_role("dialog").get_by_role("button", name="Save").click()
    expect(page.get_by_text("Saved.")).to_be_visible()
    page.get_by_role("button", name="Audio only (MP3)").click()
    page.get_by_role("button", name="My choices").click()
    expect(page.get_by_role("dialog").get_by_text("For the train")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    page.get_by_role("dialog").get_by_text("For the train").click()
    expect(page.get_by_role("button", name="Audio only (MP3)")).to_have_attribute("aria-pressed", "false")
    expect(page.get_by_role("switch", name="Chapters")).not_to_be_checked()
    expect(page.get_by_role("group", name="Kind of file").get_by_role("button", name="MKV")).to_have_attribute("aria-pressed", "true")  # fmt: skip
    page.get_by_role("button", name="My choices").click()
    page.get_by_role("dialog").get_by_text("Delete a preset…").click()
    page.get_by_role("dialog").get_by_text("For the train").click()
    expect(page.get_by_role("dialog")).to_have_count(0)
    page.get_by_role("button", name="My choices").click()
    expect(page.get_by_role("dialog").get_by_text("Save as preset…")).to_be_visible()
    expect(page.get_by_text("For the train")).to_have_count(0)


@needs_tools
def test_a_list_is_saved_with_a_gamepad_alone(
    open_page: OpenPage, site: Any, clip: bytes, tmp_path: Path
) -> None:
    url = playlist(site, clip, 2)
    page = open_page("#/")
    page.context.add_init_script(FAKE_PAD)
    page.goto(page.url.split("#")[0] + "#/downloader")
    page.reload()
    pad = Pad(page)
    expect(page.get_by_label("Address of the page")).to_be_focused()
    pad.press("A")
    pad.type(url)
    pad.press("START")
    expect(page.get_by_role("heading", name="All parts")).to_be_visible(timeout=SLOW)
    pad.go_to("Part 1", ("DOWN", "UP"))
    pad.press("A")
    expect(page.get_by_text("1 of 2 videos chosen")).to_be_visible()
    pad.walk_to("Save")
    pad.press("A")
    expect(page.get_by_role("heading", name="Saved")).to_be_visible(timeout=SLOW)
    assert [path.name for path in (tmp_path / "media" / "Downloads").iterdir()] == ["Part 2.mp4"]


@needs_tools
@SIZES
def test_a_video_is_saved_with_subtitles_from_veil(
    open_page: OpenPage, site: Any, clip: bytes, monkeypatch: pytest.MonkeyPatch, size: dict[str, Any]
) -> None:
    pretend_speech(monkeypatch)
    pretend_translator(monkeypatch)
    page = open_page("#/downloader", **size)
    look(page, rich(site, clip), "Sea song")
    switch = page.get_by_role("switch", name="Write subtitles after the download")
    switch.click()
    dialog = page.get_by_role("dialog", name="Subtitles for your downloads")
    expect(dialog).to_be_visible()
    page.keyboard.press("Escape")  # Whoever does not choose anything gets none.
    expect(dialog).to_be_hidden()
    expect(switch).not_to_be_checked()
    switch.click()
    dialog.get_by_role("group", name="Translate into").get_by_role("button", name="Spanish").click()
    dialog.get_by_role("button", name="Use this").click()
    expect(switch).to_be_checked()
    expect(page.get_by_text("In the language that is spoken, and translated: Spanish.")).to_be_visible()
    what = page.get_by_role("group", name="What to save")
    what.get_by_role("button", name="Audio only (M4A)").click()
    expect(switch).to_be_hidden()  # Nobody reads along with a song.
    what.get_by_role("button").first.click()
    assert page.evaluate(CHECK_DESIGN) == []
    saved(page)
    expect(page.get_by_text("With subtitles from Veil.")).to_be_visible()


@needs_tools
@SIZES
def test_sound_goes_into_the_library_and_the_choice_is_remembered(
    open_page: OpenPage, site: Any, clip: bytes, songs: Path, size: dict[str, Any]
) -> None:
    page = open_page("#/downloader", **size)
    look(page, rich(site, clip), "Sea song")
    page.get_by_role("button", name="Audio only (M4A)").click()
    page.get_by_role("button", name="Library of Tunes").click()
    expect(page.get_by_text("Folder in Tunes")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == [], "library"
    saved(page)
    expect(page.get_by_text("In Tunes.")).to_be_visible()
    assert [path.name for path in songs.rglob("*.m4a")] == ["Nora Lind - Sea song.m4a"]
    page.reload()
    look(page, rich(site, clip), "Sea song")
    expect(page.get_by_role("button", name="Library of Tunes")).to_have_attribute("aria-pressed", "true")


@needs_tools
@SIZES
def test_a_refused_video_can_be_tried_with_a_newer_program(
    open_page: OpenPage, filled: Application, site: Any, monkeypatch: pytest.MonkeyPatch, size: dict[str, Any]
) -> None:
    answers = [{"problem": "robot"}, {"title": "Found it", "sizes": [[720, 1000]]}]
    looked: list[str] = []

    def run_script(job: Any, name: str, task: bytes, *, timeout: float, watch: Any) -> None:
        watch(json.dumps(answers.pop(0)).encode() + b"\n")

    monkeypatch.setattr(filled.addons.addons["downloader"].context, "run_script", run_script)
    monkeypatch.setattr(filled.binaries, "look", looked.append)
    page = open_page("#/downloader", **size)
    page.get_by_label("Address of the page").fill("http://videos.example/refused")
    page.get_by_role("button", name="Look for videos").click()
    expect(page.get_by_role("main").get_by_text("The website wants proof")).to_be_visible(timeout=SLOW)
    assert page.evaluate(CHECK_DESIGN) == []
    page.get_by_role("button", name="Update yt-dlp and try again").click()
    expect(page.get_by_role("heading", name="Found it")).to_be_visible(timeout=SLOW)
    assert looked == ["yt-dlp"]


@needs_tools
@SIZES
def test_a_long_title_leaves_room_for_the_buttons_in_the_tasks(
    open_page: OpenPage, filled: Application, site: Any, clip: bytes, size: dict[str, Any]
) -> None:
    title = ("A very long title of a video that somebody gave it " * 4).strip()
    page = open_page("#/downloader", **size)
    look(page, playlist(site, clip, 2), "All parts")
    saved(page)
    filled.jobs._database.write("UPDATE jobs SET title = ?, file = 'clip.mp4', size = 9", title)
    page.reload()
    page.get_by_role("button", name="Tasks").first.click()
    dialog = page.get_by_role("dialog")
    button = dialog.get_by_role("button", name="Download", exact=True).first
    expect(button).to_be_visible()
    inside = dialog.evaluate(
        "(box, button) => { const [a, b] = [box, button].map(one => one.getBoundingClientRect()); return b.left >= a.left && b.right <= a.right; }",
        button.element_handle(),
    )
    assert inside and page.evaluate(CHECK_DESIGN) == []


@needs_tools
@SIZES
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_the_history_finds_downloads_again_and_is_cleared(
    open_page: OpenPage, site: Any, clip: bytes, size: dict[str, Any], theme: str
) -> None:
    page = open_page("#/downloader", color_scheme=theme, **size)
    look(page, playlist(site, clip, 3), "All parts")
    saved(page)
    page.get_by_role("button", name="History").click()
    rows = page.get_by_role("list", name="History").get_by_role("listitem")
    expect(rows).to_have_count(3)
    expect(rows.first).to_contain_text("videos.example")
    assert page.evaluate(CHECK_DESIGN) == [] and page.evaluate(CHECK_STRUCTURE) == []
    field = page.get_by_role("searchbox", name="Search your downloads")
    field.fill("part 2")
    expect(rows).to_have_count(1)
    with page.expect_download() as download:
        rows.first.get_by_role("button", name="Download: ").click()
    assert download.value.suggested_filename == "Part 2.mp4"
    page.get_by_role("button", name="Did not work").click()
    expect(page.get_by_role("heading", name="No matches")).to_be_visible()
    page.get_by_role("button", name="All", exact=True).click()
    page.get_by_role("button", name="Download again").click()
    expect(page.get_by_role("heading", name="Saved")).to_be_visible(timeout=SLOW)
    page.go_back()
    field.fill("")
    expect(rows).to_have_count(4)
    page.get_by_role("button", name="More: ").first.click()
    page.get_by_role("dialog").get_by_role("button", name="Remove from the history").click()
    expect(rows).to_have_count(3)
    page.get_by_role("button", name="Clear history").click()
    page.get_by_role("dialog").get_by_role("button", name="Clear history").click()
    expect(page.get_by_role("heading", name="No downloads yet")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
