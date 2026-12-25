# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Editing videos, through the addresses that the page uses and with the real FFmpeg."""

from __future__ import annotations

import io
import json
import subprocess
import threading
import time
from collections import namedtuple
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from tests.helpers import wait_for
from tests.test_media_tools import Desk, desk, digest, studio  # noqa: F401 - fixtures
from tests.tools import Listener, film, needs_tools, program
from veil.addons.editor.addon import EditorAddon
from veil.addons.editor.film_recipe import MAX_PARTS, clean_film
from veil.core.errors import Problem
from veil.core.jobs import CANCELLED, FAILED, SUCCEEDED, Job
from veil.core.media import ffmpeg as engine

BASE = "/api/addons/editor/films"
H264 = ("-c:v", "libx264", "-preset", "ultrafast", "-g", "25", "-pix_fmt", "yuv420p", "-c:a", "aac")
VP9 = ("-c:v", "libvpx-vp9", "-deadline", "realtime", "-cpu-used", "8", "-g", "25", "-c:a", "libopus")


def part(ref: str, start: float = 0, end: float = 2, **options: Any) -> dict[str, Any]:
    return {"ref": ref, "from": start, "to": end, **options}


def start(studio: Desk, parts: list[dict[str, Any]], **options: Any) -> Any:  # noqa: F811
    folder = options.pop("folder", studio.folder)
    data = {"parts": parts, "format": "mp4", "folder": folder, **options}
    return studio.browser.post(f"{BASE}/start", data)


def make(studio: Desk, parts: list[dict[str, Any]], **options: Any) -> Job:  # noqa: F811
    reply = start(studio, parts, **options)
    assert reply.status == 200, reply.json
    return studio.end(reply.json["job"]["id"])


def made(studio: Desk, job: Job, number: int = 0) -> Path:  # noqa: F811
    assert (job.state, job.error) == (SUCCEEDED, ""), job.error
    row = job.result["files"][number]
    assert row["state"] == "done", row
    return studio.media / "Edited" / str(row["name"])


def bands(path: Path, *options: str, seconds: float = 2, size: str = "320x240", rate: int = 25) -> Path:
    """A film whose left third is red, whose middle is green and whose right third is blue."""
    third = (
        f"color=%s:duration={seconds}:size={int(size.split('x')[0]) // 2}x{size.split('x')[1]}:rate={rate}"
    )
    command = [program("ffmpeg"), "-v", "error", "-y"]
    for colour in ("red", "blue"):
        command += ["-f", "lavfi", "-i", third % colour]
    command += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}"]
    command += ["-filter_complex", "[0][1]hstack[v]", "-map", "[v]", "-map", "2:a", *(options or H264)]
    subprocess.run([*command, str(path)], check=True, timeout=60)
    return path


def picture_at(studio: Desk, path: Path, at: float) -> Image.Image:  # noqa: F811
    addon = studio.veil.addons.addons["editor"]
    assert isinstance(addon, EditorAddon)
    return Image.open(io.BytesIO(addon.films.ffmpeg.frame(path, at, 1280))).convert("RGB")


def colour(image: Image.Image, across: float, down: float) -> str:
    red, green, blue = image.getpixel((int(image.width * across), int(image.height * down)))  # type: ignore[misc]
    if max(red, green, blue) < 60:
        return "black"
    return "red" if red > blue else "blue"


# --- Cutting without loss ---


@needs_tools
def test_a_cut_at_a_key_frame_loses_nothing(studio: Desk) -> None:  # noqa: F811
    source = film(studio.media / "a.mp4", *H264, seconds=6)
    before = digest(source)
    (ref,) = studio.refs("a.mp4")
    for begin in (0, 2):
        job = make(studio, [part(ref, begin, 4)])
        info = studio.look(made(studio, job))
        assert "exactly as before" in job.result["files"][0]["note"]
        assert info.picture and info.picture.setup == studio.look(source).picture.setup  # type: ignore[union-attr]
        assert info.sound == "aac" and abs(info.duration - (4 - begin)) < 0.15
    assert digest(source) == before and studio.leftovers() == []


@needs_tools
def test_an_exact_cut_encodes_and_a_quick_one_moves(studio: Desk) -> None:  # noqa: F811
    film(studio.media / "a.mp4", *H264, seconds=6)
    (ref,) = studio.refs("a.mp4")
    parts = [part(ref, 2.4, 4)]
    exact = studio.browser.post(f"{BASE}/check", {"parts": parts, "format": "mp4"}).json
    quick = studio.browser.post(f"{BASE}/check", {"parts": parts, "format": "mp4", "quick": True}).json
    assert (exact["copied"], exact["starts"]) == (False, [2.4]) and (quick["copied"], quick["starts"]) == (
        True,
        [2],
    )
    assert abs(studio.look(made(studio, make(studio, parts))).duration - 1.6) < 0.1
    assert abs(studio.look(made(studio, make(studio, parts, quick=True))).duration - 2) < 0.15


@needs_tools
@pytest.mark.parametrize("form", ["mp4", "webm"])
def test_a_piece_in_the_middle_is_cut_out_without_loss(studio: Desk, form: str) -> None:  # noqa: F811
    source = film(studio.media / f"a.{form}", *(H264 if form == "mp4" else VP9), seconds=6)
    (ref,) = studio.refs(source.name)
    job = make(studio, [part(ref, 0, 2), part(ref, 4, 6)], format=form)
    result = made(studio, job)
    assert "exactly as before" in job.result["files"][0]["note"]
    assert abs(studio.look(result).duration - 4) < 0.2 and studio.leftovers() == []


# --- Joining and reshaping ---


@needs_tools
def test_videos_of_all_kinds_are_joined(studio: Desk) -> None:  # noqa: F811
    bands(studio.media / "wide.mp4", size="640x360", rate=30)
    film(studio.media / "tall.webm", *VP9, size="180x320", sound=False)
    film(studio.media / "old.avi", "-c:v", "mpeg4", "-c:a", "libmp3lame", "-ar", "22050", "-ac", "1")
    wide, tall, old = studio.refs("wide.mp4", "tall.webm", "old.avi")
    parts = [part(wide), part(tall, 0.5, 1.5), part(old), part(wide, 1, 2)]
    result = made(studio, make(studio, parts))
    info = studio.look(result)
    assert info.picture and (info.picture.width, info.picture.height) == (640, 360)
    assert (info.picture.codec, info.sound) == ("h264", "aac") and abs(info.duration - 6) < 0.15
    assert abs(info.picture.rate - 30) < 0.5
    assert colour(picture_at(studio, result, 1), 0.1, 0.5) == "red"
    assert colour(picture_at(studio, result, 2.5), 0.1, 0.5) == "black"  # Bars next to the tall one.
    assert colour(picture_at(studio, result, 5.5), 0.9, 0.5) == "blue"
    assert result.name == "wide.mp4" and studio.leftovers() == []


@needs_tools
def test_sound_and_picture_stay_together_over_many_cuts(studio: Desk) -> None:  # noqa: F811
    film(studio.media / "a.mp4", *H264, seconds=4)
    (ref,) = studio.refs("a.mp4")
    result = made(studio, make(studio, [part(ref, i / 10, i / 10 + 0.33) for i in range(30)]))
    command = [program("ffprobe"), "-v", "error", "-of", "json",
               "-show_entries", "stream=codec_type,duration", str(result)]  # fmt: skip
    streams = json.loads(subprocess.run(command, check=True, capture_output=True, timeout=30).stdout)[
        "streams"
    ]
    lengths = [float(stream["duration"]) for stream in streams]
    assert len(lengths) == 2 and abs(lengths[0] - lengths[1]) < 0.06
    assert abs(lengths[0] - 30 * 8 / 25) < 0.06  # Each part is rounded to whole pictures.


@needs_tools
def test_turning_flipping_and_cropping(studio: Desk) -> None:  # noqa: F811
    bands(studio.media / "a.mp4", size="640x360")
    (ref,) = studio.refs("a.mp4")
    looks: list[tuple[dict[str, Any], tuple[int, int], str, str]] = [
        ({"mirror": True}, (640, 360), "blue", "red"),
        ({"turn": 180}, (640, 360), "blue", "red"),
        ({"turn": 90}, (360, 640), "red", "red"),
        ({"ratio": [1, 1]}, (360, 360), "red", "blue"),
        ({"ratio": [9, 16]}, (202, 360), "red", "blue"),
        ({"crop": [0.5, 0, 0.5, 1]}, (320, 360), "blue", "blue"),
    ]
    for look, size, left, right in looks:
        result = made(studio, make(studio, [part(ref, 0, 0.4, **look)]))
        image = picture_at(studio, result, 0)
        assert image.size == size, look
        assert (colour(image, 0.1, 0.1), colour(image, 0.9, 0.1)) == (left, right), look
    turned = picture_at(studio, made(studio, make(studio, [part(ref, 0, 0.4, turn=270)])), 0)
    assert (colour(turned, 0.5, 0.1), colour(turned, 0.5, 0.9)) == ("blue", "red")


@needs_tools
def test_a_video_of_a_phone_that_lies_on_its_side(studio: Desk) -> None:  # noqa: F811
    """Phones store tall videos lying down, with a note that says how to turn them."""
    flat = bands(studio.media / "flat.mp4", size="640x360")
    command = [program("ffmpeg"), "-v", "error", "-display_rotation", "90",
               "-i", str(flat), "-c", "copy", str(studio.media / "phone.mp4")]  # fmt: skip
    subprocess.run(command, check=True, timeout=30)
    (ref,) = studio.refs("phone.mp4")
    look = studio.browser.post(f"{BASE}/look", {"file": ref}).json
    assert (look["width"], look["height"]) == (360, 640)
    kept, cropped = (
        made(studio, make(studio, [part(ref, 0, 0.6, **options)]))
        for options in ({}, {"crop": [0, 0, 1, 0.5]})
    )
    first, second = (picture_at(studio, path, 0) for path in (kept, cropped))
    assert first.size == (360, 640) and second.size == (360, 320)
    assert colour(second, 0.5, 0.5) == colour(first, 0.5, 0.25)


@needs_tools
@pytest.mark.parametrize("speed", [0.25, 0.5, 1.5, 4])
def test_speed_changes_picture_and_sound_together(studio: Desk, speed: float) -> None:  # noqa: F811
    film(studio.media / "a.mp4", *H264, seconds=4)
    (ref,) = studio.refs("a.mp4")
    end = min(4, 2 * speed)
    info = studio.look(made(studio, make(studio, [part(ref, 0, end, speed=speed)])))
    assert abs(info.duration - end / speed) < 0.15 and info.sound == "aac"


@needs_tools
def test_volume_and_silence(studio: Desk) -> None:  # noqa: F811
    film(studio.media / "a.mp4", *H264)
    (ref,) = studio.refs("a.mp4")
    silent, loud = (make(studio, [part(ref, volume=volume)]) for volume in (0, 200))
    assert studio.look(made(studio, silent)).sound == "" and studio.look(made(studio, loud)).sound == "aac"
    assert "exactly" in silent.result["files"][0]["note"]  # Neither needs new pictures.
    assert "exactly" in loud.result["files"][0]["note"]


@needs_tools
def test_each_part_can_become_its_own_file(studio: Desk) -> None:  # noqa: F811
    film(studio.media / "a.mp4", *H264, seconds=4)
    film(studio.media / "b.mp4", *H264)
    a, b = studio.refs("a.mp4", "b.mp4")
    job = make(studio, [part(a, 0, 1), part(a, 1, 4), part(b)], together=False)
    assert [row["name"] for row in job.result["files"]] == ["a, part 1.mp4", "a, part 2.mp4", "b.mp4"]
    lengths = [round(studio.look(made(studio, job, number)).duration) for number in range(3)]
    assert lengths == [1, 3, 2] and studio.leftovers() == []


@needs_tools
@pytest.mark.parametrize(
    ("form", "codec"), [("mp3", "mp3"), ("m4a", "aac"), ("opus", "opus"), ("wav", "pcm_s16le")]
)
def test_only_the_sound(studio: Desk, form: str, codec: str) -> None:  # noqa: F811
    film(studio.media / "a.mp4", *H264, seconds=4)
    film(studio.media / "quiet.mp4", *H264, sound=False)
    a, quiet = studio.refs("a.mp4", "quiet.mp4")
    for parts, seconds in (
        ([part(a, 1, 3)], 2),
        ([part(a, 0, 1, volume=50), part(quiet), part(a, 2, 4, speed=2)], 4),
    ):
        info = studio.look(made(studio, make(studio, parts, format=form)))
        assert info.sound == codec and info.picture is None and abs(info.duration - seconds) < 0.15


@needs_tools
def test_a_single_picture_goes_into_the_gallery(studio: Desk) -> None:  # noqa: F811
    bands(studio.media / "a.mp4", size="640x360")
    (ref,) = studio.refs("a.mp4")
    for form, kind in (("jpg", "JPEG"), ("png", "PNG")):
        data = {"part": part(ref, 1.5, 1.6, ratio=[1, 1]), "format": form, "folder": studio.folder}
        reply = studio.browser.post(f"{BASE}/still", data)
        assert reply.status == 200, reply.json
        path = made(studio, studio.end(reply.json["job"]["id"]))
        assert path.name == f"a 0m01.5s.{form}"
        image = Image.open(io.BytesIO(path.read_bytes()))
        assert (image.format, image.size) == (kind, (360, 360))
        assert studio.browser.get(f"/api/files?source=gallery&search={form}&kinds=image").json["total"] == 1


# --- What the page needs ---


@needs_tools
def test_the_page_gets_the_video_and_small_pictures(studio: Desk) -> None:  # noqa: F811
    source = film(studio.media / "a.mp4", *H264)
    (ref,) = studio.refs("a.mp4")
    reply = studio.browser.get(f"{BASE}/media?file={ref}", Range="bytes=0-9")
    assert reply.status == 206 and reply.body == source.read_bytes()[:10]
    assert reply.headers["content-type"] == "video/mp4"
    for at in (0, 1000, 999_999):
        image = Image.open(
            io.BytesIO(studio.browser.post(f"{BASE}/frame", {"file": ref, "at": at, "edge": 160}).body)
        )
        assert image.size == (160, 120)


@needs_tools
def test_the_estimate_is_near_the_result(studio: Desk) -> None:  # noqa: F811
    film(studio.media / "a.mp4", *H264, seconds=4, size="1280x720")
    (ref,) = studio.refs("a.mp4")
    for options in ({}, {"speed": 2}):
        parts = [part(ref, 0, 4, **options)]
        guess = studio.browser.post(f"{BASE}/check", {"parts": parts, "format": "mp4"}).json
        path = made(studio, make(studio, parts))
        assert path.stat().st_size / 6 < guess["bytes"] < path.stat().st_size * 6
        assert abs(studio.look(path).duration - guess["seconds"]) < 0.1


def test_without_ffmpeg_the_page_learns_it(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    monkeypatch.setattr(desk.veil.binaries, "find", lambda name: None)
    (desk.media / "a.mp4").write_bytes(b"\0\0\0\x18ftypmp42")
    assert desk.browser.get(f"{BASE}/options").json["ready"] is False
    reply = start(desk, [part(desk.refs("a.mp4")[0])])
    assert reply.status == 400 and "FFmpeg" in reply.json["error"]


# --- Attacks ---

_HOSTILE = "0,movie=/etc/passwd[x];[x]null"


@pytest.mark.parametrize(
    "wrong",
    [
        {"from": "0;-i /etc/passwd"}, {"to": _HOSTILE}, {"from": None}, {"from": True}, {"to": float("inf")},
        {"speed": "1,movie=x"}, {"speed": [1]}, {"volume": "100,ametadata=print:file=/tmp/x"},
        {"turn": "90,drawtext=textfile=/etc/passwd"}, {"turn": 45}, {"mirror": "true"},
        {"crop": [0, 0, _HOSTILE, 1]}, {"crop": {"w": 1}}, {"ratio": ["16:9", 1]}, {"ratio": [1]},
        {"ref": 5}, {"ref": None}, {"filter": "null"}, {"-i": "/etc/passwd"}, {"angle": 5}, {"mark": None},
        {"from": 1, "to": 1}, {"from": 2, "to": 1},
    ],
)  # fmt: skip
def test_nothing_but_numbers_reaches_ffmpeg(wrong: dict[str, Any]) -> None:
    clean_film({"parts": [part("gallery:1")], "format": "mp4"})
    with pytest.raises(Problem):
        clean_film({"parts": [part("gallery:1") | wrong], "format": "mp4"})


@pytest.mark.parametrize(
    "wrong",
    [
        {"format": "../../x"}, {"format": "mp4 -y"}, {"format": ["mp4"]}, {"format": "flac"}, {"side": 721},
        {"side": True}, {"side": "720"}, {"side": [720]}, {"parts": {}}, {"parts": []}, {"parts": ["x"]},
        {"parts": [part("gallery:1")] * (MAX_PARTS + 1)},
    ],
)  # fmt: skip
def test_wrong_films_are_refused(wrong: dict[str, Any]) -> None:
    with pytest.raises(Problem):
        clean_film({"parts": [part("gallery:1")], "format": "mp4"} | wrong)


@needs_tools
def test_extreme_numbers_become_possible_ones(studio: Desk) -> None:  # noqa: F811
    film(studio.media / "a.mp4", *H264)
    (ref,) = studio.refs("a.mp4")
    wild = part(ref, -5, 1e300, speed=1e9, volume=-3, crop=[9, 9, 0.0001, 9], ratio=[0, 1e9])
    info = studio.look(made(studio, make(studio, [wild])))
    assert info.sound == "" and abs(info.duration - 0.5) < 0.1
    reply = start(studio, [part(ref, 50, 60)])
    assert reply.status == 400 and "behind the end" in reply.json["error"]


@needs_tools
def test_a_playlist_that_calls_itself_a_video_opens_nothing(studio: Desk) -> None:  # noqa: F811
    secret = studio.media.parent / "secret.txt"
    secret.write_text("private")
    good = film(studio.media.parent / "good.mkv", *H264)
    seen: list[str] = []
    with Listener(seen) as port:
        lists = {
            "hls.mp4": f"#EXTM3U\n#EXTINF:1,\nhttp://127.0.0.1:{port}/x.ts\n#EXT-X-ENDLIST\n",
            "concat.mp4": f"ffconcat version 1.0\nfile '{good}'\n",
            "part-001.mkv": f"ffconcat version 1.0\nfile '{good}'\n",
            "text.webm": f"file:{secret}",
        }
        for name, text in lists.items():
            (studio.media / name).write_text(text)
        for ref in studio.refs(*lists):
            for path, data in (("look", {"file": ref}), ("start", {"parts": [part(ref)], "format": "mp4"})):
                reply = studio.browser.post(f"{BASE}/{path}", data)
                assert reply.status == 400 and str(studio.media.parent) not in reply.json["error"]
            assert studio.browser.post(f"{BASE}/frame", {"file": ref, "at": 0}).status == 400
    assert seen == [] and studio.tasks() == []


@needs_tools
def test_only_own_parts_can_be_joined(studio: Desk) -> None:  # noqa: F811
    addon = studio.veil.addons.addons["editor"]
    assert isinstance(addon, EditorAddon)
    for name in ("a.mkv", "part-1.mkv", "part-001.mkv\nfile x", "../part-001.mkv/x", "part-001.mp4"):
        with pytest.raises(ValueError, match="Only parts"):
            addon.films.ffmpeg.join(None, [studio.media / name], studio.media / "x.mp4", [],  # type: ignore[arg-type]
                                    duration=1, tell=lambda now: None)  # fmt: skip


@needs_tools
def test_damaged_and_strange_files_are_explained(studio: Desk) -> None:  # noqa: F811
    whole = film(studio.media / "whole.mkv", *H264, seconds=8)
    (studio.media / "broken.mkv").write_bytes(whole.read_bytes()[: whole.stat().st_size // 4])
    (studio.media / "empty.mp4").write_bytes(b"")
    (studio.media / "noise.webm").write_bytes(b"\x1aE\xdf\xa3" + b"\xff" * 5000)
    sound = film(studio.media.parent / "s.m4a", "-map", "1:a", "-c:a", "aac")
    (studio.media / "sound.mp4").write_bytes(sound.read_bytes())
    names = ["broken.mkv", "noise.webm", "sound.mp4"]
    for ref in studio.refs(*names):
        reply = start(studio, [part(ref, 0, 8)])
        text = reply.json["error"] if reply.status == 400 else studio.end(reply.json["job"]["id"]).error
        assert text and str(studio.media) not in text and "ffmpeg" not in text.lower()
    good, broken = studio.refs("whole.mkv", "broken.mkv")
    job = make(studio, [part(good, 0, 1), part(broken, 0, 8)], together=False)
    assert [row["state"] for row in job.result["files"]] == ["done", "failed"]
    assert studio.leftovers() == []


@needs_tools
def test_files_that_are_no_videos_are_refused(studio: Desk) -> None:  # noqa: F811
    Image.new("RGB", (8, 8)).save(studio.media / "a.png")
    assert "cannot be used here" in start(studio, [part(studio.refs("a.png")[0])]).json["error"]
    for ref in (*studio.refs("a.png"), "gallery:999", "upload:../../etc/passwd", "/etc/passwd", ""):
        assert start(studio, [part(ref)]).status in {400, 404}
        assert studio.browser.get(f"{BASE}/media?file={ref}").status in {400, 404}


@needs_tools
def test_a_name_cannot_become_an_option(studio: Desk) -> None:  # noqa: F811
    film(studio.media / "-y -f null.mp4", *H264)
    result = made(studio, make(studio, [part(studio.refs("-y -f null.mp4")[0], speed=2)]))
    assert result.name == "y -f null.mp4" and result.parent == studio.media / "Edited"


# --- Stopping, room and existing files ---


@needs_tools
def test_stopping_ends_ffmpeg_and_leaves_nothing(studio: Desk) -> None:  # noqa: F811
    film(studio.media / "a.mkv", "-c:v", "mpeg4", "-c:a", "pcm_s16le", seconds=60, size="1920x1080")
    (ref,) = studio.refs("a.mkv")
    job_id = start(studio, [part(ref, 0, 30), part(ref, 30, 60)]).json["job"]["id"]
    wait_for(lambda: studio.veil.jobs.get(job_id).part > 0, 60)  # type: ignore[union-attr]
    running = threading.active_count()
    before = time.monotonic()
    studio.browser.post("/api/jobs/cancel", {"id": job_id})
    job = studio.end(job_id)
    assert job.state == CANCELLED and time.monotonic() - before < 8
    assert not list((studio.media / "Edited").glob("*")) and studio.leftovers() == []
    assert threading.active_count() <= running


@needs_tools
def test_a_full_disk_is_noticed_before_the_start(studio: Desk, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    film(studio.media / "a.mp4", *H264)
    (ref,) = studio.refs("a.mp4")
    usage = namedtuple("usage", "total used free")
    monkeypatch.setattr("shutil.disk_usage", lambda path: usage(10**12, 10**12 - 2**30, 2**30))
    reply = start(studio, [part(ref, speed=2)])
    assert reply.status == 400 and "disk space" in reply.json["error"]
    still = {"part": part(ref, 0, 0.1), "format": "png", "folder": studio.folder}
    assert studio.tasks() == [] and studio.browser.post(f"{BASE}/still", still).status in {200, 400}


@needs_tools
def test_existing_files_are_never_replaced(studio: Desk) -> None:  # noqa: F811
    film(studio.media / "a.mp4", *H264)
    (studio.media / "Edited").mkdir()
    (studio.media / "Edited" / "a.mp4").write_bytes(b"precious")
    assert made(studio, make(studio, [part(studio.refs("a.mp4")[0])])).name == "a (2).mp4"
    assert (studio.media / "Edited" / "a.mp4").read_bytes() == b"precious"


@needs_tools
def test_date_and_place_only_stay_if_wanted(studio: Desk) -> None:  # noqa: F811
    film(studio.media / "a.mp4", *H264, "-metadata", "comment=SecretPlace")
    (ref,) = studio.refs("a.mp4")
    for parts in ([part(ref)], [part(ref, speed=2)]):
        for details in (False, True):
            data = made(studio, make(studio, parts, details=details)).read_bytes()
            assert b"SecretPlace" not in data or details
    assert b"SecretPlace" in made(studio, make(studio, [part(ref)], details=True)).read_bytes()


@needs_tools
def test_the_job_ends_if_the_result_gets_too_large(studio: Desk, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    film(studio.media / "a.mp4", *H264, seconds=6, size="1280x720")
    studio.veil.addons.stands["editor"].wake()
    handler = studio.veil.jobs._handlers[("editor", "film")]
    monkeypatch.setitem(studio.veil.jobs._handlers, ("editor", "film"),
                        type(handler)(run=handler.run, timeout=60, max_bytes=100_000))  # fmt: skip
    job = make(studio, [part(studio.refs("a.mp4")[0], end=6, speed=0.5)])
    assert job.state == FAILED and studio.leftovers() == []


def test_the_engine_only_reads_files(monkeypatch: pytest.MonkeyPatch) -> None:
    """The list for joining needs its own rule. It must never reach files of a user."""
    options = engine._open(engine.Cut(Path("/x/a.mp4").absolute(), 1, 2))
    allowed = options[options.index("-format_whitelist") + 1].split(",")
    assert options[options.index("-protocol_whitelist") + 1] == "file"
    assert not {"concat", "hls", "dash", "image2", "lavfi"} & set(allowed)
