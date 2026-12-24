# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Editing moving pictures: any order of frames, the edits of a photo on all of them, and files made of photos and films."""

# ruff: noqa: F811 - fixtures
from __future__ import annotations

import io
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from tests.animations import DELAYS, drawn, gif, gif_frame, moving, pictures_in
from tests.files import picture
from tests.test_media_tools import Desk, desk, digest, studio  # noqa: F401 - fixtures
from tests.tools import film, needs_tools
from veil.addons.editor import motion_worker
from veil.addons.editor.motion_desk import SCRIPT, plan_of
from veil.addons.editor.motion_worker import Studio
from veil.core.errors import Problem
from veil.core.jobs import CANCELLED, FAILED, SUCCEEDED, Job
from veil.core.media.ffmpeg import FFmpeg
from veil.core.media.picture_worker import Refused
from veil.core.packaged import PARTS

BASE = "/api/addons/editor/motion"
STEPS = [[0, at, delay] for at, delay in enumerate(DELAYS)]
COLOURS = [(200, 30, 30, 255), (30, 200, 30, 255), (30, 30, 200, 255)]


def flat(*colours: tuple[int, int, int, int], size: tuple[int, int] = (120, 80)) -> list[Image.Image]:
    return [Image.new("RGBA", size, colour) for colour in colours]


@pytest.fixture
def table(desk: Desk) -> Desk:
    (desk.media / "party.gif").write_bytes(moving("GIF"))
    (desk.media / "three.webp").write_bytes(moving("WEBP", flat(*COLOURS), [100, 200, 300]))
    (desk.media / "photo.png").write_bytes(picture(1, 200, 100))
    return desk


def start(desk: Desk, files: list[str], **data: Any) -> Any:
    data = {"steps": STEPS, "format": "webp", "folder": desk.folder, **data}
    return desk.browser.post(f"{BASE}/start", {"files": desk.refs(*files), **data})


def run(desk: Desk, files: list[str], **data: Any) -> Job:
    reply = start(desk, files, **data)
    assert reply.status == 200, reply.json
    return desk.end(reply.json["job"]["id"])


def result(desk: Desk, job: Job) -> Path:
    assert (job.state, job.error) == (SUCCEEDED, "")
    return desk.media / "Edited" / str(job.result["files"][0]["name"])


def show(desk: Desk, name: str, **data: Any) -> Any:
    return desk.browser.post(f"{BASE}/show", {"file": desk.refs(name)[0], "edge": 480, **data})


# --- The page ---


def test_the_page_learns_which_files_move(table: Desk) -> None:
    party, photo = table.refs("party.gif", "photo.png")
    found = table.browser.post(f"{BASE}/look", {"files": [party, photo]}).json["files"]
    assert found[party] == {"moving": True, "delays": list(DELAYS), "plays": 0}
    assert found[photo] == {"moving": False, "delays": [500], "plays": 0}


def test_frames_are_shown_with_their_edits(table: Desk) -> None:
    reply = show(table, "three.webp", first=1, count=2)
    assert (reply.status, reply.headers["Content-Type"]) == (200, "image/webp")
    sheet = Image.open(io.BytesIO(reply.body)).convert("RGB")
    assert sheet.size == (120, 160)
    green, blue = sheet.getpixel((60, 40)), sheet.getpixel((60, 120))
    assert isinstance(green, tuple) and isinstance(blue, tuple)
    assert green[1] > 150 > green[0] and blue[2] > 150 > blue[1]
    turned = Image.open(io.BytesIO(show(table, "three.webp", count=3, recipe={"turn": 90, "saturation": -100}).body))  # fmt: skip
    assert turned.size == (80, 360)
    red = turned.convert("RGB").getpixel((40, 60))
    assert isinstance(red, tuple) and max(red) - min(red) < 6
    assert Image.open(io.BytesIO(show(table, "photo.png").body)).size == (200, 100)


@pytest.mark.parametrize("data", [{"count": 17}, {"count": 0}, {"first": -1}, {"first": 10}, {"first": 9, "count": 2}, {"count": 2, "edge": 1600}, {"recipe": {"turn": 45}}, {"recipe": []}])  # fmt: skip
def test_impossible_frames_are_refused(table: Desk, data: dict[str, Any]) -> None:
    reply = show(table, "party.gif", **data)
    assert reply.status == 400 and "Traceback" not in reply.json["error"]


def test_a_photo_has_only_one_frame(table: Desk) -> None:
    for wrong in ({"first": 1}, {"count": 2}):
        reply = show(table, "photo.png", **wrong)
        assert (reply.status, reply.json["error"]) == (400, "This frame does not exist.")


def test_the_helper_never_makes_a_picture_that_is_too_high(table: Desk) -> None:
    path = table.media / "high.webp"
    path.write_bytes(moving("WEBP", flat(*COLOURS * 3, size=(20, 2000)), [100] * 9))
    task = {"do": "show", "path": str(path), "first": 0, "edge": 2400, "recipe": {}, "stamp": ""}
    assert Studio().do({**task, "count": 8})
    with pytest.raises(Refused):
        Studio().do({**task, "count": 9})


# --- Results ---


@pytest.mark.parametrize("form", ["gif", "webp", "apng"])
def test_frames_go_in_any_order_and_the_original_stays(table: Desk, form: str) -> None:
    before = digest(table.media / "three.webp")
    steps = [[0, 2, 300], [0, 1, 200], [0, 1, 50], [0, 0, 100]]
    made = result(table, run(table, ["three.webp"], steps=steps, plays=3, format=form))
    frames, times = pictures_in(made)
    assert made.name == f"three.{'png' if form == 'apng' else form}" and times == [300, 200, 50, 100]
    main = [max(range(3), key=lambda band, frame=frame: frame.getpixel((60, 40))[band]) for frame in frames]  # type: ignore[misc]  # fmt: skip
    assert main == [2, 1, 1, 0]
    assert digest(table.media / "three.webp") == before


def test_edits_count_for_every_frame(table: Desk) -> None:
    mark = {
        "kind": "text",
        "text": "Hi",
        "colour": "light",
        "place": "middle-centre",
        "size": 60,
        "opacity": 100,
    }
    recipe = {"crop": [0, 0, 0.5, 1], "turn": 90, "saturation": -100, "size": [60, 60], "mark": mark}
    made = result(
        table, run(table, ["three.webp"], steps=[[0, 0, 100], [0, 1, 100], [0, 2, 100]], recipe=recipe)
    )
    frames, _times = pictures_in(made)
    # Turned: 80 by 120. The left half of that: 40 by 120. At most 60 by 60: 20 by 60.
    assert {frame.size for frame in frames} == {(20, 60)} and len(frames) == 3
    for frame in frames:
        bands = [band.getextrema() for band in frame.convert("RGB").split()]
        assert bands[0][1] > 220, "the text is on every frame"  # type: ignore[operator]
        corner = frame.convert("RGB").getpixel((2, 2))
        assert isinstance(corner, tuple) and max(corner) - min(corner) < 12


def test_photos_become_a_moving_picture(table: Desk) -> None:
    (table.media / "tall.png").write_bytes(picture(9, 50, 100))
    steps = [[0, 0, 500], [1, 0, 250], [2, 2, 100]]
    made = result(table, run(table, ["photo.png", "tall.png", "three.webp"], steps=steps))
    frames, times = pictures_in(made)
    assert times == [500, 250, 100] and {frame.size for frame in frames} == {(200, 100)}
    assert made.name == "photo.webp"


def test_leaving_frames_out_keeps_the_time(table: Desk) -> None:
    _frames, times = pictures_in(result(table, run(table, ["party.gif"], every=2)))
    assert times == [first + second for first, second in zip(DELAYS[::2], DELAYS[1::2], strict=True)]


def test_a_gif_without_other_edits_keeps_its_exact_colours(table: Desk) -> None:
    made = result(table, run(table, ["party.gif"], steps=STEPS[::-1], format="gif"))
    frames, times = pictures_in(made)
    originals, _times = pictures_in(table.media / "party.gif")
    assert times == list(DELAYS[::-1])
    assert [frame.tobytes() for frame in frames] == [frame.tobytes() for frame in originals[::-1]]


@needs_tools
@pytest.mark.parametrize("form", ["gif", "mp4", "webm"])
def test_films_and_optimised_gifs(studio: Desk, form: str) -> None:
    (studio.media / "party.gif").write_bytes(moving("GIF", drawn(clear=False)))
    options = {"colours": 16, "dither": "pattern"} if form == "gif" else {}
    made = result(studio, run(studio, ["party.gif"], format=form, recipe={"exposure": 20}, **options))
    assert made.suffix == f".{form}" and made.stat().st_size > 100
    if form == "gif":
        frames, times = pictures_in(made)
        assert times == list(DELAYS)
        assert len(frames[3].convert("RGB").getcolors(1000) or []) <= 16


def test_films_need_their_program(table: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(FFmpeg, "ready", False)
    reply = start(table, ["party.gif"], format="mp4")
    assert (reply.status, reply.json["error"]) == (400, "Films need FFmpeg. Set it up first.")


@needs_tools
def test_a_part_of_a_video_becomes_frames(studio: Desk) -> None:
    film(studio.media / "clip.mp4", seconds=2)
    ref = studio.refs("clip.mp4")[0]
    reply = studio.browser.post(
        f"{BASE}/reel", {"file": ref, "from": 0.5, "to": 1.5, "edge": 320, "rate": 10}
    )
    job = studio.end(reply.json["job"]["id"])
    assert (job.state, job.file) == (SUCCEEDED, "clip.png")
    made = f"job:{job.id}"
    found = studio.browser.post(f"{BASE}/look", {"files": [made]}).json["files"][made]
    assert found["moving"] and 9 <= len(found["delays"]) <= 11 and set(found["delays"]) == {100}
    reply = studio.browser.post(f"{BASE}/start", {"files": [made], "steps": [[0, 3, 100], [0, 0, 100]], "format": "gif", "folder": studio.folder})  # fmt: skip
    assert len(pictures_in(result(studio, studio.end(reply.json["job"]["id"])))[0]) == 2


@needs_tools
@pytest.mark.parametrize("data", [{"from": 0, "to": 61}, {"from": 1, "to": 1}, {"from": 2, "to": 1}, {"from": "0", "to": 1}, {"from": 0, "to": float("1e400")}, {}])  # fmt: skip
def test_impossible_parts_of_a_video(studio: Desk, data: dict[str, Any]) -> None:
    film(studio.media / "clip.mp4", seconds=1)
    assert studio.browser.post(f"{BASE}/reel", {"file": studio.refs("clip.mp4")[0], **data}).status == 400


@pytest.mark.parametrize("form", ["png", "jpg"])
def test_a_single_frame_can_be_saved(table: Desk, form: str) -> None:
    ref = table.refs("three.webp")[0]
    data = {
        "file": ref,
        "at": 1,
        "format": form,
        "folder": table.folder,
        "recipe": {"crop": [0, 0, 0.5, 0.5]},
    }
    job = table.end(table.browser.post(f"{BASE}/still", data).json["job"]["id"])
    made = result(table, job)
    assert made.name == f"three, frame 2.{form}"
    with Image.open(made) as frame:
        assert (frame.format, frame.size) == ({"png": "PNG", "jpg": "JPEG"}[form], (60, 40))
        point = frame.convert("RGB").getpixel((30, 20))
    assert isinstance(point, tuple) and point[1] > 150 > point[0]


def test_a_frame_that_does_not_exist_is_not_saved(table: Desk) -> None:
    ref = table.refs("three.webp")[0]
    reply = table.browser.post(
        f"{BASE}/still", {"file": ref, "at": 3, "format": "png", "folder": table.folder}
    )
    job = table.end(reply.json["job"]["id"])
    assert (job.state, job.error) == (FAILED, "This frame does not exist.")
    assert not (table.media / "Edited").exists() or not list((table.media / "Edited").iterdir())


@pytest.mark.parametrize("wrong", [{"format": "gif"}, {"format": "../x"}, {"at": -1}, {"at": 5000}, {"folder": "nope"}])  # fmt: skip
def test_a_frame_is_only_saved_in_known_ways(table: Desk, wrong: dict[str, Any]) -> None:
    data = {"file": table.refs("three.webp")[0], "at": 0, "format": "png", "folder": table.folder, **wrong}
    assert table.browser.post(f"{BASE}/still", data).status in (400, 404)
    assert not table.tasks()


def test_only_videos_become_frames(table: Desk) -> None:
    reply = table.browser.post(f"{BASE}/reel", {"file": table.refs("party.gif")[0], "from": 0, "to": 1})
    assert reply.status == 400 and not table.tasks()


# --- What nobody should be able to do ---


@pytest.mark.parametrize("wrong", [
    {"steps": []}, {"steps": None}, {"steps": [[0, 0]]}, {"steps": [[0, 0, 0]]}, {"steps": [[0, 0, 10**9]]},
    {"steps": [[-1, 0, 100]]}, {"steps": [[0, -1, 100]]}, {"steps": [[1, 0, 100]]}, {"steps": [[0, True, 100]]},
    {"steps": [[0, 0.5, 100]]}, {"steps": [["0", 0, 100]]}, {"steps": [[0, 0, 100]] * 5001},
    {"folder": "nope"}, {"plays": -1}, {"plays": 1001}, {"plays": "1"}, {"format": "exe"}, {"format": "../gif"}, {"dither": "none;x"},
    {"dither": ["fine"]}, {"format": ["gif"]}, {"colours": "all"}, {"quality": None}, {"every": "2"}, {"recipe": {"path": "/etc/passwd"}},
    {"recipe": {"mark": {"kind": "picture", "ref": "gallery:999", "name": "x", "place": "top-left", "size": 10, "opacity": 50}}},
])  # fmt: skip
def test_wrong_wishes_never_become_a_job(table: Desk, wrong: dict[str, Any]) -> None:
    reply = start(table, ["party.gif"], **wrong)
    assert reply.status in (400, 404), reply.json
    assert not table.tasks()


def test_a_frame_that_the_file_does_not_have_ends_the_job(table: Desk) -> None:
    job = run(table, ["party.gif"], steps=[[0, 10, 100]])
    assert (job.state, job.error) == (FAILED, "A frame of this moving picture does not exist.")


def test_bombs_are_refused_with_a_reason(table: Desk) -> None:
    (table.media / "bomb.gif").write_bytes(gif(65535, 65535, [gif_frame()] * 3))
    assert show(table, "bomb.gif").status == 400
    job = run(table, ["bomb.gif"], steps=[[0, 0, 100]])
    assert job.state == FAILED and "too large" in job.error
    assert not list(table.veil.jobs.get(job.id).folder.rglob("result.*"))  # type: ignore[union-attr]


def test_repeating_a_large_frame_is_limited(table: Desk) -> None:
    (table.media / "wide.webp").write_bytes(moving("WEBP", flat(*COLOURS, size=(3000, 3000)), [100] * 3))
    job = run(table, ["wide.webp"], steps=[[0, 0, 100]] * 5000)
    assert job.state == FAILED and "too large" in job.error


def test_only_files_that_veil_offers(table: Desk) -> None:
    for ref in ("/etc/passwd", "gallery:../../x", "upload:..", "C:\\x.gif", ""):
        for address, data in (("look", {"files": [ref]}), ("show", {"file": ref}), ("still", {"file": ref, "format": "png"}), ("reel", {"file": ref, "to": 1})):  # fmt: skip
            assert table.browser.post(f"{BASE}/{address}", data).status == 400


def test_the_work_can_be_stopped(table: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    (table.media / "long.webp").write_bytes(moving("WEBP", drawn(40, (900, 600)), [50] * 40))
    steps = [[0, at % 40, 50] for at in range(400)]
    number = start(table, ["long.webp"], steps=steps, recipe={"clarity": 50}).json["job"]["id"]
    table.veil.jobs.cancel(number)
    assert table.end(number).state == CANCELLED
    assert not [path for path in table.media.rglob("*") if "long" in path.name and path.name != "long.webp"]


def test_plans_have_limits() -> None:
    assert len(plan_of([[0, 0, 10]] * 5000, 0).steps) == 5000
    with pytest.raises(Problem):
        plan_of([[0, 0, 10]] * 5001, 0)


def test_the_helper_is_a_part_of_every_installer() -> None:
    assert Path(motion_worker.__file__).resolve() == SCRIPT
    assert "veil.addons.editor.motion_worker" in PARTS
