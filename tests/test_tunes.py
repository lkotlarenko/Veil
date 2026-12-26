# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tunes: finding songs, reading what they say about themselves, playlists, mixes and statistics."""

from __future__ import annotations

import os
import shutil
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

from tests.helpers import Browser, finish
from tests.household import invite, open_folders
from tests.music import MOMENT, flac, mp3, wav
from tests.test_drop import put
from veil.addons.tunes.addon import TunesAddon
from veil.addons.tunes.library import MAX_IDS, Choice
from veil.addons.tunes.lyrics import read_lrc
from veil.app import Application
from veil.core.errors import Problem

API = "/api/addons/tunes"


@pytest.fixture
def music(tmp_path: Path) -> Path:
    folder = tmp_path / "music"
    folder.mkdir()
    return folder


def tunes_of(person: Any) -> TunesAddon:
    addon = person.addons.addons["tunes"]
    assert isinstance(addon, TunesAddon)
    return addon


@pytest.fixture
def tunes(veil: Application, music: Path) -> TunesAddon:
    addon = tunes_of(veil)
    addon.context.settings.set("folders", [str(music)])
    return addon


def scan(tunes: TunesAddon) -> dict[str, Any]:
    job = finish(tunes.context._jobs, tunes.start_scan()["id"])
    assert job.state == "succeeded", job.error
    return job.result


def album(music: Path, name: str = "Rivers", artist: str = "Nora", songs: int = 3, **more: Any) -> None:
    for number in range(1, songs + 1):
        mp3(music / artist / name / f"{number:02} song.mp3", 100 + number, title=f"{name} {number}", artist=artist, album=name, track=f"{number}/{songs}", **more)  # fmt: skip


def titles(tunes: TunesAddon, **choice: str) -> list[str]:
    return [song["title"] for song in tunes.library.songs(Choice(**choice))[0]]


# --- Reading ---


def test_songs_say_what_they_are(tunes: TunesAddon, music: Path) -> None:
    mp3(music / "a.mp3", 200, title="Água", artist="Nora", album="Rivers", album_artist="Nora & Band", genre="17", year="2019-05-01", track="3/12", cover=1)  # fmt: skip
    flac(
        music / "b.flac", 100, title="Blue", artist="Ben", genre="Jazz", date="1999", tracknumber="7", cover=2
    )
    wav(music / "nothing said.wav")
    assert scan(tunes) == {"songs": 3, "changed": 3, "read": 3}
    songs = {song["title"]: song for song in tunes.library.songs(Choice())[0]}
    assert set(songs) == {"Água", "Blue", "nothing said"}
    water, blue = songs["Água"], songs["Blue"]
    assert (water["artist"], water["album"], water["genre"], water["year"], water["track"], water["cover"]) == ("Nora", "Rivers", "Rock", 2019, 3, True)  # fmt: skip
    assert (blue["artist"], blue["genre"], blue["year"], blue["track"], round(blue["seconds"])) == ("Ben", "Jazz", 1999, 7, 100)  # fmt: skip
    assert abs(water["seconds"] - 200) < 1 and songs["nothing said"]["seconds"] == 1
    assert titles(tunes, search="agua NORA") == ["Água"], "accents and capitals do not matter"
    assert titles(tunes, search="100%") == []


def test_only_changes_are_read_again(tunes: TunesAddon, music: Path) -> None:
    album(music)
    assert scan(tunes)["read"] == 3
    assert scan(tunes) == {"songs": 3, "changed": 0, "read": 0}
    os.utime(music / "Nora/Rivers/01 song.mp3", (MOMENT + 5, MOMENT + 5))
    assert scan(tunes) == {"songs": 3, "changed": 1, "read": 1}


def test_a_moved_song_stays_the_same_song(tunes: TunesAddon, music: Path) -> None:
    album(music)
    scan(tunes)
    song = tunes.library.ids(Choice(search="Rivers 2"))[0]
    tunes.library.love(song, True)
    playlist = tunes.playlists.save(0, "Mine")
    tunes.playlists.add(playlist, [song])
    (music / "sorted").mkdir()
    shutil.move(music / "Nora/Rivers/02 song.mp3", music / "sorted/02 song.mp3")
    scan(tunes)
    assert tunes.library.ids(Choice(view="loved")) == [song]
    assert tunes.library.count() == 3 and tunes.playlists.songs(playlist) == [song]


def test_what_somebody_loved_waits_for_its_drive(tunes: TunesAddon, music: Path, tmp_path: Path) -> None:
    album(music)
    scan(tunes)
    song, other, _ = tunes.library.ids(Choice(sort="file"))
    tunes.library.love(song, True)
    away = music.rename(tmp_path / "away")
    assert tunes.library.count() == 0
    with pytest.raises(Problem, match="not connected"):
        tunes.library.locate(song)
    away.rename(music)
    tunes.context.settings.set("folders", [])
    assert [row["id"] for row in tunes.context.database.read("SELECT id FROM tunes_songs")] == [song]
    tunes.context.settings.set("folders", [str(music)])
    scan(tunes)
    assert tunes.library.ids(Choice(view="loved")) == [song] and other not in tunes.library.ids(Choice(view="loved"))  # fmt: skip


@pytest.mark.parametrize("data", [b"", b"no music", b"ID3\x04\x00\x00\x7f\x7f\x7f\x7f" + b"x" * 100, b"fLaC" + b"\xff" * 5000, b"\xff\xfb\x90\x64" * 3])  # fmt: skip
def test_damaged_files_are_shown_as_such(tunes: TunesAddon, music: Path, data: bytes) -> None:
    for ending in ("mp3", "flac", "m4a", "ogg", "opus", "wav", "aac"):
        (music / f"song.{ending}").write_bytes(data)
    mp3(music / "good.mp3", title="Good")
    assert scan(tunes)["songs"] == 8
    songs = {song["title"]: song["broken"] for song in tunes.library.songs(Choice())[0]}
    assert songs["Good"] is False and tunes.library.count() == 8


def test_links_do_not_lead_out_of_the_folder(tunes: TunesAddon, music: Path, tmp_path: Path) -> None:
    secret = mp3(tmp_path / "secret.mp3", title="Secret")
    (tmp_path / "other").mkdir()
    shutil.copy(secret, tmp_path / "other")
    try:
        (music / "link.mp3").symlink_to(secret)
        (music / "folder").symlink_to(tmp_path / "other", target_is_directory=True)
    except OSError:
        pytest.skip("this computer does not allow links")
    mp3(music / "own.mp3", title="Own")
    scan(tunes)
    assert titles(tunes) == ["Own"]
    # Somebody swaps a known song for a link.
    (music / "own.mp3").unlink()
    (music / "own.mp3").symlink_to(secret)
    with pytest.raises(Problem):
        tunes.library.locate(tunes.context.database.read("SELECT id FROM tunes_songs")[0]["id"])


# --- Views ---


def test_albums_artists_genres_and_folders(tunes: TunesAddon, music: Path) -> None:
    album(music, genre="Folk", year=2001, cover=3)
    album(music, "Hits", "Ben", 2, album_artist="Various Artists", genre="Pop")
    mp3(
        music / "Ben/Hits/03.mp3", title="Guest", artist="Clara", album="Hits", album_artist="Various Artists"
    )
    mp3(music / "single.mp3", title="Alone", artist="nora")
    scan(tunes)
    albums, total = tunes.library.albums()
    assert total == 2 and [(one["name"], one["artist"], one["songs"]) for one in albums] == [("Hits", "Various Artists", 3), ("Rivers", "Nora", 3)]  # fmt: skip
    assert albums[1]["cover"] and albums[1]["year"] == 2001 and not albums[0]["cover"]
    artists = {one["name"].casefold(): one for one in tunes.library.artists()[0]}
    assert artists["nora"]["songs"] == 4 and artists["nora"]["albums"] == 1 and set(artists) == {"nora", "ben", "clara"}  # fmt: skip
    assert titles(tunes, view="album", of=albums[1]["id"], sort="album") == [
        "Rivers 1",
        "Rivers 2",
        "Rivers 3",
    ]
    assert titles(tunes, view="artist", of=artists["clara"]["id"]) == ["Guest"]
    assert [one["name"] for one in tunes.library.genres()[0]] == ["Folk", "Pop"]
    assert len(titles(tunes, view="genre", of="Folk")) == 3
    [root] = tunes.library.places("")
    assert root["name"] == "music" and [one["name"] for one in tunes.library.places(root["id"])] == [
        "Ben",
        "Nora",
    ]
    assert len(titles(tunes, view="place", of=f"{root['id']}/Nora")) == 3
    assert len(titles(tunes, view="place", of=root["id"])) == 7
    assert titles(tunes, view="place", of=f"{root['id']}/No") == [], "only whole names of folders"


def test_a_picture_next_to_the_songs_counts_too(tunes: TunesAddon, music: Path, browser: Browser) -> None:
    from tests.files import picture

    album(music, songs=1)
    (music / "Nora/Rivers/Folder.PNG").write_bytes(picture(9, 600, 400))
    mp3(music / "other/x.mp3", title="X")
    scan(tunes)
    song, other = (
        tunes.library.ids(Choice(search="Rivers"))[0],
        tunes.library.ids(Choice(search="x", view="all")),
    )
    reply = browser.get(f"{API}/cover/{song}")
    assert reply.status == 200 and reply.headers["Content-Type"] == "image/webp"
    assert len(browser.get(f"{API}/cover/{song}?size=large").body) > len(reply.body)
    assert browser.get(f"{API}/cover/{other[0]}").status in {400, 404}


def test_songs_are_sent_in_parts_and_places_stay_secret(tunes: TunesAddon, music: Path, browser: Browser) -> None:  # fmt: skip
    path = mp3(music / "secret place/a.mp3", title="A", artist="B")
    scan(tunes)
    [song] = tunes.library.ids(Choice())
    reply = browser.get(f"{API}/song/{song}", Range="bytes=10-19")
    assert reply.status == 206 and reply.body == path.read_bytes()[10:20]
    assert browser.get(f"{API}/download/{song}").headers["Content-Disposition"].count("a.mp3")
    for address in ("songs", "library", "home", "statistics", "playlists", "albums"):
        reply = browser.get(f"{API}/{address}")
        assert (
            reply.status == 200
            and str(music).encode() not in reply.body
            and b"secret place" not in reply.body
        )
    for wrong in ("0", "x", "-1", "9" * 30, "%2e%2e"):
        assert browser.get(f"{API}/song/{wrong}").status == 404


# --- Lyrics ---


@pytest.mark.parametrize(
    ("text", "lines", "plain"),
    [
        ("[00:01.50]One\n[00:03]Two", [(1.5, "One"), (3, "Two")], "One\nTwo"),
        ("[ti:Song]\n[offset:+500]\n[00:01.000][00:05.000]Again", [(0.5, "Again"), (4.5, "Again")], "Again"),
        ("[00:01]<00:01.2>Every <00:01.5>word", [(1, "Every word")], "Every word"),
        ("Just words\n\n[Chorus]", [], "Just words\n\n[Chorus]"),
        ("", [], ""),
    ],
)
def test_lyrics_with_times(text: str, lines: list[tuple[float, str]], plain: str) -> None:
    assert read_lrc(text) == (lines, plain)


def test_lyrics_come_from_the_song_or_from_a_file_next_to_it(tunes: TunesAddon, music: Path, browser: Browser) -> None:  # fmt: skip
    mp3(music / "a.mp3", title="A", lyrics="Inside")
    mp3(music / "b.mp3", title="B", synced=[("One", 500), ("Two", 1500)])
    mp3(music / "c.mp3", title="C", lyrics="Inside")
    (music / "c.lrc").write_bytes("[00:02.00]Später".encode("cp1252"))
    mp3(music / "d.mp3", title="D")
    scan(tunes)
    a, b, c, d = tunes.library.ids(Choice())
    found = [browser.get(f"{API}/lyrics/{song}").json for song in (a, b, c)]
    assert [(one["lines"], one["text"]) for one in found] == [([], "Inside"), ([[0.5, "One"], [1.5, "Two"]], ""), ([[2, "Später"]], "Später")]  # fmt: skip
    assert browser.get(f"{API}/lyrics/{d}").json["lines"] == []


# --- Playlists ---


def test_playlists_are_kept_changed_and_never_overwritten(tunes: TunesAddon, music: Path, browser: Browser) -> None:  # fmt: skip
    album(music)
    scan(tunes)
    one, two, three = tunes.library.ids(Choice(sort="file"))
    number = browser.post(f"{API}/playlist/save", {"name": " Road  trip ", "songs": [one, two]}).json["id"]
    assert browser.post(f"{API}/playlist/add", {"id": number, "songs": [two, three]}).json["added"] == 1
    shown = browser.get(f"{API}/playlist/{number}").json["playlist"]
    assert shown["name"] == "Road trip" and [song["id"] for song in shown["songs"]] == [one, two, three]
    body = {"id": number, "songs": [three, one], "version": shown["version"]}
    assert browser.post(f"{API}/playlist/arrange", body).status == 200
    assert browser.post(f"{API}/playlist/arrange", body).status == 409, "another device was faster"
    assert tunes.playlists.songs(number) == [three, one]
    for wrong in ("x", [0], [True], [1.5], list(range(1, 5002))):
        assert browser.post(f"{API}/playlist/add", {"id": number, "songs": wrong}).status == 400
    assert browser.post(f"{API}/playlist/save", {"name": "  "}).status == 400
    assert browser.post(f"{API}/playlist/delete", {"id": number}).status == 200
    assert browser.get(f"{API}/playlist/{number}").status == 404


def test_songs_are_only_described_by_their_numbers(browser: Browser, tunes: TunesAddon) -> None:
    assert browser.post(f"{API}/describe", {"ids": [1, 2]}).json["songs"] == []
    for wrong in (None, "1", {"a": 1}, ["1"], [True], [0], [10**15], [1.5], list(range(1, MAX_IDS + 2))):
        assert browser.post(f"{API}/describe", {"ids": wrong}).status == 400


def test_playlists_of_other_players(tunes: TunesAddon, music: Path, browser: Browser) -> None:
    album(music)
    album(music, "Lakes", songs=2)
    scan(tunes)
    songs = tunes.library.ids(Choice(sort="file"))
    number = tunes.playlists.save(0, "Water/../")
    tunes.playlists.add(number, songs)
    reply = browser.get(f"{API}/export/{number}")
    text = reply.body.decode()
    assert (
        text.startswith("#EXTM3U\n#EXTINF:101,Nora - Lakes 1\nNora/Lakes/01 song.mp3\n")
        and str(music) not in text
    )
    assert (
        ".m3u8" in reply.headers["Content-Disposition"] and "/.." not in reply.headers["Content-Disposition"]
    )
    found = browser.post(f"{API}/playlist/import", {"name": "Back", "text": text}).json
    assert found["found"] == 5 and found["missing"] == 0 and tunes.playlists.songs(found["id"]) == songs
    # Another computer has the same files somewhere else. The most similar place wins.
    other = "C:\\Music\\Nora\\Rivers\\02 song.mp3\n#EXTINF:1,Nora - Lakes 2\nhttp://radio.example/lakes\n/etc/passwd\n"
    found = browser.post(f"{API}/playlist/import", {"name": "PC", "text": other}).json
    assert (found["found"], found["missing"]) == (2, 1)
    assert [song["title"] for song in tunes.playlists.show(found["id"])["songs"]] == ["Rivers 2", "Lakes 2"]
    assert browser.post(f"{API}/playlist/import", {"name": "x", "text": "/etc/passwd\n"}).status == 400


# --- Listening ---


def test_a_song_counts_when_most_of_it_was_heard(tunes: TunesAddon, music: Path, browser: Browser) -> None:
    album(music, songs=1)
    scan(tunes)
    [song] = tunes.library.ids(Choice())
    for seconds in (20, 60, -5, float(10**9), "x"):
        assert browser.post(f"{API}/heard", {"id": song, "seconds": seconds}).status == 200
    found = browser.get(f"{API}/statistics?span=week").json
    assert (found["seconds"], found["plays"], found["streak"], found["days"]) == (80, 1, 1, 1)
    assert found["songs"][0]["name"] == "Rivers 1" and found["artists"][0]["name"] == "Nora"
    assert len(found["columns"]) == 7 and found["columns"][-1]["seconds"] == 80
    assert browser.post(f"{API}/forget").status == 200
    assert browser.get(f"{API}/statistics?span=all").json["seconds"] == 0


def test_mixes_come_from_what_somebody_hears(
    tunes: TunesAddon, music: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    album(music, songs=8, genre="Folk")
    album(music, "Hits", "Ben", 6, genre="Folk")
    scan(tunes)
    ids = tunes.library.ids(Choice(sort="file"))
    old, new = ids[:6], ids[6:]
    now = [1_800_000_000.0]
    tunes.listening._clock = lambda: now[0]
    for song in old:
        for _ in range(3):
            tunes.listening.heard(song, 100)
    now[0] += 90 * 86400
    for song in new[:5]:
        tunes.listening.heard(song, 200)
    assert set(tunes.listening.mix("repeat")) == set(new[:5])
    assert set(tunes.listening.mix("often")) == {*old, *new[:5]} and tunes.listening.mix("often")[0] in old
    assert set(tunes.listening.mix("again")) == set(old)
    assert tunes.listening.mix("surprise") == tunes.listening.mix("surprise") and len(tunes.listening.mix("surprise")) == 14  # fmt: skip
    names = {one["id"].split(":")[0] for one in tunes.listening.mixes()}
    assert names == {"repeat", "often", "new", "again", "surprise", "artist", "genre"}
    assert tunes.listening.mix("nothing") == [] and tunes.listening.mix("genre:") == []


def test_days_in_a_row(tunes: TunesAddon, music: Path) -> None:
    album(music, songs=1)
    scan(tunes)
    [song] = tunes.library.ids(Choice())
    today = date(2027, 3, 10)
    for back in (0, 1, 2, 4):
        tunes.context.database.write("INSERT INTO tunes_days VALUES (?, ?, 10, 0)", (today - timedelta(days=back)).isoformat(), song)  # fmt: skip
    tunes.listening.today = lambda: today  # type: ignore[method-assign]
    assert tunes.listening.streak() == 3
    tunes.listening.today = lambda: today + timedelta(days=1)  # type: ignore[method-assign]
    assert tunes.listening.streak() == 3, "today is not over yet"
    tunes.listening.today = lambda: today + timedelta(days=2)  # type: ignore[method-assign]
    assert tunes.listening.streak() == 0
    assert len(tunes.listening.statistics("year")["columns"]) == 12


# --- Other addons ---


def test_songs_go_to_other_addons_and_come_from_them(tunes: TunesAddon, music: Path, browser: Browser, tmp_path: Path) -> None:  # fmt: skip
    mp3(music / "a.mp3", title="A", artist="Nora", cover=1)
    scan(tunes)
    found = browser.get("/api/files?source=tunes&kinds=audio&from=0&limit=10").json
    assert [(item["name"], item["kind"]) for item in found["items"]] == [("Nora – A.mp3", "audio")]
    opened = tunes.context._inputs.open(found["items"][0]["ref"])
    assert opened.path == music / "a.mp3"
    keepers = {item["id"]: item for item in browser.get("/api/files").json["keepers"]}
    assert keepers["tunes"]["kinds"] == ["audio"] and "kinds" not in keepers["drop"]
    new = mp3(tmp_path / "a.mp3", title="New")
    assert tunes.context._inputs.keep("tunes", "a.mp3", new) == "a (2).mp3"
    assert sorted(titles(tunes)) == ["A", "New"] and (music / "a (2).mp3").is_file()
    with pytest.raises(Problem, match="kind"):
        tunes.context._inputs.keep("tunes", "a.jpg", new)
    tunes.context.settings.set("folders", [])
    with pytest.raises(Problem, match="Choose a folder"):
        tunes.context._inputs.keep("tunes", "b.mp3", new)


def test_songs_are_taken_from_other_addons(veil: Application, tunes: TunesAddon, music: Path, browser: Browser) -> None:  # fmt: skip
    """The page asks for this when somebody sends songs here."""
    other = mp3(music.parent / "new.mp3", title="New", artist="Nora", cover=1).read_bytes()
    for name in ("new.mp3", "new.mp3", "word.txt"):
        put(browser, name, other)
    found = {item["name"]: item["ref"] for item in browser.get("/api/files?source=drop&kinds=audio,text&limit=9").json["items"]}  # fmt: skip
    refs = [ref for name, ref in found.items() if name.endswith(".mp3")]
    reply = browser.post("/api/addons/tunes/take", {"files": refs})
    assert reply.status == 200, reply.json
    job = finish(veil.jobs, reply.json["job"]["id"])
    assert job.state == "succeeded" and len(job.result["songs"]) == len(refs), job.error
    assert "New" in titles(tunes) and (music / "new.mp3").read_bytes() == other
    wrongs: list[Any] = [[found["word.txt"]], [], ["drop:999999"], ["gallery:1"], "x", [{}]]
    for wrong in wrongs:
        assert browser.post("/api/addons/tunes/take", {"files": wrong}).status in {400, 404}
    tunes.context.settings.set("folders", [])
    assert "Choose a folder" in browser.post("/api/addons/tunes/take", {"files": refs}).json["error"]


def test_the_search_finds_songs_albums_and_artists(tunes: TunesAddon, music: Path, browser: Browser) -> None:
    album(music)
    scan(tunes)
    tunes.playlists.save(0, "Rivers and lakes")
    groups = browser.get("/api/search?text=rivers").json
    mine = next(group for group in groups["groups"] if group["addon"] == "tunes")
    assert {item["path"].split("/")[0] for item in mine["items"]} >= {"album", "playlists", "song"}


# --- People ---


def test_a_shared_playlist_brings_its_songs(veil: Application, browser: Browser, tunes: TunesAddon, music: Path, tmp_path: Path) -> None:  # fmt: skip
    ben = invite(veil, browser, "Ben")
    album(music, cover=2)
    scan(tunes)
    songs = tunes.library.ids(Choice(sort="file"))
    number = tunes.playlists.save(0, "For Ben")
    tunes.playlists.add(number, songs)
    assert browser.post("/api/shares/give", {"addon": "tunes", "kind": "playlist", "item": str(number), "people": {ben.id: "copy"}}).status == 200  # fmt: skip
    [offer] = ben.browser.get("/api/shares").json["got"]
    ben.browser.post("/api/shares/answer", {"id": offer["id"], "accept": True})
    shown = ben.browser.get(f"/api/shared/{offer['id']}").json
    assert shown["title"] == "For Ben" and [file["name"] for file in shown["files"]] == [f"Nora – Rivers {n}.mp3" for n in (1, 2, 3)]  # fmt: skip
    assert ben.browser.get(f"/api/shared/{offer['id']}/file?name={songs[0]}").status == 200
    assert ben.browser.get(f"/api/shared/{offer['id']}/file?name={songs[0]}&small=1").status == 200
    assert ben.browser.get(f"{API}/song/{songs[0]}").status == 404, "the Tunes of Ben has nothing"
    job = finish(ben.space.jobs, ben.browser.post("/api/shared/keep", {"id": offer["id"]}).json["job"]["id"])
    assert job.state == "failed" and "Choose a folder" in job.error
    his = tunes_of(ben.space)
    (tmp_path / "his").mkdir()
    tunes.context.settings.set("folders", [str(music), str(tmp_path / "his")])
    open_folders(browser, ben, {tmp_path / "his": True}, "tunes")
    job = finish(ben.space.jobs, ben.browser.post("/api/shared/keep", {"id": offer["id"]}).json["job"]["id"])
    assert job.state == "succeeded", job.error
    [playlist] = his.playlists.all()
    assert (playlist["name"], playlist["songs"]) == ("For Ben", 3)
    assert len(list((tmp_path / "his/For Ben").iterdir())) == 3
    # A second copy uses the songs that are there.
    finish(ben.space.jobs, ben.browser.post("/api/shared/keep", {"id": offer["id"]}).json["job"]["id"])
    assert len(his.playlists.all()) == 2 and his.library.count() == 3
