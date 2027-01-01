# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Compressor and Converter, with the real FFmpeg."""

from __future__ import annotations

import hashlib
import io
import os
import random
import shutil
import subprocess
import time
import zipfile
from collections import namedtuple
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from tests.files import picture
from tests.helpers import Browser, finish, wait_for
from tests.tools import Listener, film, needs_tools, program, spoken, use_tools
from veil.addons.compressor.addon import CompressorAddon
from veil.addons.compressor.plan import MEGABYTE, plan_target, shrink
from veil.addons.gallery.addon import GalleryAddon
from veil.app import Application
from veil.core import contract, process
from veil.core.errors import Problem
from veil.core.job import CANCELLED, FAILED, SUCCEEDED, Job
from veil.core.media.encoding import AAC
from veil.core.media.ffmpeg import ONLY_FILES, Info, Picture, understand

BIG = ("-c:v", "mpeg4", "-q:v", "1", "-c:a", "pcm_s16le")  # Large on purpose.


class Desk:
    """A gallery with files, and the two tools that work on them."""

    def __init__(self, veil: Application, gallery: GalleryAddon, browser: Browser) -> None:
        self.veil = veil
        self.gallery = gallery
        self.browser = browser
        self.media = gallery.context.folders("folders")[0]

    def refs(self, *names: str) -> list[str]:
        self.gallery.index.scan(lambda: None, lambda seen: None)
        items = self.browser.get("/api/files?source=gallery&limit=60").json["items"]
        found = {item["name"]: item["ref"] for item in items}
        return [found[name] for name in names]

    @property
    def folder(self) -> str:
        return str(self.browser.get("/api/shared-folders").json["folders"][0]["id"])

    def start(self, tool: str, names: list[str], to_gallery: bool = True, **options: Any) -> Any:
        data = {"files": self.refs(*names), "folder": self.folder if to_gallery else "", **options}
        return self.browser.post(f"/api/addons/{tool}/start", data)

    def run(self, tool: str, names: list[str], to_gallery: bool = True, **options: Any) -> Job:
        reply = self.start(tool, names, to_gallery, **options)
        assert reply.status == 200, reply.json
        return self.end(reply.json["job"]["id"])

    def end(self, job_id: str) -> Job:
        wait_for(lambda: (job := self.veil.jobs.get(job_id)) and job.finished, 90)
        return finish(self.veil.jobs, job_id)

    def look(self, path: Path) -> Info:
        addon = self.veil.addons.addons["compressor"]
        assert isinstance(addon, CompressorAddon)
        return addon.ffmpeg.look_at(path)

    def tasks(self) -> list[Job]:
        """Tasks of the tools. The gallery may look for new files at any time."""
        return [job for job in self.veil.jobs.all() if job.addon != "gallery"]

    def leftovers(self) -> list[Path]:
        """Unfinished files, wherever they are."""
        parts = [path for path in self.media.rglob("*") if path.name.startswith(".veil-")]
        return parts + [path for path in self.veil.jobs.folder.rglob("*") if path.is_file()]


@pytest.fixture
def desk(veil: Application, gallery: GalleryAddon, browser: Browser) -> Desk:
    return Desk(veil, gallery, browser)


@pytest.fixture
def studio(desk: Desk) -> Desk:
    use_tools(desk.veil)
    return desk


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def photo(path: Path, size: tuple[int, int] = (1600, 1200), quality: int = 97, **options: Any) -> Path:
    """A noisy JPEG, which is large like a real photo."""
    data = random.Random(1).randbytes(size[0] * size[1] // 64 * 3)  # noqa: S311 - only noise
    noise = Image.frombytes("RGB", (size[0] // 8, size[1] // 8), data)
    noise.resize(size, Image.Resampling.BICUBIC).save(path, quality=quality, **options)
    return path


# --- Compressor ---


@needs_tools
def test_a_film_gets_smaller_and_appears_in_the_gallery(studio: Desk) -> None:
    source = film(studio.media / "trip.mkv", *BIG, size="1280x960")
    before = digest(source)
    job = studio.run("compressor", ["trip.mkv"], preset="small")
    assert (job.state, job.error) == (SUCCEEDED, "")
    result = studio.media / "Compressed" / "trip.mp4"
    (row,) = job.result["files"]
    assert row["state"] == "done" and row["after"] == result.stat().st_size < source.stat().st_size
    info = studio.look(result)
    assert info.picture and (info.picture.codec, info.sound) == ("h264", "aac")
    assert (info.picture.width, info.picture.height) == (960, 720) and abs(info.duration - 2) < 0.2
    assert digest(source) == before
    shown = studio.browser.get("/api/files?source=gallery&search=Compressed").json
    assert [item["name"] for item in shown["items"]] == ["trip.mp4"]  # Without a new search for files.
    assert studio.leftovers() == []


@needs_tools
def test_existing_files_are_never_replaced(studio: Desk) -> None:
    film(studio.media / "trip.mkv", *BIG)
    (studio.media / "Compressed").mkdir()
    (studio.media / "Compressed" / "trip.mp4").write_bytes(b"precious")
    for expected in ("trip (2).mp4", "trip (3).mp4"):
        job = studio.run("compressor", ["trip.mkv"], preset="small")
        assert job.result["files"][0]["name"] == expected
    assert (studio.media / "Compressed" / "trip.mp4").read_bytes() == b"precious"


@needs_tools
@pytest.mark.parametrize("kind", ["film", "sound", "picture"])
def test_a_result_that_would_be_larger_is_not_kept(studio: Desk, kind: str) -> None:
    small = ("-c:v", "libx264", "-crf", "45", "-c:a", "aac", "-b:a", "24k")
    if kind == "film":
        name = film(studio.media / "tiny.mp4", *small).name
    elif kind == "sound":
        name = film(studio.media / "tiny.m4a", "-map", "1:a", "-c:a", "aac", "-b:a", "24k").name
    else:
        name = photo(studio.media / "tiny.jpg", quality=20).name
    job = studio.run("compressor", [name], preset="high")
    assert job.state == SUCCEEDED
    (row,) = job.result["files"]
    assert row["state"] == "kept" and row["after"] == row["before"] and "original stays" in row["note"]
    assert list((studio.media / "Compressed").iterdir()) == [] and studio.leftovers() == []


@needs_tools
def test_a_film_gets_the_wanted_size(studio: Desk) -> None:
    source = film(studio.media / "long.mkv", *BIG, seconds=12, size="1280x720")
    assert source.stat().st_size > 3 * MEGABYTE
    job = studio.run("compressor", ["long.mkv"], preset="target", target=1)
    (row,) = job.result["files"]
    assert row["state"] == "done" and 0.6 * MEGABYTE < row["after"] <= MEGABYTE
    assert studio.leftovers() == []


@needs_tools
def test_impossible_sizes_are_explained_before_the_start(studio: Desk) -> None:
    film(studio.media / "a.mkv", *BIG, size="640x480")
    reply = studio.start("compressor", ["a.mkv"], preset="target", target=0)
    assert reply.status == 400 and "between" in reply.json["error"]
    info = Info(7200, 10**9, Picture("h264", 1920, 1080, 30, 10**6, True, False), "aac", 128_000)
    with pytest.raises(Problem, match="at least"):
        plan_target(info, 5 * MEGABYTE)


@needs_tools
def test_the_estimate_is_near_the_result(studio: Desk) -> None:
    film(studio.media / "a.mkv", *BIG, seconds=4, size="1280x720")
    photo(studio.media / "b.jpg")
    for name in ("a.mkv", "b.jpg"):
        data = {"files": studio.refs(name), "preset": "balanced"}
        guess = studio.browser.post("/api/addons/compressor/estimate", data).json
        after = studio.run("compressor", [name], preset="balanced").result["files"][0]["after"]
        assert guess["problems"] == [] and guess["after"] <= guess["before"]
        assert after / 6 < guess["after"] < after * 6


def test_pictures_work_without_ffmpeg(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(desk.veil.binaries, "find", lambda name: None)
    photo(desk.media / "photo.jpg", exif=_place())
    job = desk.run("compressor", ["photo.jpg"], preset="small", details=False)
    result = desk.media / "Compressed" / "photo.jpg"
    assert job.state == SUCCEEDED and result.stat().st_size < (desk.media / "photo.jpg").stat().st_size
    with Image.open(result) as image:
        assert max(image.size) == 1600 and not image.getexif()
    (desk.media / "film.mp4").write_bytes(b"x")
    reply = desk.start("compressor", ["film.mp4"], preset="small")
    assert reply.status == 400 and "FFmpeg" in reply.json["error"]


def _place() -> bytes:
    exif = Image.Exif()
    exif[0x010F] = "Camera"
    exif[0x0112] = 6  # Turned.
    return exif.tobytes()


def test_a_picture_gets_the_wanted_size(desk: Desk) -> None:
    source = photo(desk.media / "large.jpg", (4000, 3000), quality=100)
    assert source.stat().st_size > MEGABYTE
    job = desk.run("compressor", ["large.jpg"], preset="target", target=1)
    assert job.result["files"][0]["state"] == "done" and job.result["files"][0]["after"] <= MEGABYTE


# --- Converter ---


@needs_tools
@pytest.mark.parametrize(
    ("source", "options", "target", "codecs"),
    [("a.mkv", BIG, "mp4", ("h264", "aac")), ("a.avi", BIG, "webm", ("vp9", "opus")),
     ("a.mp4", ("-c:v", "libx264", "-c:a", "aac"), "mkv", ("h264", "aac")),
     ("a.mp4", ("-c:v", "libx264", "-c:a", "aac"), "mp3", ("", "mp3")),
     ("a.mkv", BIG, "flac", ("", "flac")), ("a.mov", BIG, "wav", ("", "pcm_s16le")),
     ("a.mkv", BIG, "opus", ("", "opus")), ("a.mkv", BIG, "m4a", ("", "aac"))],
)  # fmt: skip
def test_films_and_their_sound_are_converted(
    studio: Desk, source: str, options: tuple[str, ...], target: str, codecs: tuple[str, str]
) -> None:
    film(studio.media / source, *options)
    job = studio.run("converter", [source], formats={"video": target})
    assert (job.state, job.error) == (SUCCEEDED, "")
    info = studio.look(studio.media / "Converted" / f"a.{target}")
    assert (info.picture.codec if info.picture else "", info.sound) == codecs
    assert abs(info.duration - 2) < 0.3 and studio.leftovers() == []


@needs_tools
def test_sound_is_converted_and_a_silent_film_explained(studio: Desk) -> None:
    film(studio.media / "song.wav", "-map", "1:a")
    film(studio.media / "silent.mp4", "-c:v", "libx264", sound=False)
    job = studio.run("converter", ["song.wav", "silent.mp4"], formats={"audio": "mp3", "video": "mp3"})
    done, silent = job.result["files"]
    assert done["name"] == "song.mp3" and done["state"] == "done"
    assert silent["state"] == "failed" and silent["note"] == "This video has no sound."


@needs_tools
def test_turned_and_odd_films_keep_their_shape(studio: Desk) -> None:
    film(studio.media / "odd.mkv", "-c:v", "ffv1", "-pix_fmt", "yuv444p", size="321x201")
    studio.run("converter", ["odd.mkv"], formats={"video": "mp4"})
    info = studio.look(studio.media / "Converted" / "odd.mp4")
    assert (
        info.picture
        and (info.picture.width, info.picture.height) == (320, 200)
        and info.picture.simple_colours
    )


@pytest.mark.parametrize("target", ["jpg", "png", "webp", "avif"])
def test_pictures_are_converted(desk: Desk, target: str) -> None:
    heif = pytest.importorskip("pillow_heif")
    heif.from_pillow(Image.new("RGB", (300, 200), (200, 30, 30))).save(desk.media / "phone.heic")
    Image.new("RGBA", (40, 30), (0, 0, 0, 0)).save(desk.media / "clear.png")
    names = ["phone.heic", "clear.png"]
    job = desk.run("converter", names, formats={"image": target})
    assert [row["state"] for row in job.result["files"]] == ["done", "done"], job.result
    with Image.open(desk.media / "Converted" / f"phone.{target}") as image:
        red, green, _ = image.convert("RGB").getpixel((150, 100))  # type: ignore[misc]
        assert image.size == (300, 200) and red > 170 and green < 60
    with Image.open(desk.media / "Converted" / f"clear.{target}") as image:
        pixel = image.convert("RGBA").getpixel((5, 5))
        assert pixel == (255, 255, 255, 255) if target == "jpg" else pixel[3] == 0  # type: ignore[index]


def test_a_picture_is_turned_the_right_way_up(desk: Desk) -> None:
    photo(desk.media / "turned.jpg", (800, 600), exif=_place())
    desk.run("converter", ["turned.jpg"], formats={"image": "webp"})
    with Image.open(desk.media / "Converted" / "turned.webp") as image:
        assert image.size == (600, 800)
        assert image.getexif().get(0x010F) == "Camera" and image.getexif().get(0x0112, 1) == 1


def test_results_without_a_folder_are_downloads(desk: Desk) -> None:
    for number in range(2):
        (desk.media / f"{number}.png").write_bytes(picture(number))
    job = desk.run("converter", ["0.png"], to_gallery=False, formats={"image": "jpg"})
    reply = desk.browser.get(f"/api/jobs/{job.id}/file")
    assert reply.body[:3] == b"\xff\xd8\xff" and reply.headers["Content-Type"] == "image/jpeg"
    assert "attachment" in reply.headers["Content-Disposition"]
    job = desk.run("converter", ["0.png", "1.png"], to_gallery=False, formats={"image": "jpg"})
    archive = zipfile.ZipFile(io.BytesIO(desk.browser.get(f"/api/jobs/{job.id}/file").body))
    assert archive.namelist() == ["0.jpg", "1.jpg"] and job.size > 0
    assert not (desk.media / "Converted").exists()


# --- Trouble ---


@needs_tools
@pytest.mark.parametrize("tool", ["compressor", "converter"])
def test_a_running_film_can_be_stopped(studio: Desk, tool: str) -> None:
    film(studio.media / "long.mkv", "-c:v", "mpeg4", "-q:v", "2", seconds=60, size="1280x720")
    options = {"preset": "high"} if tool == "compressor" else {"formats": {"video": "webm"}}
    job_id = studio.start(tool, ["long.mkv"], **options).json["job"]["id"]
    wait_for(lambda: (job := studio.veil.jobs.get(job_id)) and job.part > 0, 30)
    started = time.monotonic()
    studio.veil.jobs.cancel(job_id)
    job = studio.end(job_id)
    assert job.state == CANCELLED and time.monotonic() - started < 5
    assert not list((studio.media).rglob("long*.mp4")) and studio.leftovers() == []


@needs_tools
def test_a_film_that_takes_too_long_is_stopped(studio: Desk) -> None:
    film(studio.media / "long.mkv", "-c:v", "mpeg4", seconds=60, size="1280x720")
    key = ("converter", "convert")
    studio.veil.addons.stands[key[0]].wake()
    studio.veil.jobs._handlers[key] = replace(studio.veil.jobs._handlers[key], timeout=1.0)
    job = studio.run("converter", ["long.mkv"], formats={"video": "webm"})
    assert job.state == FAILED and "too long" in job.error and studio.leftovers() == []


@needs_tools
@pytest.mark.parametrize(("reason", "state"), [("Cancelled.", CANCELLED), ("This took too long.", FAILED)])
def test_a_task_that_ends_while_a_file_is_read_does_not_blame_the_file(
    studio: Desk, monkeypatch: pytest.MonkeyPatch, reason: str, state: str
) -> None:
    """A program that is ended in the middle may look like one that cannot read the file."""
    film(studio.media / "good.mkv", "-c:v", "mpeg4", seconds=1)

    def run(*_: Any, **__: Any) -> Any:
        (job,) = [job for job in studio.veil.jobs.all() if job.state == "running"]
        job.stop(reason)
        raise process.ProcessError("ffprobe took too long and was stopped.")

    monkeypatch.setattr(contract, "run", run)
    job = studio.run("converter", ["good.mkv"], formats={"video": "webm"})
    assert (job.state, job.error) == (state, reason) and studio.leftovers() == []


@needs_tools
@pytest.mark.parametrize("tool", ["compressor", "converter"])
def test_damaged_files_do_not_stop_the_others(studio: Desk, tool: str) -> None:
    (studio.media / "bad.jpg").write_bytes(b"\xff\xd8\xff" + bytes(5000))
    (studio.media / "bad.mp4").write_bytes(os.urandom(5000))
    photo(studio.media / "good.jpg")
    cut = film(studio.media / "cut.mkv", *BIG, seconds=8).read_bytes()
    (studio.media / "cut.mkv").write_bytes(cut[: len(cut) // 3])
    options = {"preset": "small"} if tool == "compressor" else {"formats": {"image": "webp", "video": "mp4"}}
    job = studio.run(tool, ["bad.jpg", "bad.mp4", "cut.mkv", "good.jpg"], **options)
    assert [row["state"] for row in job.result["files"]] == ["failed", "failed", "failed", "done"], job.result
    assert all("damaged" in row["note"] for row in job.result["files"][:3])
    assert str(studio.media) not in str(job.snapshot()) and studio.leftovers() == []


def test_a_full_disk_is_noticed_before_the_start(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    photo(desk.media / "a.jpg")
    refs, folder = desk.refs("a.jpg"), desk.folder
    usage = namedtuple("usage", "total used free")
    monkeypatch.setattr(shutil, "disk_usage", lambda path: usage(10**12, 10**12, 1024**3 + 1000))
    for tool, options in (("compressor", {"preset": "small"}), ("converter", {"formats": {"image": "png"}})):
        reply = desk.browser.post(f"/api/addons/{tool}/start", {"files": refs, "folder": folder, **options})
        assert reply.status == 400 and "disk space" in reply.json["error"]
    assert desk.tasks() == []


@pytest.mark.parametrize("tool", ["compressor", "converter"])
@pytest.mark.parametrize(
    "wrong",
    [{"files": []}, {"files": ["gallery:999"]}, {"files": ["/etc/passwd"]}, {"files": ["upload:../../x"]},
     {"folder": "../.."}, {"folder": "unknown"}, {"preset": "-vf", "formats": {"image": "-f"}},
     {"preset": None, "formats": None}, {"preset": "target", "target": -5, "formats": {"image": ["jpg"]}},
     {"preset": "../x", "formats": {"image": "mp4"}}],
)  # fmt: skip
def test_made_up_requests_are_refused(desk: Desk, tool: str, wrong: dict[str, Any]) -> None:
    photo(desk.media / "a.jpg")
    good = {"files": desk.refs("a.jpg"), "folder": "", "preset": "small", "formats": {"image": "png"}}
    assert desk.browser.post(f"/api/addons/{tool}/start", {**good, **wrong}).status == 400
    assert desk.tasks() == []


# --- Hostile files ---

HOSTILE = {
    "playlist.mp4": "#EXTM3U\n#EXT-X-TARGETDURATION:5\n#EXTINF:5,\n{secret}\n#EXT-X-ENDLIST\n",
    "network.mp4": "#EXTM3U\n#EXT-X-TARGETDURATION:5\n#EXTINF:5,\nhttp://127.0.0.1:{port}/x.ts\n#EXT-X-ENDLIST\n",
    "list.mkv": "ffconcat version 1.0\nfile {secret}\n",
    "manifest.webm": '<?xml version="1.0"?><MPD xmlns="urn:mpeg:dash:schema:mpd:2011" type="static">'
    "<Period><BaseURL>http://127.0.0.1:{port}/</BaseURL></Period></MPD>",
    "reference.avi": '#EXTM3U\n#EXT-X-MAP:URI="file://{secret}"\n#EXTINF:1,\nconcat:{secret}\n',
}


@needs_tools
@pytest.mark.parametrize("name", HOSTILE)
def test_a_film_cannot_make_ffmpeg_open_other_files(
    studio: Desk, tmp_path: Path, name: str, server: Browser
) -> None:
    """Such files look like films, but are lists of addresses."""
    secret = film(tmp_path / "secret.ts", "-c:v", "mpeg2video", "-c:a", "mp2")
    seen: list[str] = []
    with Listener(seen) as port:
        (studio.media / name).write_text(HOSTILE[name].format(secret=secret, port=port), "utf-8")
        for tool, options in (
            ("compressor", {"preset": "small"}),
            ("converter", {"formats": {"video": "mkv"}}),
        ):
            assert studio.run(tool, [name], **options).state == FAILED
    assert seen == [] and [path.name for path in studio.media.rglob("*") if path.is_file()] == [name]


@needs_tools
@pytest.mark.parametrize("protected", [False, True])
def test_veil_itself_limits_what_ffmpeg_opens(studio: Desk, tmp_path: Path, protected: bool) -> None:
    """Newer versions refuse the tricks above by themselves, older ones do not. Without ``ONLY_FILES``, these work."""
    ffprobe = studio.veil.binaries.find("ffprobe")
    assert ffprobe is not None
    film(tmp_path / "secret.ts", "-c:v", "mpeg2video", "-c:a", "mp2")
    (tmp_path / "list.m3u8").write_text(
        "#EXTM3U\n#EXT-X-TARGETDURATION:5\n#EXTINF:5,\nsecret.ts\n#EXT-X-ENDLIST\n"
    )
    limits = ONLY_FILES if protected else ()

    def opens(address: str) -> bool:
        return process.run(ffprobe, ["-v", "error", *limits, "-i", address], timeout=10).code == 0

    assert opens(f"file:{tmp_path / 'list.m3u8'}") is not protected
    seen: list[str] = []
    with Listener(seen) as port:
        assert not opens(f"http://127.0.0.1:{port}/film.mp4")
        assert bool(seen) is not protected


@needs_tools
@pytest.mark.parametrize(
    "name", ["-y.mp4", "-i -f lavfi.mp4", "a%03d.mp4", "http:x.mp4", "a;touch b.mp4", "$(id).mp4"]
)
def test_names_never_become_options(studio: Desk, name: str) -> None:
    if os.name == "nt" and ":" in name:
        pytest.skip("Windows does not allow this name")
    shutil.copy(film(studio.media / "source.mkv", *BIG), studio.media / name)
    job = studio.run("converter", [name], formats={"video": "mkv"})
    assert job.state == SUCCEEDED, job.error
    assert len(list((studio.media / "Converted").iterdir())) == 1


def test_ffmpeg_gets_only_absolute_paths() -> None:
    from veil.core.media.ffmpeg import _file

    with pytest.raises(ValueError):
        _file(Path("-y.mp4"))


@pytest.mark.parametrize(
    "answer",
    [{}, {"streams": None}, {"streams": ["x"], "format": {"duration": "nan"}},
     {"streams": [{"codec_type": "video", "width": "inf", "height": 5}]},
     {"streams": [{"codec_type": "video", "width": 10**9, "height": 10**9}]},
     {"streams": [{"codec_type": "video", "width": 10, "height": 10, "avg_frame_rate": "0/0",
                   "sample_aspect_ratio": "0:1", "bit_rate": "-5"}], "format": {"duration": "1e999"}}],
)  # fmt: skip
def test_absurd_answers_of_ffprobe_do_no_harm(answer: dict[str, Any]) -> None:
    try:
        info = understand(answer, 1000)
    except Problem:
        return
    assert 0 <= info.duration < 10**9
    if info.picture:
        assert min(shrink(info.picture, 720).width, shrink(info.picture, 720).height) >= 2


@needs_tools
@pytest.mark.parametrize(
    ("rate", "bits"), [(16_000, "69k"), (22_050, "96k"), (44_100, "192k"), (48_000, "160k")]
)
def test_silence_around_a_voice_does_not_stop_the_encoder(tmp_path: Path, rate: int, bits: str) -> None:
    """The usual way of FFmpeg to write AAC never ended for the first three."""
    voice = spoken(tmp_path / "voice.wav", "Front_Center")
    command = [
        program("ffmpeg"),
        "-v",
        "error",
        "-nostdin",
        "-i",
        str(voice),
        "-af",
        f"aresample={rate},adelay=6000:all=1,apad=pad_dur=3",
    ]
    subprocess.run([*command, *AAC, "-b:a", bits, str(tmp_path / "voice.m4a")], check=True, timeout=20)
