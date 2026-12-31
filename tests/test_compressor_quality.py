# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
# ruff: noqa: F401, F811 - fixtures of another file
"""The formats, the graphics card and the quality check of the Compressor."""

from __future__ import annotations

import io
import json
import zipfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any, cast

import pytest
from PIL import Image

from tests.helpers import wait_for
from tests.test_media_tools import BIG, Desk, desk, studio
from tests.tools import film, needs_tools
from veil.addons.compressor.addon import CompressorAddon
from veil.addons.compressor.checking import cuts, steps
from veil.addons.compressor.formats import REMEMBERED, Encoder, Encoders, candidates
from veil.addons.compressor.judging import (
    advise,
    like_vmaf,
    rating,
    read_psnr,
    read_ssim,
    read_vmaf,
    summary,
)
from veil.addons.compressor.plan import MEGABYTE, PRESETS, Size, own_wishes
from veil.core.job import CANCELLED, FAILED, SUCCEEDED
from veil.core.media.ffmpeg import Cut, FFmpeg

OWN: dict[str, Any] = {"preset": "custom", "codec": "h264", "quality": 25, "short_side": 0, "max_rate": 0, "sound": "aac", "picture": "auto"}  # fmt: skip


def own(**changes: Any) -> dict[str, Any]:
    return {**OWN, **changes}


def compressor(desk: Desk) -> CompressorAddon:
    addon = desk.veil.addons.addons["compressor"]
    assert isinstance(addon, CompressorAddon)
    return addon


def check(desk: Desk, name: str, **options: Any) -> dict[str, Any]:
    reply = desk.browser.post("/api/addons/compressor/check", {"file": desk.refs(name)[0], **own(**options)})
    assert reply.status == 200, reply.json
    job = desk.end(reply.json["job"]["id"])
    assert job.state == SUCCEEDED, job.error
    return {**job.result, "job": job}


# --- Formats ---


@needs_tools
@pytest.mark.parametrize(
    ("codec", "ending", "sound", "codecs"),
    [("h264", "mp4", "copy", ("h264", "mp3")), ("hevc", "mp4", "aac", ("hevc", "aac")),
     ("av1", "mp4", "opus", ("av1", "opus")), ("vp9", "webm", "copy", ("vp9", "opus")),
     ("h264", "mp4", "none", ("h264", ""))],
)  # fmt: skip
def test_every_format_and_every_kind_of_sound(
    studio: Desk,
    codec: str,
    ending: str,
    sound: str,
    codecs: tuple[str, str],
) -> None:
    film(studio.media / "a.mkv", "-c:v", "mpeg4", "-q:v", "2", "-c:a", "libmp3lame", size="640x480")
    job = studio.run("compressor", ["a.mkv"], **own(codec=codec, sound=sound, short_side=240, max_rate=10))
    (row,) = job.result["files"]
    assert row["state"] == "done", row
    info = studio.look(studio.media / "Compressed" / f"a.{ending}")
    assert info.picture and (info.picture.codec, info.sound) == codecs
    assert (info.picture.width, info.picture.height, round(info.picture.rate)) == (320, 240, 10)
    assert studio.leftovers() == []


@needs_tools
@pytest.mark.parametrize("codec", ["h264", "hevc", "av1", "vp9"])
def test_every_format_reaches_a_size(studio: Desk, codec: str) -> None:
    source = film(studio.media / "long.mkv", *BIG, seconds=8, size="640x480")
    assert source.stat().st_size > 1.5 * MEGABYTE
    job = studio.run("compressor", ["long.mkv"], **own(codec=codec, target=1))
    (row,) = job.result["files"]
    assert row["state"] == "done" and row["after"] <= MEGABYTE, row
    assert studio.leftovers() == []


@needs_tools
def test_personal_details_can_be_left_out(studio: Desk) -> None:
    film(studio.media / "a.mkv", *BIG, "-metadata", "title=At home")
    studio.run("compressor", ["a.mkv"], **OWN, details=False)
    assert "title" not in studio.look(studio.media / "Compressed" / "a.mp4").tags
    studio.run("compressor", ["a.mkv"], **OWN)
    assert studio.look(studio.media / "Compressed" / "a (2).mp4").tags["title"] == "At home"


@pytest.mark.parametrize(
    "wrong",
    [{"codec": "h265 -y"}, {"quality": 5}, {"quality": 99}, {"short_side": 7}, {"max_rate": 999}, {"sound": "loud"},
     {"picture": "exe"}, {"target": 99_999}, {"preset": "none"}],
)  # fmt: skip
def test_strange_wishes_are_refused(desk: Desk, wrong: dict[str, Any]) -> None:
    (desk.media / "a.mp4").write_bytes(b"x")
    reply = desk.start("compressor", ["a.mp4"], **own(**wrong))
    assert reply.status == 400


# --- The graphics card ---


class FakeFFmpeg:
    def __init__(self, listed: set[str], works: set[str]) -> None:
        self.listed, self.good, self.tried = listed, works, 0
        self.key = "one"

    def identity(self) -> str:
        return self.key

    def encoders(self) -> set[str]:
        return self.listed

    def try_out(self, options: Sequence[str], path: Path) -> bool:
        self.tried += 1
        return options[options.index("-c:v") + 1] in self.good


def test_only_encoders_that_really_work_are_offered_and_the_answer_is_remembered(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    computer = [Encoder(codec, family) for family in ("nvenc", "qsv") for codec in ("h264", "hevc")]
    monkeypatch.setattr("veil.addons.compressor.formats.candidates", lambda: computer)
    fake = FakeFFmpeg({"libx264", "libx265", "h264_nvenc", "hevc_nvenc", "h264_qsv"}, {"h264_qsv"})
    clock = [1000.0]

    def new() -> Encoders:
        return Encoders(cast(FFmpeg, fake), tmp_path / "encoders.json", lambda: clock[0])

    encoders = new()
    assert encoders.formats() == ["h264", "hevc"]
    assert encoders.cards() == {"h264": Encoder("h264", "qsv")} and fake.tried == 3
    assert encoders.choose("h264", graphics=True).name == "h264_qsv"
    assert encoders.choose("hevc", graphics=True).name == "libx265"
    assert encoders.choose("h264", graphics=False).name == "libx264"
    assert new().cards() == encoders.cards() and fake.tried == 3  # From the file.
    encoders.distrust(Encoder("h264", "qsv"))
    assert encoders.cards() == {} == new().cards()
    clock[0] += REMEMBERED + 1
    assert new().cards() and fake.tried == 6
    fake.key = "another FFmpeg"
    assert new().cards() and fake.tried == 9


@pytest.mark.parametrize("content", [b"", b"[]", b'{"key": "one", "time": "x"}', b"\xff\xfe", b'{"key": "one", "time": 1000, "formats": [], "cards": 5}'])  # fmt: skip
def test_a_damaged_memory_is_made_anew(tmp_path: Path, content: bytes) -> None:
    (tmp_path / "encoders.json").write_bytes(content)
    encoders = Encoders(
        cast(FFmpeg, FakeFFmpeg({"libx264"}, set())), tmp_path / "encoders.json", lambda: 1000.0
    )
    assert encoders.formats() == ["h264"]


def test_each_system_has_its_own_encoders(tmp_path: Path) -> None:
    for name in ("renderD128", "renderD129", "card0", "renderDx"):
        (tmp_path / name).touch()
    linux = candidates("linux", tmp_path)
    assert {item.device for item in linux if item.family == "vaapi"} == {
        str(tmp_path / f"renderD12{n}") for n in (8, 9)
    }
    assert {item.family for item in linux} == {"nvenc", "vaapi", "qsv"}
    assert {item.family for item in candidates("win32", tmp_path)} == {"nvenc", "amf", "qsv"}
    assert {item.name for item in candidates("darwin", tmp_path)} == {
        "h264_videotoolbox",
        "hevc_videotoolbox",
    }
    assert not [item for item in candidates("linux", tmp_path / "none") if item.family == "vaapi"]


def test_av1_of_some_cards_gets_a_size_without_a_strange_border() -> None:
    card = Encoder("av1", "vaapi", "/dev/dri/renderD128")
    for size in (Size(1920, 1080), Size(854, 480), Size(1080, 1920), Size(640, 360)):
        made = card.fit(size)
        assert made.width % 64 == 0 and made.height % 16 == 0
        assert made.width <= size.width and made.height <= size.height
        assert abs(made.width / made.height / (size.width / size.height) - 1) < 0.03
    assert card.fit(Size(1280, 720)) == Size(1280, 720)
    assert Encoder("av1").fit(Size(854, 480)) == Size(854, 480)


@needs_tools
@pytest.mark.parametrize("target", [0, 1])
def test_the_processor_steps_in_when_the_card_fails(
    studio: Desk,
    monkeypatch: pytest.MonkeyPatch,
    target: int,
) -> None:
    film(studio.media / "a.mkv", *BIG, seconds=8, size="640x480")
    addon = compressor(studio)
    broken = Encoder("h264", "nvenc") if target else Encoder("h264", "vaapi", "/dev/dri/renderD999")
    addon.encoders._known = addon.ffmpeg.identity(), ["h264"], {"h264": broken}
    job = studio.run("compressor", ["a.mkv"], **own(graphics=True, target=target))
    (row,) = job.result["files"]
    assert row["state"] == "done" and "processor did it" in row["note"], row
    assert addon.encoders.cards() == {} and studio.leftovers() == []


@needs_tools
def test_a_damaged_video_does_not_spoil_the_card(studio: Desk) -> None:
    source = film(studio.media / "a.mkv", *BIG)
    source.write_bytes(source.read_bytes()[:3000])
    addon = compressor(studio)
    broken = Encoder("h264", "vaapi", "/dev/dri/renderD999")
    addon.encoders._known = addon.ffmpeg.identity(), ["h264"], {"h264": broken}
    job = studio.run("compressor", ["a.mkv"], **own(graphics=True))
    assert job.state == FAILED and addon.encoders.cards() == {"h264": broken}


@needs_tools
def test_the_cards_of_this_computer_write_real_videos(studio: Desk) -> None:
    film(studio.media / "a.mkv", *BIG, size="854x480")
    ways = studio.browser.get("/api/addons/compressor/ways").json
    assert set(ways["formats"]) == {"h264", "hevc", "av1", "vp9"}
    for codec in ways["graphics"]:
        found = check(studio, "a.mkv", codec=codec, graphics=True, quality=20)
        assert found["graphics"] and found["note"] == "" and found["score"] > 80, found


@needs_tools
def test_an_encoder_that_writes_garbage_does_not_work(studio: Desk, tmp_path: Path) -> None:
    ffmpeg, path = compressor(studio).ffmpeg, tmp_path / "try.mp4"
    assert ffmpeg.try_out(["-c:v", "libx264"], path)
    assert not ffmpeg.try_out(
        ["-c:v", "libx264", "-vf", "hue=h=120,vflip"], path
    )  # It ran, but shows something else.
    assert not ffmpeg.try_out(["-c:v", "h264_nothing"], path) and not path.exists()


# --- Checking the quality ---


@needs_tools
def test_a_check_compares_the_result_with_the_original(studio: Desk) -> None:
    source = film(studio.media / "a.mkv", *BIG, seconds=3, size="640x480")
    good, bad = check(studio, "a.mkv", quality=18), check(studio, "a.mkv", quality=38)
    assert good["metric"] == bad["metric"] == "vmaf"
    assert good["mean"] > 90 > bad["mean"] and good["mean"] > bad["mean"] + 10
    for found in (good, bad):
        assert found["lowest"] <= found["fifth"] <= found["mean"] and found["speed"] > 0
        assert found["exact"] and 0 < found["after"] < found["before"] == source.stat().st_size
    assert bad["advice"]["kind"] == "poor" and bad["advice"]["better"]["quality"] < 38
    assert good["advice"]["kind"] in {"good", "wasteful"}
    after = studio.run("compressor", ["a.mkv"], **own(quality=18)).result["files"][0]["after"]
    assert abs(good["after"] / after - 1) < 0.02


@needs_tools
def test_the_pictures_of_a_check_show_the_same_moment(studio: Desk) -> None:
    film(studio.media / "a.mkv", *BIG, size="320x240")
    found = check(studio, "a.mkv", quality=20, short_side=120)
    job = found["job"]
    assert found["pictures"][0]["kind"] == "worst" and len(found["entries"]) == 2 * len(found["pictures"])
    with zipfile.ZipFile(job.folder / job.file) as archive:
        pair = [Image.open(io.BytesIO(archive.read(name))).convert("L") for name in found["entries"][:2]]
    assert pair[0].size == pair[1].size == (320, 240)
    differences = [abs(a - b) for a, b in zip(*(picture.tobytes() for picture in pair), strict=True)]
    assert sum(differences) / len(differences) < 20
    reply = studio.browser.get(f"/api/jobs/{job.id}/file/0")
    assert reply.status == 200 and reply.body[:2] == b"\xff\xd8"
    assert sorted(path.name for path in job.folder.rglob("*") if path.is_file()) == ["Comparison.zip"]


@needs_tools
def test_a_long_video_is_checked_in_three_places_or_as_a_whole(studio: Desk) -> None:
    film(studio.media / "a.mkv", "-c:v", "mpeg4", "-q:v", "4", "-c:a", "aac", seconds=40)
    parts, whole = check(studio, "a.mkv"), check(studio, "a.mkv", full=True)
    assert not parts["exact"] and whole["exact"]
    assert abs(parts["mean"] - whole["mean"]) < 8
    assert 0.5 < parts["after"] / whole["after"] < 2


@needs_tools
@pytest.mark.parametrize("missing", ["filter", "model"])
def test_without_vmaf_other_numbers_are_used_and_named(
    studio: Desk,
    monkeypatch: pytest.MonkeyPatch,
    missing: str,
) -> None:
    film(studio.media / "a.mkv", *BIG)
    if missing == "filter":
        has = FFmpeg.has_filter
        monkeypatch.setattr(FFmpeg, "has_filter", lambda self, name: name != "libvmaf" and has(self, name))
    else:
        monkeypatch.setattr("veil.addons.compressor.checking.read_vmaf", lambda data: read_vmaf(b"{}"))
    found = check(studio, "a.mkv", quality=20)
    assert found["metric"] == "ssim" and 0.8 < found["mean"] <= 1 and 25 < found["psnr"] <= 100
    assert found["score"] > 70


@needs_tools
@pytest.mark.parametrize("rate", [0, 12])
def test_other_rates_and_containers_do_not_shift_the_pictures(studio: Desk, rate: int) -> None:
    """WebM rounds times to milliseconds. A comparison with the picture before would look terrible."""
    film(studio.media / "a.mkv", *BIG, "-r", "30000/1001", seconds=3)
    for codec in ("vp9", "h264"):
        assert check(studio, "a.mkv", codec=codec, quality=16, max_rate=rate)["lowest"] > 75, codec


@needs_tools
def test_a_check_can_be_stopped(studio: Desk) -> None:
    film(studio.media / "a.mkv", "-c:v", "mpeg4", "-q:v", "2", seconds=60, size="1280x720")
    data = {"file": studio.refs("a.mkv")[0], **OWN, "full": True}
    job_id = studio.browser.post("/api/addons/compressor/check", data).json["job"]["id"]
    wait_for(lambda: (job := studio.veil.jobs.get(job_id)) and job.part > 0, 30)
    studio.veil.jobs.cancel(job_id)
    assert studio.end(job_id).state == CANCELLED and studio.leftovers() == []


@needs_tools
def test_only_videos_can_be_checked(studio: Desk) -> None:
    film(studio.media / "song.m4a", "-map", "1:a", "-c:a", "aac")
    reply = studio.browser.post("/api/addons/compressor/check", {"file": studio.refs("song.m4a")[0], **OWN})
    assert reply.status == 400 and "Only videos" in reply.json["error"]


def test_the_places_of_the_parts() -> None:
    path = Path("/a.mp4")
    assert cuts(path, 20, full=False) == cuts(path, 20, full=True) == [(path, 0.0, 20)]
    assert cuts(path, 900, full=True) == [(path, 0.0, 900)]
    found = cuts(path, 25, full=False)
    assert [start for _, start, _ in found] == [3.75, 12.5, 20.0]
    assert all(isinstance(item, Cut) and item.start + item.length <= 25 for item, _, _ in found)
    assert steps(150, short=True) == 1 and steps(216_000, short=False) == 72


# --- The verdict ---


def test_reports_are_read_and_nonsense_is_refused() -> None:
    frames = [
        {"frameNum": number, "metrics": {"vmaf": value}} for number, value in enumerate([96.0, 101.0, 60.0])
    ]
    marks = read_vmaf(json.dumps({"frames": frames}).encode())
    assert marks.values == (96.0, 100.0, 60.0) and summary(marks.values)["lowest"] == 60
    lines = b"n:1 Y:0.9 U:0.9 V:0.9 All:0.95 (13)\nn:2 Y:0.9 U:0.9 V:0.9 All:0.97 (15)\n"
    assert read_ssim(lines).numbers == (0, 1) and read_ssim(lines).values == (0.95, 0.97)
    assert read_psnr(b"n:1 mse_avg:0.0 psnr_avg:inf psnr_y:inf\nn:2 mse_avg:1 psnr_avg:41.5 x").values == (
        100.0,
        41.5,
    )
    for nonsense in (b"", b"{}", b"[]", b'{"frames": []}', b'{"frames": [{"frameNum": 0, "metrics": {}}]}'):
        with pytest.raises(ValueError):
            read_vmaf(nonsense)
    with pytest.raises(ValueError):
        read_ssim(b"nothing")


def test_ratings() -> None:
    assert [rating(score) for score in (95, 94.9, 90, 80, 70, 69.9, 0)] == [
        "transparent", "excellent", "excellent", "good", "noticeable", "poor", "poor"]  # fmt: skip
    assert like_vmaf(0) == 0 and like_vmaf(1) == 100 and like_vmaf(0.985) == 95 and 80 < like_vmaf(0.95) < 90


def test_advice_is_concrete() -> None:
    usual, size = own_wishes(30, 0), own_wishes(30, 0, target=20)
    poor = advise(72, 60, 1000, 200, usual)
    assert poor["kind"] == "poor" and 14 <= poor["better"]["quality"] <= 24
    assert advise(90, 50, 1000, 200, usual)["kind"] == "poor"  # One very bad moment is enough.
    assert advise(72, 60, 1000, 200, size)["better"]["target"] > 20
    assert advise(75, 60, 1000, 200, own_wishes(16, 480))["better"] == {"short_side": 720}
    wasted = advise(98, 95, 1000, 990, usual)
    assert wasted["kind"] == "useless" and wasted["better"]["quality"] > 30
    assert advise(85, 80, 1000, 1200, usual) == {"kind": "useless", "better": {}}
    assert advise(91, 82, 1000, 300, usual) == {"kind": "good", "better": {}}
    assert advise(99, 97, 1000, 800, usual)["kind"] == "wasteful"
    assert advise(99, 97, 1000, 800, PRESETS["archive"])["kind"] == "good"
