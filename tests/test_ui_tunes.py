# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tunes in a real browser: the library, the player, playlists, podcasts and every kind of input."""

from __future__ import annotations

import os
import re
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
from tests.helpers import Answer, FakeWeb, finish, wait_for
from tests.music import mp3, wav
from tests.test_downloader_more import playlist, rich
from tests.test_tunes_podcasts import FEED, XML, feed, item, ranged
from tests.tools import film, needs_tools, use_tools
from veil.addons.tunes.addon import TunesAddon
from veil.addons.tunes.library import Choice
from veil.app import Application

expect = playwright.expect
DESKTOP = {"viewport": {"width": 1280, "height": 800}}
PHONE = {"viewport": {"width": 320, "height": 640}, "has_touch": True, "is_mobile": True}


@pytest.fixture
def tunes(filled: Application) -> TunesAddon:
    addon = filled.addons.addons["tunes"]
    assert isinstance(addon, TunesAddon)
    return addon


@pytest.fixture
def music(tunes: TunesAddon, tmp_path: Path) -> Path:
    """Two albums with covers, and a song that says nothing about itself."""
    folder = tmp_path / "music"
    long = "A song with quite a long name that does not fit on a small screen"
    for number, title in enumerate(["First light", long, "Last boat"], 1):
        mp3(folder / f"Nora/Rivers/{number}.mp3", 100, title=title, artist="Nora", album="Rivers", genre="Folk", year=2019, track=number, cover=1)  # fmt: skip
    for number in (1, 2):
        mp3(folder / f"Ben/Hits/{number}.mp3", 80, title=f"Hit {number}", artist="Ben", album="Hits", genre="Pop", track=number, cover=2)  # fmt: skip
    wav(folder / "waves.wav", 3)
    (folder / "Nora/Rivers/1.lrc").write_text("[00:00.00]Here we go\n[00:40.00]Down the river\n[01:10.00]Home", "utf-8")  # fmt: skip
    tunes.context.settings.set("folders", [str(folder)])
    assert finish(tunes.context._jobs, tunes.start_scan()["id"]).state == "succeeded"
    return folder


def songs(tunes: TunesAddon, **choice: str) -> list[int]:
    return tunes.library.ids(Choice(**choice))


def row(page: Any, title: str) -> Any:
    return page.locator(".tn-row, .order > li").filter(has_text=title).first


def play_button(page: Any) -> Any:
    return page.locator(".tn-now .tn-play, .tn-bar [data-play]").first


def plays(page: Any, title: str) -> None:
    expect(page.locator(".tn-bar .tn-title, .tn-now-title").first).to_have_text(title)
    expect(page.get_by_role("button", name="Pause", exact=True).first).to_be_visible()


def seek(page: Any, seconds: float) -> None:
    page.locator(".tn-place").wait_for()
    page.evaluate("at => { const place = document.querySelector('.tn-place .range'); place.value = at; for (const name of ['input', 'change']) place.dispatchEvent(new Event(name)); }", seconds)  # fmt: skip


# --- The library ---


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_every_page_is_easy_to_read(open_page: OpenPage, tunes: TunesAddon, music: Path, web: FakeWeb, theme: str, size: dict[str, Any]) -> None:  # fmt: skip
    web.pages["pod.example/feed"] = Answer(200, XML, feed(item(1), item(2)))
    web.pages["pod.example/cover.png"] = Answer(200, {"Content-Type": "image/png"}, picture(3, 300, 300))
    show = tunes.podcasts.follow(FEED)
    episode = tunes.podcasts.page(show)["episodes"][0]["id"]
    ids = songs(tunes, sort="file")
    playlist = tunes.playlists.save(0, "A list for a very long evening at the river")
    tunes.playlists.add(playlist, ids)
    for song in ids:
        tunes.listening.heard(song, 90)
    first = tunes.library.describe(ids[3:4])[0]
    page = open_page("#/tunes", color_scheme=theme, **size)
    expect(page.get_by_role("heading", name="New in your library")).to_be_visible()
    row_of = ["", "songs", "songs/loved", "albums", "artists", "genres", "places", f"album/{first['album_id']}", f"artist/{first['artist_id']}", "genre/Folk",
              f"song/{first['id']}", "mix/new", "playlists", f"playlists/{playlist}", "podcasts", f"podcasts/{show}", f"podcasts/{show}/{episode}", "statistics", "now"]  # fmt: skip
    for path in row_of:
        page.evaluate("path => { location.hash = `#/tunes/${path}`; }", path)
        expect(page.locator(".tn-page > *").first).to_be_visible()
        expect(page.get_by_text("Loading")).to_have_count(0)
        assert page.evaluate(CHECK_DESIGN) == [], path


def test_the_library_finds_and_sorts(open_page: OpenPage, music: Path) -> None:
    page = open_page("#/tunes/songs", **DESKTOP)
    expect(page.locator(".tn-row")).to_have_count(6)
    page.get_by_role("searchbox").fill("nora boat")
    expect(page.locator(".tn-row")).to_have_count(1)
    page.get_by_role("searchbox").fill("nothing like this")
    expect(page.get_by_role("heading", name="Nothing found")).to_be_visible()
    page.get_by_role("searchbox").fill("")
    page.get_by_role("button", name="Sort").click()
    page.get_by_role("button", name="Longest").click()
    expect(page.locator(".tn-row .tn-title").last).to_have_text("waves")
    page.get_by_role("button", name="Favorite: Hit 1", exact=True).click()
    page.get_by_role("button", name="Favorites").click()
    expect(page.locator(".tn-row .tn-title")).to_have_text(["Hit 1"])
    page.get_by_role("button", name="Artists").click()
    page.get_by_role("button", name=re.compile("Nora")).click()
    expect(page.get_by_role("heading", name="Nora")).to_be_visible()
    page.get_by_role("button", name=re.compile("Rivers")).first.click()
    expect(page.locator(".tn-row .tn-number")).to_have_text(["1", "2", "3"])
    for name in ("Nora", "Artists"):
        page.get_by_role("button", name="Back", exact=True).click()
        expect(page.get_by_text(name).first).to_be_visible()
    page.get_by_role("button", name="Folders").click()
    page.get_by_role("button", name=re.compile("music")).click()
    page.get_by_role("button", name=re.compile("^Ben")).click()
    expect(page.locator(".tn-row")).to_have_count(2)


def test_without_music_the_page_says_what_to_do(open_page: OpenPage, tunes: TunesAddon) -> None:
    page = open_page("#/tunes", **DESKTOP)
    expect(page.get_by_role("heading", name="Where is your music?")).to_be_visible()
    page.get_by_role("button", name="Podcasts").click()
    expect(page.get_by_role("heading", name="No podcasts yet")).to_be_visible()


# --- The player ---


def test_songs_play_one_after_another(open_page: OpenPage, tunes: TunesAddon, music: Path) -> None:
    page = open_page(f"#/tunes/album/{tunes.library.albums('Rivers')[0][0]['id']}", **DESKTOP)
    row(page, "First light").get_by_role("button").first.click()
    plays(page, "First light")
    expect(row(page, "First light")).to_have_class(re.compile("now"))
    page.get_by_role("button", name="Open the player: First light").click()
    expect(page.get_by_role("heading", name="First light")).to_be_visible()
    expect(page.locator(".order > li")).to_have_count(2)
    seek(page, 98)
    expect(page.locator(".tn-now-title")).to_have_text(re.compile("quite a long name"), timeout=10_000)
    expect(page.locator(".tn-play")).to_have_attribute("aria-label", "Pause")
    expect(page.locator(".order > li")).to_have_count(1)
    page.get_by_role("button", name="Next song").click()
    expect(page.locator(".tn-now-title")).to_have_text("Last boat")
    page.get_by_role("button", name="Previous song").click()
    expect(page.locator(".tn-now-title")).to_have_text(re.compile("quite a long name"))
    page.locator(".tn-play").click()
    expect(page.locator(".tn-play")).to_have_attribute("aria-label", "Play")


def test_songs_blend_into_each_other(open_page: OpenPage, tunes: TunesAddon, music: Path) -> None:
    page = open_page("#/tunes/songs", **DESKTOP)
    row(page, "Hit 2").get_by_role("button").first.click()
    page.get_by_role("button", name=re.compile("Open the player")).click()
    page.get_by_role("button", name="Sound", exact=True).click()
    page.get_by_role("slider", name="Crossfade").fill("6")
    seek(page, 73)
    expect(page.locator(".tn-now-title")).to_have_text("Last boat", timeout=15_000)
    assert page.evaluate("() => navigator.mediaSession.metadata.title") == "Last boat"


def test_the_player_remembers_and_waits(open_page: OpenPage, tunes: TunesAddon, music: Path) -> None:
    page = open_page("#/tunes/songs", **DESKTOP)
    row(page, "Hit 1").get_by_role("button").first.click()
    page.get_by_role("button", name=re.compile("Open the player")).click()
    seek(page, 50)
    page.locator(".tn-play").click()
    page.reload()
    expect(page.locator(".tn-now-title")).to_have_text("Hit 1")
    expect(page.locator(".tn-place .tn-time").first).to_have_text(re.compile("0:5"))
    expect(page.locator(".tn-play")).to_have_attribute("aria-label", "Play")
    page.locator(".tn-play").click()
    expect(page.locator(".tn-play")).to_have_attribute("aria-label", "Pause")
    expect(page.locator(".tn-place .tn-time").first).to_have_text(re.compile("0:5[1-9]"))


def test_the_light_behind_the_cover_never_makes_the_page_wider(open_page: OpenPage, music: Path) -> None:
    for width in (320, 683, 991, 1100):
        page = open_page("#/tunes/songs", viewport={"width": width, "height": 640})
        row(page, "Hit 1").get_by_role("button").first.click()
        page.evaluate("place => { location.hash = place; }", "#/tunes/now")
        expect(page.locator(".tn-glow > img")).to_be_attached()
        assert page.evaluate("document.documentElement.scrollWidth - innerWidth") <= 0, width


def test_music_goes_on_in_other_addons(open_page: OpenPage, tunes: TunesAddon, music: Path) -> None:
    page = open_page("#/tunes/songs", **DESKTOP)
    row(page, "Hit 1").get_by_role("button").first.click()
    plays(page, "Hit 1")
    for other in ("notes", "math", "cards", "text", "kana", "meds", "drop", "calendar"):
        page.evaluate("path => { location.hash = `#/${path}`; }", other)
        expect(page.locator("main h1").first).to_be_visible()
    page.evaluate("() => { location.hash = '#/tunes'; }")
    plays(page, "Hit 1")
    page.get_by_role("button", name="Pause").click()
    wait_for(lambda: page.evaluate("() => navigator.mediaSession.playbackState") == "paused")


def test_what_was_heard_is_counted(open_page: OpenPage, tunes: TunesAddon, music: Path) -> None:
    page = open_page("#/tunes/songs", **DESKTOP)
    row(page, "waves").get_by_role("button").first.click()
    wait_for(lambda: tunes.listening.statistics("week")["plays"] == 1, 15)
    assert tunes.listening.statistics("week")["songs"][0]["name"] == "waves"


def test_lyrics_move_along(open_page: OpenPage, tunes: TunesAddon, music: Path) -> None:
    page = open_page("#/tunes/songs", **DESKTOP)
    row(page, "First light").get_by_role("button").first.click()
    page.get_by_role("button", name=re.compile("Open the player")).click()
    page.get_by_role("button", name="Lyrics").click()
    now = page.locator(".tn-lyric[aria-current]")
    expect(now).to_have_text("Here we go")
    page.get_by_role("button", name="Down the river").click()
    expect(now).to_have_text("Down the river")
    expect(page.locator(".tn-place .tn-time").first).to_have_text(re.compile("0:4"))


def test_the_queue_can_be_changed(open_page: OpenPage, tunes: TunesAddon, music: Path) -> None:
    page = open_page("#/tunes/songs", **DESKTOP)
    row(page, "Hit 2").get_by_role("button").first.click()
    expect(page.get_by_role("button", name=re.compile("Open the player"))).to_be_visible()  # It has a queue.
    row(page, "First light").get_by_role("button", name="More").click()
    page.get_by_role("button", name="Play next").click()
    page.get_by_role("button", name=re.compile("Open the player")).click()
    titles = page.locator(".order .tn-title")
    expect(titles.first).to_have_text("First light")
    count = titles.count()
    page.get_by_role("button", name="Down: First light").click()
    expect(titles.nth(1)).to_have_text("First light")
    page.get_by_role("button", name="Remove from queue: First light").first.click()
    expect(titles).to_have_count(count - 1)
    page.get_by_role("button", name="Shuffle").click()
    expect(page.get_by_role("button", name="Shuffle")).to_have_attribute("aria-pressed", "true")
    page.get_by_role("button", name="Repeat off").click()
    page.get_by_role("button", name="Repeat all").click()
    expect(page.get_by_role("button", name="Repeat this song")).to_be_visible()
    page.get_by_role("button", name="Clear queue").click()
    expect(titles).to_have_count(0)


def test_the_sleep_timer_speed_and_equalizer(open_page: OpenPage, tunes: TunesAddon, music: Path) -> None:
    page = open_page("#/tunes/songs", **DESKTOP)
    row(page, "Hit 1").get_by_role("button").first.click()
    page.get_by_role("button", name=re.compile("Open the player")).click()
    page.get_by_role("button", name="Sleep timer").click()
    page.get_by_role("button", name="At the end of this song").click()
    page.get_by_role("button", name="Speed").click()
    page.get_by_role("button", name=re.compile("^2×")).click()
    page.get_by_role("button", name="Sound", exact=True).click()
    page.get_by_role("button", name=re.compile("More bass")).first.click()
    seek(page, 77)
    expect(page.locator(".tn-now-title")).to_have_text("Hit 2", timeout=10_000)
    expect(page.locator(".tn-play")).to_have_attribute("aria-label", "Play")
    expect(page.get_by_role("button", name="Sleep timer")).to_be_visible()


# --- Playlists and podcasts ---


def test_a_playlist_is_made_and_arranged(open_page: OpenPage, tunes: TunesAddon, music: Path) -> None:
    page = open_page("#/tunes/songs", **DESKTOP)
    for name in ("Hit 1", "Last boat"):
        row(page, name).get_by_role("button", name="More").click()
        page.get_by_role("button", name="Add to a playlist").click()
        if name == "Hit 1":
            page.get_by_role("button", name="New playlist…").click()
            page.get_by_role("textbox").fill("Evening")
            page.get_by_role("button", name="Save").click()
        else:
            page.get_by_role("button", name=re.compile("Evening")).click()
        expect(page.get_by_role("dialog")).to_have_count(0)
    page.get_by_role("button", name="Playlists").click()
    page.get_by_role("button", name=re.compile("Evening")).click()
    expect(page.locator(".tn-row .tn-title")).to_have_text(["Hit 1", "Last boat"])
    page.get_by_role("button", name="Change the order").click()
    page.get_by_role("button", name="Up: Last boat").click()
    [playlist] = tunes.playlists.all()
    wait_for(lambda: [song["title"] for song in tunes.playlists.show(playlist["id"])["songs"]] == ["Last boat", "Hit 1"])  # fmt: skip
    page.get_by_role("button", name="Remove: Hit 1").click()
    wait_for(lambda: len(tunes.playlists.songs(playlist["id"])) == 1)
    with page.expect_download() as download:
        page.get_by_role("button", name="More: Evening").click()
        page.get_by_role("button", name="Save as a playlist file").click()
    assert download.value.suggested_filename == "Evening.m3u8"


@needs_tools
def test_a_song_is_cut_in_the_editor_and_comes_back(open_page: OpenPage, filled: Application, tunes: TunesAddon, music: Path) -> None:  # fmt: skip
    """Without a choice of a folder, the new sound lands next to the other songs."""
    use_tools(filled)
    song = next(item for item in tunes.library.describe(songs(tunes)) if item["title"] == "waves")
    page = open_page(f"#/tunes/song/{song['id']}")
    expect(page.get_by_role("heading", name="waves")).to_be_visible()
    page.get_by_role("button", name="Edit", exact=True).click()
    expect(page.get_by_role("heading", name="waves.wav")).to_be_visible(timeout=30_000)
    page.get_by_role("group", name="Tools").get_by_role("button", name="Export").click()
    expect(page.get_by_text("The results appear in Tunes right away.")).to_be_visible()
    page.get_by_role("button", name="Export sound").click()
    expect(page.get_by_role("heading", name="Finished")).to_be_visible(timeout=30_000)
    page.get_by_role("button", name="Open Tunes").click()
    wait_for(lambda: len(songs(tunes)) == 7)
    assert [path.parent.parent for path in music.rglob("waves.mp3")] == [music]


def test_a_podcast_is_followed_and_heard(open_page: OpenPage, tunes: TunesAddon, web: FakeWeb, tmp_path: Path) -> None:  # fmt: skip
    sound = mp3(tmp_path / "e.mp3", 200, chapters=[("Welcome", 0), ("Tea", 90_000)]).read_bytes()
    chapters = '<psc:chapters><psc:chapter start="0:00" title="Welcome"/><psc:chapter start="1:30" title="Tea"/></psc:chapters>'
    web.pages["pod.example/feed"] = Answer(200, XML, feed(item(1), item(2, chapters)))
    web.pages["pod.example"] = ranged(sound)
    web.pages["pod.example/cover.png"] = Answer(200, {"Content-Type": "image/png"}, picture(3, 300, 300))
    page = open_page("#/tunes/podcasts", **DESKTOP)
    page.get_by_role("button", name="Follow a podcast").click()
    page.get_by_role("textbox").fill("pod.example/feed")
    page.get_by_role("button", name="Follow", exact=True).click()
    expect(page.get_by_role("heading", name="Tea talk")).to_be_visible()
    row(page, "Part 2").get_by_role("button").first.click()
    expect(page.locator(".tn-now-title")).to_have_text("Part 2")
    page.get_by_role("button", name="Chapters").click()
    page.get_by_role("button", name=re.compile("Tea$")).click()
    expect(page.locator(".tn-place .tn-time").first).to_have_text(re.compile("1:3"))
    page.get_by_role("button", name="30 seconds ahead").click()
    expect(page.locator(".tn-place .tn-time").first).to_have_text(re.compile("2:0"))
    page.get_by_role("button", name="Speed").click()
    page.get_by_role("button", name=re.compile("^1.5×")).click()
    page.locator(".tn-play").click()
    wait_for(lambda: tunes.podcasts.going_on() != [])
    episode = (
        tunes.podcasts.newest()[0]["id"] if tunes.podcasts.newest() else 0
    )  # What has begun is no longer new.
    going = tunes.podcasts.going_on()[0]
    assert going["title"] == "Part 2" and going["position"] > 115 and going["speed"] == 1.5 and going["id"] != episode  # fmt: skip


# --- Every kind of input ---


def test_a_gamepad_plays_music(open_page: OpenPage, tunes: TunesAddon, music: Path) -> None:
    page = open_page("#/tunes/songs", **DESKTOP)
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    expect(page.locator(".tn-row").first).to_be_visible()
    pad = Pad(page)
    row(page, "Hit 1").get_by_role("button").first.focus()
    pad.press("A")
    plays(page, "Hit 1")
    page.locator(".tn-bar-song").focus()
    pad.press("A")
    expect(page.locator(".tn-now")).to_be_visible()
    page.locator(".tn-place .range").focus()
    pad.press("RIGHT")
    expect(page.locator(".tn-place .tn-time").first).to_have_text(re.compile("0:0[5-9]"))
    pad.press("A")
    expect(page.locator(".tn-play")).to_have_attribute("aria-label", "Play")
    pad.press("B")
    expect(page.locator(".tn-row").first).to_be_visible()


def test_a_silent_player_does_nothing(open_page: OpenPage, tunes: TunesAddon, music: Path) -> None:
    page = open_page("#/tunes/songs", **DESKTOP)
    row(page, "Hit 1").get_by_role("button").first.click()
    page.get_by_role("button", name=re.compile("Open the player")).click()
    page.wait_for_timeout(500)
    page.locator(".tn-play").click()
    page.wait_for_timeout(300)
    page.evaluate("() => { window.asked = 0; const ask = requestAnimationFrame; window.requestAnimationFrame = work => { window.asked += 1; return ask(work); }; const tick = setInterval; window.setInterval = (...rest) => { window.asked += 1; return tick(...rest); }; }")  # fmt: skip
    page.wait_for_timeout(700)
    assert page.evaluate("() => window.asked") == 0


# --- Songs from web pages ---


class Site:
    def __init__(self, web: FakeWeb) -> None:
        self.web = web

    def site(self, path: str, body: bytes | str, kind: str = "text/html") -> str:
        data = body.encode() if isinstance(body, str) else body
        self.web.pages[f"videos.example{path}"] = Answer(200, {"Content-Type": kind}, data)
        return f"http://videos.example{path}"


@needs_tools
@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_an_album_is_imported_from_a_web_page(
    open_page: OpenPage, filled: Application, tunes: TunesAddon, music: Path, web: FakeWeb, tmp_path: Path, size: Any, theme: str
) -> None:  # fmt: skip
    use_tools(filled)
    url = playlist(Site(web), film(tmp_path / "clip.mp4", "-c:v", "libx264", "-c:a", "aac").read_bytes(), 3)  # type: ignore[arg-type]
    page = open_page("#/tunes/songs", color_scheme=theme, **size)
    page.get_by_role("button", name="Import songs").click()
    expect(page.get_by_role("heading", name="Media Downloader is not ready yet")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == [], "not ready"
    filled.addons.addons["downloader"].context.settings.set("enabled", True)
    page.reload()
    page.get_by_label("Address of the page").fill(url)
    page.get_by_role("button", name="Look for songs").click()
    expect(page.get_by_role("heading", name="All parts")).to_be_visible(timeout=30_000)
    page.get_by_role("checkbox", name="Part 2").uncheck()
    expect(page.get_by_text("2 of 3 songs chosen")).to_be_visible()
    page.get_by_text("This is one album").click()
    page.get_by_role("button", name="Change: Playlist").click()
    page.get_by_role("dialog").get_by_role("button", name="New playlist…").click()
    page.get_by_role("dialog").get_by_label("Name").fill("On the road")
    page.get_by_role("dialog").get_by_role("button", name="Choose", exact=True).click()
    expect(page.get_by_text("On the road")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == [], "found"
    if shots := os.environ.get("SHOTS"):
        page.screenshot(path=f"{shots}/import-{theme}-{size['viewport']['width']}.png", full_page=True)
    page.get_by_role("button", name="Import", exact=True).click()
    expect(page.get_by_role("heading", name="2 of 2 songs are in your library")).to_be_visible(timeout=60_000)
    expect(page.get_by_role("list", name="Songs")).to_contain_text("Part 3")
    assert page.evaluate(CHECK_DESIGN) == [], "saved"
    if shots:
        page.screenshot(path=f"{shots}/imported-{theme}-{size['viewport']['width']}.png", full_page=True)
    assert sorted(path.name for path in (music).rglob("*Part*")) == ["01 - Part 1.m4a", "03 - Part 3.m4a"]
    page.get_by_role("button", name="Open the playlist").click()
    expect(page.get_by_role("heading", name="On the road")).to_be_visible()


@needs_tools
def test_one_imported_song_can_go_on_to_the_editor(
    open_page: OpenPage, filled: Application, music: Path, web: FakeWeb, tmp_path: Path
) -> None:  # fmt: skip
    use_tools(filled)
    filled.addons.addons["downloader"].context.settings.set("enabled", True)
    url = rich(Site(web), film(tmp_path / "clip.mp4", "-c:v", "libx264", "-c:a", "aac").read_bytes())  # type: ignore[arg-type]
    page = open_page("#/tunes/import", **DESKTOP)
    page.get_by_label("Address of the page").fill(url)
    page.get_by_role("button", name="Look for songs").click()
    page.get_by_role("button", name="Import", exact=True).click(timeout=30_000)
    expect(page.get_by_role("list", name="Songs")).to_contain_text("Sea song", timeout=60_000)
    page.get_by_role("button", name="Edit").first.click()
    wait_for(lambda: "#/editor" in page.url)
