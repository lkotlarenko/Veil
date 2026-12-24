# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The details of videos and sound, and the addresses that the page uses for all kinds of files."""

# ruff: noqa: F811 - fixtures
from __future__ import annotations

import itertools
import json
import re
import subprocess
from pathlib import Path
from typing import Any

import pytest

from tests.test_films import make as make_film
from tests.test_films import part
from tests.test_media_tools import Desk, desk, digest, photo, studio  # noqa: F401 - fixtures
from tests.test_picture_details import HOSTILE
from tests.test_sounds import made
from tests.test_sounds import make as make_sound
from tests.test_sounds import part as piece
from tests.tools import needs_tools, program
from veil.core.jobs import SUCCEEDED, Job
from veil.core.media.metadata import FIELDS, Details, describe, fields_for, metadata_options, read_place

BASE = "/api/addons/editor/details"
X264 = ("-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p")
FILMS = {
    "mp4": (*X264, "-c:a", "aac"), "mov": (*X264, "-c:a", "aac"), "m4v": (*X264, "-c:a", "aac", "-f", "mp4"),
    "mkv": (*X264, "-c:a", "libopus"), "webm": ("-c:v", "libvpx-vp9", "-deadline", "realtime", "-cpu-used", "8", "-c:a", "libopus"),
}  # fmt: skip
SOUNDS = {
    "mp3": ("-c:a", "libmp3lame"), "m4a": ("-c:a", "aac"), "flac": ("-c:a", "flac"), "ogg": ("-c:a", "libopus"),
    "opus": ("-c:a", "libopus"), "wav": ("-c:a", "pcm_s16le"),
}  # fmt: skip
FULL = {
    "title": "Grüße 東京", "artist": "A & B", "album": "x=y;#", "author": "Me", "description": "One\nTwo",
    "copyright": "© 2026", "date": "2026-07-31",
}  # fmt: skip


# FFmpeg with its version. Names without one stay, and what encoders put into the compressed sound itself.
PROGRAM = re.compile(rb"Lavf\d")


def recording(path: Path, *options: str) -> Path:
    """A video or a sound with details in every place that its kind of file has."""
    form = path.suffix[1:]
    path.parent.mkdir(parents=True, exist_ok=True)
    chapters = path.with_name("chapters.txt")
    chapters.write_text(
        ";FFMETADATA1\n[CHAPTER]\nTIMEBASE=1/1\nSTART=0\nEND=1\ntitle=SecretChapter\n", "utf-8"
    )
    picture = ["-f", "lavfi", "-i", "testsrc2=duration=2:size=160x120:rate=25"] if form in FILMS else []
    tags = {"title": "SecretTitle", "artist": "SecretArtist", "comment": "SecretComment", "genre": "SecretGenre",
            "location": "+48.8577-002.2950/", "creation_time": "2025-01-02T03:04:05Z"}  # fmt: skip
    command = [
        program("ffmpeg"), "-v", "error", "-y", *picture, "-f", "lavfi", "-i", "sine=duration=2", "-i", str(chapters),
        "-map_metadata", "-1", "-map_chapters", str(2 if picture else 1), *(FILMS.get(form) or SOUNDS[form]), *options,
        *[text for name, value in tags.items() for text in ("-metadata", f"{name}={value}")],
        "-metadata:s:a:0", "handler_name=SecretTrack", "-metadata:s:a:0", "title=SecretTitle", str(path),
    ]  # fmt: skip
    subprocess.run(command, check=True, timeout=60)
    chapters.unlink()
    return path


def packets(path: Path) -> list[str]:
    """The checksum of every decoded picture and piece of sound."""
    command = [
        program("ffmpeg"),
        "-v",
        "error",
        "-i",
        str(path),
        "-map",
        "0:V?",
        "-map",
        "0:a",
        "-f",
        "framemd5",
        "-",
    ]
    lines = subprocess.run(
        command, check=True, capture_output=True, text=True, timeout=60
    ).stdout.splitlines()
    return [line.rsplit(",", 1)[1].strip() for line in lines if not line.startswith("#")]


def change(studio: Desk, name: str, **options: Any) -> Job:
    data = {"files": studio.refs(name), "folder": studio.folder, **options}
    reply = studio.browser.post(f"{BASE}/start", data)
    assert reply.status == 200, reply.json
    return studio.end(reply.json["job"]["id"])


def look(studio: Desk, path: Path) -> dict[str, Any]:
    """Read a result again, through its own address."""
    copy = studio.media / f"again-{digest(path)[:12]}{path.suffix}"
    copy.write_bytes(path.read_bytes())
    (ref,) = studio.refs(copy.name)
    reply = studio.browser.post(f"{BASE}/look", {"file": ref})
    assert reply.status == 200, reply.json
    return dict(reply.json)


@needs_tools
@pytest.mark.parametrize("form", [*FILMS, *SOUNDS])
def test_removing_everything_leaves_picture_and_sound_as_they_are(form: str, studio: Desk) -> None:
    source = recording(studio.media / f"a.{form}")
    before = source.read_bytes()
    assert b"SecretTitle" in before and b"Lavf" in before
    result = made(studio, change(studio, f"a.{form}"))
    data = result.read_bytes()
    assert source.read_bytes() == before and result.suffix == source.suffix
    for secret in (b"Secret", b"48.8577", b"x264 - core", b"2025-01"):
        assert secret not in data, secret
    assert not PROGRAM.search(data)
    assert packets(result) == packets(source)
    found = look(studio, result)
    assert found["fields"] == {} and found["place"] is None
    assert studio.leftovers() == []


@needs_tools
@pytest.mark.parametrize("form", [*FILMS, *SOUNDS])
@pytest.mark.parametrize("keep", [False, True])
def test_new_details_can_be_read_again(form: str, keep: bool, studio: Desk) -> None:
    source = recording(studio.media / f"a.{form}")
    result = made(studio, change(studio, f"a.{form}", details=keep, tags=FULL))
    data = result.read_bytes()
    assert b"SecretTitle" not in data and b"SecretComment" not in data
    assert (b"SecretGenre" in data) == keep
    found = look(studio, result)
    wanted = {name: text for name, text in FULL.items() if name in fields_for(form)}
    assert found["fields"] == wanted and found["allowed"] == list(fields_for(form))
    assert packets(result) == packets(source)


@needs_tools
@pytest.mark.parametrize("form", ["mp4", "mkv", "webm", "mp3", "m4a", "flac", "opus"])
def test_strange_texts_stay_texts(form: str, studio: Desk) -> None:
    recording(studio.media / f"a.{form}")
    for text in (*HOSTILE, "title=x\nartist=y\n[CHAPTER]\nSTART=0", "ä" * 2000):
        tags = {"description": text} | (
            {"title": text, "copyright": text} if len(text) <= 200 and "\n" not in text else {}
        )
        found = look(studio, made(studio, change(studio, f"a.{form}", tags=tags)))
        assert found["fields"] == tags, text


@needs_tools
def test_a_single_field_changes_and_the_others_stay(studio: Desk) -> None:
    recording(studio.media / "a.mp4")
    recording(studio.media / "b.opus")
    for name in ("a.mp4", "b.opus"):
        job = change(studio, name, details=True, tags={"title": "New", "description": ""})
        fields = look(studio, made(studio, job))["fields"]
        assert (fields["title"], fields["artist"], fields["date"]) == (
            "New",
            "SecretArtist",
            "2025-01-02 03:04:05",
        )
        assert "description" not in fields


@needs_tools
def test_a_place_is_shown_with_its_numbers(studio: Desk) -> None:
    recording(studio.media / "a.mp4")
    found = studio.browser.post(f"{BASE}/look", {"file": studio.refs("a.mp4")[0]}).json
    assert found["place"] == {"latitude": 48.8577, "longitude": -2.295}
    assert {"name": "Title", "value": "SecretTitle"} in found["groups"][0]["rows"] and "raw" not in found


@needs_tools
@pytest.mark.parametrize(
    ("form", "same"), [("mp4", True), ("mp4", False), ("webm", False), ("m4a", True), ("mp3", False)]
)
def test_an_edited_video_has_only_the_wanted_details(form: str, same: bool, studio: Desk) -> None:
    recording(studio.media / "a.mp4")
    (ref,) = studio.refs("a.mp4")
    parts = [part(ref, 0, 2)] if same else [part(ref, 0, 0.9), part(ref, 1.1, 2)]
    plain = made(studio, make_film(studio, parts, format=form))
    named = made(studio, make_film(studio, parts, format=form, tags=FULL))
    kept = made(studio, make_film(studio, parts, format=form, details=True, tags={"title": "New"}))
    for path in (plain, named):
        data = path.read_bytes()
        assert not any(secret in data for secret in (b"Secret", b"48.8577", b"x264 - core", b"2025-01"))
    assert look(studio, plain)["fields"] == {} and look(studio, named)["fields"] == FULL
    fields = look(studio, kept)["fields"]
    assert (fields["title"], fields["artist"], fields["description"]) == (
        "New",
        "SecretArtist",
        "SecretComment",
    )


@needs_tools
def test_an_edited_sound_has_all_fields(studio: Desk) -> None:
    recording(studio.media / "a.flac")
    (ref,) = studio.refs("a.flac")
    for form in ("mp3", "m4a", "opus", "flac", "wav"):
        result = made(studio, make_sound(studio, [piece(ref, 0, 2)], format=form, tags=FULL))
        assert look(studio, result)["fields"] == {name: FULL[name] for name in fields_for(form)}, form


@needs_tools
def test_a_cover_and_subtitles(studio: Desk) -> None:
    """A cover is a detail: it goes with the others. Subtitles belong to the video and always stay."""
    cover = photo(studio.media / "cover.jpg", (200, 200))
    source = recording(studio.media / "a.mp3")
    command = [
        program("ffmpeg"),
        "-v",
        "error",
        "-i",
        str(source),
        "-i",
        str(cover),
        "-map",
        "0",
        "-map",
        "1",
        "-c",
        "copy",
    ]
    subprocess.run([*command, str(studio.media / "b.mp3")], check=True, timeout=60)

    def kinds(path: Path) -> list[str]:
        probe = [
            program("ffprobe"),
            "-v",
            "error",
            "-of",
            "json",
            "-show_entries",
            "stream=codec_type",
            str(path),
        ]
        found = json.loads(subprocess.run(probe, check=True, capture_output=True, timeout=60).stdout)
        return sorted(stream["codec_type"] for stream in found["streams"])

    assert kinds(made(studio, change(studio, "b.mp3", details=True))) == ["audio", "video"]
    assert kinds(made(studio, change(studio, "b.mp3"))) == ["audio"]
    words = studio.media / "words.srt"
    words.write_text("1\n00:00:00,000 --> 00:00:01,000\nHello\n", "utf-8")
    film = recording(studio.media / "c.mp4")
    command = [
        program("ffmpeg"),
        "-v",
        "error",
        "-i",
        str(film),
        "-i",
        str(words),
        "-map",
        "0:v",
        "-map",
        "0:a",
        "-map",
        "1",
        "-c",
        "copy",
    ]
    subprocess.run([*command, "-c:s", "mov_text", str(studio.media / "d.mp4")], check=True, timeout=60)
    assert kinds(made(studio, change(studio, "d.mp4"))) == ["audio", "subtitle", "video"]


@needs_tools
def test_a_video_of_a_phone_stays_upright(studio: Desk) -> None:
    source = recording(studio.media / "a.mp4")
    command = [program("ffmpeg"), "-v", "error", "-display_rotation", "90", "-i", str(source), "-c", "copy"]
    for form in ("mp4", "mov", "mkv"):
        turned = studio.media / f"turned.{form}"
        subprocess.run([*command, str(turned)], check=True, timeout=60)
        result = studio.look(made(studio, change(studio, turned.name)))
        assert result.picture and (result.picture.width, result.picture.height) == (120, 160), form


@needs_tools
def test_many_files_of_all_kinds_at_once(studio: Desk) -> None:
    photo(studio.media / "a.jpg", (300, 200))
    recording(studio.media / "b.mp4")
    recording(studio.media / "c.mp3")
    (studio.media / "d.avi").write_bytes(b"RIFF")
    data = {
        "files": studio.refs("a.jpg", "b.mp4", "c.mp3", "d.avi"),
        "folder": studio.folder,
        "tags": {"author": "Me"},
    }
    job = studio.end(studio.browser.post(f"{BASE}/start", data).json["job"]["id"])
    assert job.state == SUCCEEDED
    assert [row["state"] for row in job.result["files"]] == ["done", "done", "done", "failed"]
    assert "another format" in job.result["files"][3]["note"]
    for row in job.result["files"][:3]:
        assert look(studio, studio.media / "Edited" / row["name"])["fields"] == {"author": "Me"}


@pytest.mark.parametrize(
    "wrong", [{"tags": {"comment": "x"}}, {"tags": {"title": "x" * 10_000}}, {"tags": []}, {"tags": {"-map": "0"}},
              {"tags": {"title": 5}}, {"files": []}, {"files": ["../../etc/passwd"]}, {"tags": {"date": "soon"}}],
)  # fmt: skip
def test_wrong_requests_are_refused(wrong: dict[str, Any], desk: Desk) -> None:
    photo(desk.media / "a.jpg", (300, 200))
    data = {"files": desk.refs("a.jpg"), "folder": desk.folder} | wrong
    assert desk.browser.post(f"{BASE}/start", data).status in {400, 404}
    if "tags" in wrong:
        data = {"files": desk.refs("a.jpg"), "folder": desk.folder, "format": "jpg", **wrong}
        assert desk.browser.post("/api/addons/editor/start", data).status == 400


def test_every_value_is_one_argument_after_a_known_name() -> None:
    """Whatever a value or the file says, FFmpeg sees nothing but pairs with names from Veil."""
    tags = {
        "comment-eng": "x",
        "comment-eng -map": "x",
        "title-;a": "x",
        "-i": "x",
        "description-DEU": "x",
        "evil": "x",
    }
    for keep in (False, True):
        for form in ("mp4", "opus", "wav"):
            fields = dict.fromkeys(FIELDS, "-map 0\n=;x") | {"date": "2026-07-31"}
            options = metadata_options(Details(keep, fields), form, tags=tags)
            for before, value in itertools.pairwise(options):
                if before.startswith("-metadata"):
                    assert before in {"-metadata", "-metadata:s:a:0"}
                    name, _, text = value.partition("=")
                    assert name.replace("_", "").replace("-", "").isalpha() and " " not in name
                    assert text in {"", "-map 0\n=;x", "2026-07-31", "2026-07-31T12:00:00Z"}
    assert "comment-eng=" in metadata_options(Details(True, {"description": ""}), "mp4", tags=tags)


def test_strange_answers_of_ffprobe() -> None:
    assert describe({}) == {"groups": [], "more": 0, "fields": {}, "place": None, "raw": {}}
    odd: dict[str, Any] = {
        "format": {"tags": {"a" * 500: "x" * 90_000, "location": "+99+999/"}},
        "streams": [5, {"tags": []}],
        "chapters": "x",
    }
    found = describe(odd)
    assert (
        len(found["groups"][0]["rows"][0]["name"]) <= 60
        and len(found["groups"][0]["rows"][0]["value"]) == 500
    )
    assert found["place"] is None and read_place("48.8, 2.2") is None
    many = describe({"format": {"tags": {f"n{number}": "x" for number in range(5000)}}})
    assert sum(len(group["rows"]) for group in many["groups"]) == 200 and many["more"] == 4800
