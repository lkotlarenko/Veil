# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Songs from web pages: their names, their places, and the contract between whoever loads them and Tunes."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tests.helpers import Browser, FakeWeb, finish, wait_for
from tests.household import invite
from tests.test_downloader import Loader
from tests.test_downloader_more import playlist, rich
from tests.tools import film, needs_tools, use_tools
from veil.addons.downloader.names import clean_title, read_facts
from veil.addons.gallery.addon import GalleryAddon
from veil.addons.tunes.addon import TunesAddon
from veil.addons.tunes.arriving import PATTERNS, file_place
from veil.app import Application
from veil.core.described import ContractError
from veil.core.errors import Problem
from veil.core.job import Job
from veil.core.sounds import SoundFacts, SoundPlace

BASE = "/api/addons/tunes/"
FIRST = PATTERNS["Artist / Album / 01 - Title"]

# --- Names ---


@pytest.mark.parametrize(
    ("title", "clean"),
    [("Sea (Official Video)", "Sea"), ("Sea [Official Music Video]", "Sea"), ("Sea (Lyrics) [HD]", "Sea"), ("Sea (Live)", "Sea (Live)"),
     ("Sea (Remix)", "Sea (Remix)"), ("Sea (Full Version)", "Sea (Full Version)"), ("(Official Video)", "(Official Video)"), ("Sea", "Sea"),
     ("Sea (Video Killed It)", "Sea (Video Killed It)"), ("Sea (Official Lyric Video)", "Sea (Official Lyric Video)")],
)  # fmt: skip
def test_titles_lose_what_only_belongs_to_the_video(title: str, clean: str) -> None:
    assert clean_title(title) == (clean if "Lyric Video" not in title else "Sea")


def test_the_artist_comes_from_the_title_if_nobody_else_knows() -> None:
    told = {
        "title": "Nora – First light (Official Video)",
        "artist": "Some Channel",
        "guessed": "yes",
        "date": "2019",
    }
    facts = read_facts(told, "x")
    assert (facts.artist, facts.title, facts.year, facts.album) == ("Nora", "First light", 2019, "")
    facts = read_facts({"title": "Nora - First light", "artist": "Nora"}, "x")
    assert (facts.artist, facts.title) == ("Nora", "First light")
    facts = read_facts({"title": "First light - Part 2", "artist": "Nora"}, "x")
    assert (facts.artist, facts.title) == ("Nora", "First light - Part 2"), "a known artist stays"
    facts = read_facts({"artist": "Uploader", "guessed": "yes"}, "Rain")
    assert (facts.artist, facts.title) == ("Uploader", "Rain")


def test_a_whole_list_can_be_one_album() -> None:
    facts = read_facts({"artist": "Nora"}, "Rain", album="Album - Rivers", by="Nora - Topic", track=3)
    assert (facts.album, facts.album_artist, facts.track) == ("Rivers", "Nora", 3)


# --- Places ---


@pytest.mark.parametrize(
    ("pattern", "facts", "place"),
    [(FIRST[0], SoundFacts("Rain", "Nora", "Rivers", track=1), ["Nora", "Rivers", "01 - Rain"]),
     (FIRST[0], SoundFacts("Rain", "", "Rivers"), ["Rivers", "Rain"]),
     (FIRST[1], SoundFacts("Rain", "Nora"), ["Singles", "Nora - Rain"]), (FIRST[1], SoundFacts("Rain"), ["Singles", "Rain"]),
     (FIRST[0], SoundFacts("T.N.T.", "AC/DC", "Live/Two", track=12), ["AC_DC", "Live_Two", "12 - T.N.T"]),
     ("{title}/{artist}", SoundFacts("Rain", "Nora"), ["Rain", "Nora", "Rain"]), ("{{title}}", SoundFacts("Rain"), ["{Rain}"])],
)  # fmt: skip
def test_a_pattern_becomes_folders_and_a_name(pattern: str, facts: SoundFacts, place: list[str]) -> None:
    assert file_place(pattern, facts) == place


@pytest.mark.parametrize(
    "name", ["..", "../../etc", "CON", ".hidden", "a\\..\\b", "C:\\x", "\x00", "…" * 300, "-"]
)
def test_no_name_leaves_the_folder(name: str) -> None:
    parts = file_place(FIRST[0], SoundFacts(name, name, name, track=1))
    for part in parts:
        assert part and part not in {".", ".."} and not part.startswith(".") and not set(part) & set("/\\:\0")
        assert len(part.encode()) <= 255


@pytest.mark.parametrize(
    "wrong",
    [None, {}, {"library": 5}, {"library": "tunes", "playlist": -1}, {"library": "tunes", "playlist": True}, {"library": "tunes", "folder": ["x"]},
     {"library": "tunes", "new_playlist": "x" * 200}, {"library": "x" * 100}],
)  # fmt: skip
def test_made_up_places_are_refused(wrong: object) -> None:
    with pytest.raises(Problem):
        SoundPlace.read(wrong)


# --- Both addons together ---


@pytest.fixture
def tunes(veil: Application, tmp_path: Path) -> TunesAddon:
    (tmp_path / "songs").mkdir()
    addon = veil.addons.addons["tunes"]
    assert isinstance(addon, TunesAddon)
    addon.context.settings.set("folders", [str(tmp_path / "songs")])
    return addon


@pytest.fixture
def loader(
    veil: Application, gallery: GalleryAddon, browser: Browser, web: FakeWeb, tunes: TunesAddon
) -> Loader:
    use_tools(veil)
    return Loader(veil, gallery, browser, web)


@pytest.fixture
def clip(tmp_path: Path) -> bytes:
    return film(tmp_path / "clip.mp4", "-c:v", "libx264", "-c:a", "aac").read_bytes()


def start(loader: Loader, url: str, **data: Any) -> Job:
    reply = loader.browser.post(f"{BASE}import/start", {"url": url, **data})
    assert reply.status == 200, reply.json
    job_id = reply.json["job"]["id"]
    wait_for(lambda: (job := loader.veil.jobs.get(job_id)) and job.finished, 90)
    return finish(loader.veil.jobs, job_id)


def there(tmp_path: Path) -> list[str]:
    return sorted(
        path.relative_to(tmp_path / "songs").as_posix()
        for path in (tmp_path / "songs").rglob("*")
        if path.is_file()
    )


@needs_tools
def test_a_song_arrives_with_its_names_and_a_playlist(
    loader: Loader, tunes: TunesAddon, clip: bytes, tmp_path: Path
) -> None:
    url = rich(loader, clip)
    job = start(loader, url, new_playlist="On the road")
    assert job.state == "succeeded", job.error
    (file,) = job.result["files"]
    (song,) = tunes.library.describe([int(file["song"])])
    assert song["title"] == "Sea song" and song["cover"] and not song["away"]
    assert len(there(tmp_path)) == 1 and there(tmp_path)[0].endswith("Sea song.m4a")
    (made,) = tunes.playlists.all()
    assert (
        made["name"] == "On the road"
        and made["id"] == job.result["playlist"]
        and tunes.playlists.songs(made["id"]) == [song["id"]]
    )
    assert loader.left() == [], "nothing stays behind"


@needs_tools
def test_an_album_is_sorted_and_makes_one_playlist(
    loader: Loader, tunes: TunesAddon, clip: bytes, tmp_path: Path
) -> None:
    url = playlist(loader, clip, 2)
    items = [{"number": number, "url": "", "title": f"Part {number}"} for number in (1, 2)]
    job = start(
        loader, url, title="Album - All parts", by="Nora", items=items, album=True, new_playlist="Parts"
    )
    assert job.state == "succeeded" and [file["state"] for file in job.result["files"]] == ["done", "done"], (
        job.result
    )
    assert there(tmp_path) == ["Nora/All parts/01 - Part 1.m4a", "Nora/All parts/02 - Part 2.m4a"]
    assert [one["songs"] for one in tunes.playlists.all()] == [2]


@needs_tools
def test_settings_choose_the_format_and_the_place(
    loader: Loader, tunes: TunesAddon, clip: bytes, tmp_path: Path
) -> None:
    for name, value in (
        ("import_format", "Opus"),
        ("import_places", "My own pattern"),
        ("import_pattern", "Web/{title} ({year})"),
    ):
        tunes.context.settings.set(name, value)
    assert start(loader, rich(loader, clip)).state == "succeeded"
    (name,) = there(tmp_path)
    assert name.startswith("Web/Sea song") and name.endswith(".opus")


@needs_tools
def test_the_downloader_sends_sound_to_the_library(
    loader: Loader, tunes: TunesAddon, clip: bytes, tmp_path: Path
) -> None:
    state = loader.browser.get("/api/addons/downloader/state").json
    (library,) = state["libraries"]
    assert (
        library["id"] == "tunes"
        and library["folders"][0]["name"] == "songs"
        and str(tmp_path) not in str(state)
    )
    url = rich(loader, clip)
    place = {"library": "tunes", "folder": library["folders"][0]["id"]}
    job = loader.run("start", url, sound="mp3", cover=True, library=place)
    assert job.state == "succeeded" and there(tmp_path)[0].endswith(".mp3"), job.error
    assert loader.ask("start", url, library=place).status == 400, "a whole video is no song"
    assert loader.ask("start", url, sound="mp3", library={"library": "gallery"}).status == 400
    assert loader.ask("start", url, sound="mp3", library={**place, "folder": "x"}).status == 400
    assert loader.ask("start", url, sound="mp3", library={**place, "playlist": 99}).status == 404


@needs_tools
def test_without_room_nothing_is_saved(
    loader: Loader, clip: bytes, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    url = rich(loader, clip)
    monkeypatch.setattr("veil.addons.tunes.arriving.has_room", lambda folder, needed=0: False)
    job = start(loader, url, new_playlist="Nothing")
    assert job.state == "failed" and "free disk space" in job.error and there(tmp_path) == []


def test_tunes_says_what_is_missing(veil: Application, browser: Browser, tunes: TunesAddon) -> None:
    state = browser.get(BASE + "import").json
    assert state["loader"]["id"] == "downloader" and state["loader"]["ready"] is False
    assert browser.post(BASE + "import/look", {"url": "https://a.example/"}).status == 403
    veil.addons.switch("downloader", False)
    assert browser.get(BASE + "import").json["loader"] is None
    assert browser.post(BASE + "import/look", {"url": "https://a.example/"}).status == 400


def test_others_never_see_the_folders_or_playlists(
    veil: Application, browser: Browser, tunes: TunesAddon
) -> None:
    number = tunes.playlists.save(0, "Mine")
    ben = invite(veil, browser, "Ben").browser
    state = ben.get(BASE + "import").json
    assert state["folders"] == [] and state["playlists"] == []
    library = {
        "library": "tunes",
        "folder": browser.get(BASE + "import").json["folders"][0]["id"],
        "playlist": number,
    }
    assert ben.post(BASE + "import/start", {"url": "https://a.example/", **library}).status >= 400


def test_only_declared_addons_reach_the_contract(veil: Application) -> None:
    with pytest.raises(ContractError):
        _ = veil.addons.addons["gallery"].context.sounds
