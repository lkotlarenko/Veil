# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Compressor and Converter with pictures that move, with and without the real FFmpeg."""

from __future__ import annotations

import io
import random
import subprocess
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from PIL import Image, ImageChops, ImageStat

from tests.animations import DELAYS, difference, drawn, gif, gif_frame, moving, pictures_in
from tests.helpers import Browser
from tests.test_media_tools import Desk
from tests.tools import film, needs_tools, program, use_tools
from veil.addons.converter.addon import ConverterAddon
from veil.addons.gallery.addon import GalleryAddon
from veil.app import Application
from veil.core.jobs import FAILED, SUCCEEDED, Job, JobHandler
from veil.core.media.animated import AnimatedPictures, Options
from veil.core.media.ffmpeg import TooLarge
from veil.core.media.frame_plan import FramePlan, Step


@pytest.fixture
def desk(veil: Application, gallery: GalleryAddon, browser: Browser) -> Desk:
    return Desk(veil, gallery, browser)


@pytest.fixture
def studio(desk: Desk) -> Desk:
    use_tools(desk.veil)
    return desk


@pytest.fixture
def engine(studio: Desk) -> Iterator[AnimatedPictures]:
    addon = studio.veil.addons.addons["converter"]
    assert isinstance(addon, ConverterAddon)
    yield addon.animated


def put(desk: Desk, name: str, data: bytes) -> Path:
    path = desk.media / name
    path.write_bytes(data)
    return path


def result(desk: Desk, job: Job) -> tuple[Path, dict[str, Any]]:
    assert job.state == SUCCEEDED, job.error
    (row,) = job.result["files"]
    assert row["state"] == "done", row
    return next(desk.media.glob(f"*/{row['name']}")), row


def colourful(count: int = 6, size: tuple[int, int] = (160, 120)) -> list[Image.Image]:
    """Many more than 256 colours in each frame."""
    frames = []
    for number in range(count):
        red = Image.linear_gradient("L").resize(size)
        green = Image.radial_gradient("L").resize(size).rotate(number * 20)
        blue = Image.new("L", size, 60 + number * 5)
        frames.append(Image.merge("RGB", (red, green, blue)).convert("RGBA"))
    return frames


def mean_difference(first: list[Image.Image], second: list[Image.Image]) -> float:
    """How far colours are off in the worst frame, where something can be seen."""
    means = [
        ImageStat.Stat(
            ImageChops.difference(one.convert("RGB"), other.convert("RGB")), other.getchannel("A")
        ).mean
        for one, other in zip(first, second, strict=True)
    ]
    return max(max(mean) for mean in means)


def noise(count: int = 8, size: tuple[int, int] = (800, 600)) -> list[Image.Image]:
    """Several megabytes, whatever the format."""
    choice = random.Random(3)  # noqa: S311 - only noise
    return [Image.frombytes("RGB", size, choice.randbytes(size[0] * size[1] * 3)).convert("RGBA") for _ in range(count)]  # fmt: skip


def times_of_film(path: Path) -> list[int]:
    """When each picture of a film begins, in milliseconds."""
    command = [program("ffprobe"), "-v", "error", "-select_streams", "v", "-show_entries", "frame=pts_time", "-of", "csv=p=0", str(path)]  # fmt: skip
    text = subprocess.run(command, check=True, capture_output=True, text=True, timeout=30).stdout
    return [round(float(line.strip(",")) * 1000) for line in text.split()]


# --- Converter ---


@pytest.mark.parametrize("target", ["gif", "webp", "apng"])
@pytest.mark.parametrize("source", ["GIF", "WEBP", "PNG", "AVIF"])
def test_moving_pictures_stay_moving_without_ffmpeg(desk: Desk, monkeypatch: pytest.MonkeyPatch, source: str, target: str) -> None:  # fmt: skip
    monkeypatch.setattr(desk.veil.binaries, "find", lambda name: None)
    data = moving(source, plays=0 if source == "AVIF" else 3)
    put(desk, f"a.{source.lower()}", data)
    path, row = result(desk, desk.run("converter", [f"a.{source.lower()}"], formats={"moving": target}))
    assert path.suffix == {"apng": ".png"}.get(target, f".{target}") and not row.get("note")
    frames, times = pictures_in(path)
    assert tuple(times) == DELAYS
    if source != "AVIF" and target != "webp":
        assert difference(frames, drawn()) == 0


@needs_tools
@pytest.mark.parametrize("clear", [True, False])
def test_a_gif_with_many_colours_keeps_times_rounds_and_holes(studio: Desk, engine: AnimatedPictures, clear: bool) -> None:  # fmt: skip
    frames = colourful()
    if clear:
        for frame in frames:
            frame.paste((0, 0, 0, 0), (0, 0, 40, 40))
    times = [70, 500, 30, 200, 20, 1000]
    put(studio, "a.webp", moving("WEBP", frames, times, plays=5))
    for few in (False, True):
        motion = {"moving": {"colours": 32, "dither": "none"}} if few else {}
        path, _row = result(
            studio, studio.run("converter", ["a.webp"], formats={"moving": "gif"}, motion=motion)
        )
        found = engine.look(path)
        assert found and (found.kind, list(found.delays), found.plays) == ("gif", times, 5)
        made = pictures_in(path)[0]
        assert all((frame.getpixel((10, 10))[3] == 0) == clear for frame in made)  # type: ignore[index]
        assert all(frame.getpixel((100, 100))[3] == 255 for frame in made)  # type: ignore[index]
        assert mean_difference(made, frames) < (25 if few else 20)  # One table of colours for all frames.
        colours = {colour for frame in made for _count, colour in frame.getcolors(20000) or []}
        assert len(colours) <= (33 if few else 257)


@needs_tools
@pytest.mark.parametrize("target", ["mp4", "webm"])
def test_a_moving_picture_becomes_a_film_with_the_same_times(studio: Desk, target: str) -> None:
    put(studio, "a.gif", moving("GIF", plays=3))  # 121 points wide, and films need an even number.
    path, _row = result(studio, studio.run("converter", ["a.gif"], formats={"moving": target}))
    info = studio.look(path)
    assert info.picture and (info.picture.width, info.picture.height) == (120, 80) and not info.sound
    begins = [sum(DELAYS[:number]) for number in range(len(DELAYS))]
    found = times_of_film(path)
    assert len(found) == len(begins) and all(abs(a - b) <= 2 for a, b in zip(found, begins, strict=True))
    assert abs(info.duration * 1000 - sum(DELAYS)) < 80
    shot = subprocess.run([program("ffmpeg"), "-v", "error", "-i", str(path), "-frames:v", "1", "-f", "image2pipe", "-c:v", "png", "-"],
                          check=True, capture_output=True, timeout=30).stdout  # fmt: skip
    with Image.open(io.BytesIO(shot)) as image:
        assert min(image.convert("RGB").getpixel((115, 5))) > 245  # type: ignore[arg-type]  # White paper.


@needs_tools
@pytest.mark.parametrize("target", ["gif", "webp", "apng"])
def test_a_film_becomes_a_moving_picture(studio: Desk, engine: AnimatedPictures, target: str) -> None:
    film(studio.media / "trip.mp4", seconds=2, size="640x480")
    motion = {"video": {"edge": 320, "rate": 10}}
    path, row = result(
        studio, studio.run("converter", ["trip.mp4"], formats={"video": target}, motion=motion)
    )
    found = engine.look(path)
    assert found and (found.width, found.height, found.plays) == (320, 240, 0) and not row.get("note")
    assert 19 <= found.frames <= 21 and abs(found.length - 2000) <= 110 and set(found.delays) == {100}
    assert studio.leftovers() == []


@needs_tools
def test_only_the_beginning_of_a_long_film_is_used_and_said(studio: Desk, engine: AnimatedPictures, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    monkeypatch.setattr("veil.core.media.animated.FILM_LENGTH", 2.0)
    monkeypatch.setattr("veil.addons.converter.addon.FILM_LENGTH", 2.0)
    film(studio.media / "long.mp4", seconds=6)
    path, row = result(studio, studio.run("converter", ["long.mp4"], formats={"video": "gif"}))
    found = engine.look(path)
    assert found and abs(found.length - 2000) < 120 and "first 2 seconds" in row["note"]


@pytest.mark.parametrize("chosen", [{"moving": "jpg"}, {"image": "jpg"}, {"image": "avif"}])
def test_a_format_that_does_not_move_is_never_chosen_silently(desk: Desk, chosen: dict[str, str]) -> None:
    put(desk, "a.gif", moving("GIF", [Image.new("RGBA", (121, 80)), *drawn(3, clear=False)], [50] * 4))
    path, row = result(desk, desk.run("converter", ["a.gif"], formats=chosen))
    assert row["note"] == "Only the first picture was kept, because this format does not move."
    with Image.open(path) as image:
        assert image.convert("RGB").getpixel((100, 5))[0] > 200  # type: ignore[index]  # Not the empty one.


@pytest.mark.parametrize(("chosen", "kind"), [("webp", "webp"), ("png", "png")])
def test_choices_from_before_keep_pictures_moving(desk: Desk, chosen: str, kind: str) -> None:
    """Somebody with an older page, or with an own program, only knows formats for pictures."""
    put(desk, "a.gif", moving("GIF"))
    path, row = result(desk, desk.run("converter", ["a.gif"], formats={"image": chosen}))
    assert path.suffix == f".{kind}" and len(pictures_in(path)[0]) == 10 and not row.get("note")


def test_the_page_learns_which_pictures_move(desk: Desk) -> None:
    put(desk, "a.gif", moving("GIF"))
    put(desk, "b.gif", moving("GIF", drawn(1), [50]))
    put(desk, "c.png", moving("PNG"))
    put(desk, "d.gif", b"GIF89a damaged")
    refs = desk.refs("a.gif", "b.gif", "c.png", "d.gif")
    reply = desk.browser.post("/api/addons/converter/look", {"files": refs})
    assert reply.json["moving"] == [refs[0], refs[2]]
    choices = desk.browser.get("/api/addons/converter/formats").json["formats"]
    assert [entry["id"] for entry in choices["moving"]] == [
        "gif",
        "webp",
        "apng",
        "mp4",
        "webm",
        "jpg",
        "png",
        "avif",
    ]
    assert "does not move" in choices["moving"][5]["help"] and "moving picture" in choices["video"][3]["help"]


def test_films_of_pictures_need_ffmpeg_and_say_so(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(desk.veil.binaries, "find", lambda name: None)
    put(desk, "a.gif", moving("GIF"))
    reply = desk.start("converter", ["a.gif"], formats={"moving": "mp4"})
    assert reply.status == 400 and "FFmpeg" in reply.json["error"]


def test_smaller_and_with_fewer_frames(desk: Desk) -> None:
    put(desk, "a.gif", moving("GIF", drawn(20, (640, 400)), [50] * 20))
    motion = {"moving": {"edge": 320, "rate": 10, "colours": 64}}
    path, _row = result(desk, desk.run("converter", ["a.gif"], formats={"moving": "webp"}, motion=motion))
    frames, times = pictures_in(path)
    assert {frame.size for frame in frames} == {(320, 200)} and times == [100] * 10


@pytest.mark.parametrize("motion", [
    [], "x", {"moving": 5}, {"moving": {"edge": 7}}, {"moving": {"edge": True}}, {"moving": {"edge": "480"}}, {"moving": {"rate": 10**9}},
    {"moving": {"colours": 3}}, {"video": {"rate": -1}}, {"moving": {"dither": "none,movie=/etc/passwd"}}, {"moving": {"dither": []}},
])  # fmt: skip
def test_made_up_sizes_are_refused(desk: Desk, motion: Any) -> None:
    put(desk, "a.gif", moving("GIF"))
    reply = desk.start("converter", ["a.gif"], formats={"moving": "webp"}, motion=motion)
    assert reply.status == 400 or motion in ([], "x")
    assert not desk.tasks() or motion in ([], "x")


@pytest.mark.parametrize("tool", ["compressor", "converter"])
def test_bombs_fail_calmly_and_the_others_go_on(desk: Desk, tool: str) -> None:
    put(desk, "bomb.gif", gif(65535, 65535, [gif_frame()] * 3))
    put(desk, "good.gif", moving("GIF", colourful(12, (900, 600)), [50] * 12))
    job = desk.run(
        tool, ["bomb.gif", "good.gif"], preset="small", formats={"moving": "webp", "image": "webp"}
    )
    bomb, good = job.result["files"]
    assert bomb["state"] == "failed" and "too large" in bomb["note"] and good["state"] == "done"
    assert desk.leftovers() == []


# --- Compressor ---


@pytest.mark.parametrize("tools", [False, pytest.param(True, marks=needs_tools)])
@pytest.mark.parametrize(("form", "ending"), [("GIF", "gif"), ("WEBP", "webp"), ("PNG", "webp")])
def test_moving_pictures_get_smaller_and_still_move(desk: Desk, monkeypatch: pytest.MonkeyPatch, form: str, ending: str, tools: bool) -> None:  # fmt: skip
    if tools:
        use_tools(desk.veil)
    else:
        monkeypatch.setattr(desk.veil.binaries, "find", lambda name: None)
    source = put(desk, f"a.{form.lower()}", moving(form, colourful(12, (900, 600)), [20] * 12, plays=2))
    before = source.read_bytes()
    path, row = result(desk, desk.run("compressor", [source.name], preset="small"))
    assert path.suffix == f".{ending}" and row["after"] < len(before) and source.read_bytes() == before
    frames, times = pictures_in(path)
    assert {frame.size for frame in frames} == {(480, 320)} and sum(times) == 240 and 1 < len(frames) < 12


@pytest.mark.parametrize("form", ["GIF", "WEBP"])
def test_a_moving_picture_gets_the_wanted_size(desk: Desk, form: str) -> None:
    source = put(desk, f"a.{form.lower()}", moving(form, noise(), [50] * 8))
    assert source.stat().st_size > 2_500_000
    path, _row = result(desk, desk.run("compressor", [source.name], preset="target", target=1))
    assert 100_000 < path.stat().st_size <= 1_000_000 and len(pictures_in(path)[0]) > 1


def test_a_moving_picture_that_is_small_already_is_kept(desk: Desk) -> None:
    put(desk, "a.gif", moving("GIF", drawn(10, clear=False)))
    job = desk.run("compressor", ["a.gif"], preset="high")
    assert job.result["files"][0]["state"] in {"kept", "skipped", "done"}
    if job.result["files"][0]["state"] == "done":
        assert job.result["files"][0]["after"] < job.result["files"][0]["before"]


@pytest.mark.parametrize("preset", ["small", "balanced", "high"])
def test_the_estimate_is_near_the_result(desk: Desk, preset: str) -> None:
    source = put(desk, "a.gif", moving("GIF", colourful(12, (900, 600)), [50] * 12))
    data = {"files": desk.refs(source.name), "preset": preset}
    guess = desk.browser.post("/api/addons/compressor/estimate", data).json["after"]
    job = desk.run("compressor", [source.name], preset=preset)
    after = job.result["files"][0].get("after") or source.stat().st_size
    assert after / 6 < guess < after * 6


# --- The engine with FFmpeg ---


@needs_tools
def test_the_limit_for_the_size_counts_for_ffmpeg_too(
    engine: AnimatedPictures, desk: Desk, tmp_path: Path
) -> None:
    source = put(desk, "a.webp", moving("WEBP", colourful(), [50] * 6))
    plan = FramePlan(tuple(Step(0, number, 50) for number in range(6)))
    for form in ("gif", "mp4"):
        folder = tmp_path / form
        folder.mkdir()
        job = Job("a" * 32, "converter", "start", "Test", folder, JobHandler(run=lambda job, params: {}), desk.veil.jobs)  # fmt: skip
        with pytest.raises(TooLarge):
            engine.write(job, [source], plan, Options(form, limit=900), folder)
        assert list(folder.iterdir()) == []


@needs_tools
def test_frames_that_look_the_same_keep_their_time(engine: AnimatedPictures, desk: Desk) -> None:
    frame = colourful(1)[0]
    noise = colourful(3)
    put(desk, "a.png", moving("PNG", [frame, noise[1], frame, noise[2]], [100, 250, 100, 300]))
    path, _row = result(desk, desk.run("converter", ["a.png"], formats={"moving": "gif"}))
    found = engine.look(path)
    assert found and found.delays == (100, 250, 100, 300)


def test_a_damaged_moving_picture_is_explained(desk: Desk) -> None:
    put(desk, "a.gif", moving("GIF")[:-150])
    for tool in ("compressor", "converter"):
        job = desk.run(tool, ["a.gif"], preset="small", formats={"moving": "webp", "image": "webp"})
        assert job.state == FAILED or job.result["files"][0]["state"] == "failed"
