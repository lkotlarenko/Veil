# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Short moving previews of videos, and another moment as their small picture. With the real FFmpeg."""

# ruff: noqa: F811 - fixtures
from __future__ import annotations

import io
import os
import subprocess
import time
from itertools import pairwise
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from tests.files import picture
from tests.helpers import Browser, finish, wait_for
from tests.test_gallery import BASE, add, media, open_gallery, scan  # noqa: F401 - fixture
from tests.tools import needs_tools, program, use_tools
from veil.addons.gallery import overviews
from veil.addons.gallery.addon import GalleryAddon
from veil.app import Application
from veil.core.jobs import JobEngine
from veil.core.media import overview
from veil.core.media.overview import LENGTH, parts_of


def colours(folder: Path, name: str, seconds: int, *, sound: bool = True, size: str = "320x180") -> Path:
    """A film whose first half is red and whose second half is blue."""
    half = f"color=%s:duration={seconds / 2}:size={size}:rate=10"
    command = [program("ffmpeg"), "-v", "error", "-y", "-f", "lavfi", "-i", half % "red", "-f", "lavfi", "-i", half % "blue"]  # fmt: skip
    if sound:
        command += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}"]
    command += ["-filter_complex", "[0][1]concat=n=2[v]", "-map", "[v]", *(["-map", "2:a", "-c:a", "aac"] if sound else [])]  # fmt: skip
    command += ["-c:v", "libx264", "-preset", "ultrafast", "-g", "50", "-pix_fmt", "yuv420p", str(folder / name)]  # fmt: skip
    subprocess.run(command, check=True, timeout=60)
    return folder / name


@pytest.fixture
def films(veil: Application, browser: Browser, gallery: GalleryAddon, media: Path) -> dict[str, int]:
    """Three films in the Gallery, with the previews switched on. The newest comes first."""
    use_tools(veil)
    add(media, "still.png", picture(60, 40, 20))
    for age, (name, seconds, sound, size) in enumerate(
        [
            ("long.mp4", 60, True, "320x180"),
            ("tall.mp4", 8, False, "180x320"),
            ("short.mp4", 2, True, "320x180"),
        ]
    ):
        made = time.time() - 1000 * (age + 1)
        os.utime(colours(media, name, seconds, sound=sound, size=size), (made, made))
    gallery.context.settings.set("overviews", True)
    return {name: item["id"] for name, item in listed(browser, veil).items() if item["kind"] == "video"}


def listed(browser: Browser, veil: Application) -> dict[str, dict[str, Any]]:
    found = open_gallery(browser, veil)["list"]
    return {item["name"]: item for item in browser.get(f"{BASE}items?list={found}").json["items"] if item}


def kept(gallery: GalleryAddon) -> list[Path]:
    return sorted((gallery.context.cache / "overviews").glob("*/*"))


def colour(data: bytes) -> str:
    red, _, blue = Image.open(io.BytesIO(data)).convert("RGB").resize((1, 1)).getpixel((0, 0))  # type: ignore[misc]
    return "red" if red > blue else "blue"


@pytest.mark.parametrize("seconds", [0.5, 3, 5.4, 6, 11, 15, 60, 7200])
def test_the_parts_cover_the_whole_video_and_last_equally_long(seconds: float) -> None:
    parts = parts_of(seconds)
    assert sum(length for _, length in parts) == pytest.approx(min(LENGTH, seconds), rel=0.11)
    assert all(start >= 0 and start + length <= seconds + 0.001 for start, length in parts)
    assert all(one[0] + one[1] <= two[0] + 0.001 for one, two in pairwise(parts)), "no part is shown twice"  # fmt: skip
    if seconds > 20:
        assert parts[0][0] >= seconds * 0.05 and parts[-1][0] + parts[-1][1] <= seconds * 0.95
        assert parts[-1][0] > seconds * 0.7, "it is not only the beginning"


@needs_tools
def test_a_preview_shows_the_whole_video_and_is_small(veil: Application, browser: Browser, gallery: GalleryAddon, films: dict[str, int]) -> None:  # fmt: skip
    reply = browser.get(f"{BASE}overview/{films['long.mp4']}")
    assert reply.status == 200 and reply.headers["content-type"] == "video/mp4"
    (made,) = kept(gallery)
    info = gallery.films.look_at(made)
    assert info.picture is not None and info.sound == ""
    assert (info.picture.width, info.picture.height, info.picture.codec) == (384, 216, "h264")
    assert info.duration == pytest.approx(LENGTH, abs=0.3)
    assert colour(gallery.films.frame(made, 0.1, 64)) == "red"
    assert colour(gallery.films.frame(made, info.duration - 0.3, 64)) == "blue"
    assert made.stat().st_size < 300_000
    assert browser.get(f"{BASE}overview/{films['long.mp4']}").status == 200 and kept(gallery) == [made]


@needs_tools
def test_high_and_short_videos_keep_their_shape_and_length(browser: Browser, gallery: GalleryAddon, films: dict[str, int]) -> None:  # fmt: skip
    sizes = {}
    for name in ("tall.mp4", "short.mp4"):
        before = set(kept(gallery))
        assert browser.get(f"{BASE}overview/{films[name]}").status == 200
        (made,) = set(kept(gallery)) - before
        info = gallery.films.look_at(made)
        assert info.picture is not None
        sizes[name] = (info.picture.width, info.picture.height, round(info.duration))
    assert sizes == {"tall.mp4": (216, 384, 5), "short.mp4": (384, 216, 2)}


@needs_tools
def test_sound_is_a_choice_and_has_previews_of_its_own(browser: Browser, gallery: GalleryAddon, films: dict[str, int]) -> None:  # fmt: skip
    browser.get(f"{BASE}overview/{films['long.mp4']}")
    silent = kept(gallery)
    gallery.context.settings.set("overview_sound", True)
    assert browser.get(f"{BASE}overview/{films['long.mp4']}").status == 200
    (loud,) = set(kept(gallery)) - set(silent)
    assert gallery.films.look_at(loud).sound == "aac"
    assert browser.get(f"{BASE}overview/{films['tall.mp4']}").status == 200, "a video without sound has a preview, too"  # fmt: skip
    gallery.context.settings.set("overview_sound", False)
    before = kept(gallery)
    browser.get(f"{BASE}overview/{films['long.mp4']}")
    assert kept(gallery) == before, "the one without sound is still there"


@needs_tools
def test_ffmpeg_runs_once_and_looks_for_each_moment_itself(gallery: GalleryAddon, browser: Browser, films: dict[str, int], monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    commands: list[list[str]] = []
    real = gallery.films._context.run

    def run(job: Any, binary: Path, options: list[str], *args: Any, **more: Any) -> Any:
        if binary.stem == "ffmpeg" and "-filter_complex" in options:
            commands.append(list(options))
        return real(job, binary, options, *args, **more)

    monkeypatch.setattr(gallery.films._context, "run", run)
    browser.get(f"{BASE}overview/{films['long.mp4']}")
    (command,) = commands
    assert command.count("-i") == command.count("-ss") == 6 and command[command.index("-g") + 1] == "99999"
    for place, option in enumerate(command):
        if option == "-i":
            assert command[place - 4] == "-ss", "FFmpeg jumps to the moment before it reads"


@needs_tools
def test_without_the_switch_there_is_nothing(veil: Application, browser: Browser, gallery: GalleryAddon, films: dict[str, int]) -> None:  # fmt: skip
    gallery.context.settings.set("overviews", False)
    assert browser.get(f"{BASE}overview/{films['long.mp4']}").status == 404
    assert browser.post(f"{BASE}overviews/make", {"id": films["long.mp4"]}).status == 404
    gallery.context.settings.set("overviews", True)
    still = next(item["id"] for item in listed(browser, veil).values() if item["kind"] == "image")  # fmt: skip
    for wrong in (still, 999_999, "x", "1e3"):
        assert browser.get(f"{BASE}overview/{wrong}").status == 404
    assert kept(gallery) == []


@needs_tools
def test_the_screen_comes_first_and_waits_while_somebody_plays(browser: Browser, gallery: GalleryAddon, films: dict[str, int], monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    assert browser.post(f"{BASE}overviews/make", {"id": films["short.mp4"]}).json == {
        "ok": True,
        "made": True,
    }
    monkeypatch.setattr(type(gallery.context), "is_busy", lambda self: True)
    assert browser.post(f"{BASE}overviews/make", {"id": films["tall.mp4"]}).json == {
        "ok": True,
        "later": True,
    }
    assert len(kept(gallery)) == 1
    assert browser.get(f"{BASE}overview/{films['tall.mp4']}").status == 200, "who points at one gets it"


@needs_tools
def test_a_damaged_video_is_tried_once(veil: Application, browser: Browser, gallery: GalleryAddon, films: dict[str, int], media: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    (media / "broken.mp4").write_bytes(b"this is no film" * 100)
    scan(gallery)
    number = listed(browser, veil)["broken.mp4"]["id"]
    tried = []
    real = overview.Overviews.make

    def make(self: Any, *args: Any, **more: Any) -> Any:
        tried.append(1)
        return real(self, *args, **more)

    monkeypatch.setattr(overview.Overviews, "make", make)
    for _ in range(3):
        assert browser.post(f"{BASE}overviews/make", {"id": number}).json == {"ok": True, "made": False}
    assert len(tried) == 1 and not list((gallery.context.cache / "overviews").glob("*/*.tmp"))


@needs_tools
def test_how_much_space_they_need(browser: Browser, gallery: GalleryAddon, films: dict[str, int], monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    state = browser.get(f"{BASE}overviews").json
    assert (state["videos"], state["made"], state["used"], state["measured"]) == (3, 0, 0, False)
    assert state["each"] == {"silent": 200_000, "sound": 235_000} and state["free"] > 0
    monkeypatch.setattr(overviews, "ENOUGH", 2)
    for name in ("long.mp4", "tall.mp4"):
        browser.get(f"{BASE}overview/{films[name]}")
    state = browser.get(f"{BASE}overviews").json
    used = sum(file.stat().st_size for file in kept(gallery))
    assert (state["made"], state["used"], state["measured"]) == (2, used, True)
    assert state["each"] == {"silent": used // 2, "sound": used // 2 + 35_000}, "its own previews count"
    state = browser.post(f"{BASE}overviews/clear", {}).json
    assert (state["made"], state["used"]) == (0, 0) and kept(gallery) == []


@needs_tools
def test_the_limit_drops_what_nobody_looked_at(browser: Browser, gallery: GalleryAddon, films: dict[str, int], monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    found = {}
    for name in ("long.mp4", "tall.mp4"):
        before = set(kept(gallery))
        browser.get(f"{BASE}overview/{films[name]}")
        (found[name],) = set(kept(gallery)) - before
    old = time.time() - 5000
    for file in found.values():
        os.utime(file, (old, old))
    browser.get(f"{BASE}overview/{films['long.mp4']}")  # Somebody looks at it again.
    both = sum(file.stat().st_size for file in found.values())
    monkeypatch.setitem(overviews.LIMITS, "500 MB", both + 1)
    gallery.context.settings.set("overview_space", "500 MB")
    assert browser.get(f"{BASE}overview/{films['short.mp4']}").status == 200
    left = kept(gallery)
    assert found["long.mp4"] in left and found["tall.mp4"] not in left
    assert sum(file.stat().st_size for file in left) <= both + 1


@needs_tools
def test_the_drive_keeps_its_last_gigabyte(browser: Browser, gallery: GalleryAddon, films: dict[str, int], monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    monkeypatch.setattr(overviews, "has_room", lambda folder, needed: False)
    assert browser.get(f"{BASE}overview/{films['long.mp4']}").status == 507
    assert browser.post(f"{BASE}overviews/make", {"id": films["long.mp4"]}).json == {
        "ok": True,
        "later": True,
    }
    assert kept(gallery) == []


@needs_tools
def test_all_of_them_in_the_background_can_be_paused(veil: Application, browser: Browser, gallery: GalleryAddon, films: dict[str, int], monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    real = gallery.overviews._get

    def get(media_id: int, **more: Any) -> Any:
        found = real(media_id, **more)
        if more.get("job") is not None and len(kept(gallery)) == 1:
            gallery.context.settings.set("overviews_ahead", False)  # Somebody pauses after the first one.
        return found

    monkeypatch.setattr(gallery.overviews, "_get", get)
    gallery.context.settings.set("overviews_ahead", True)
    finish(veil.jobs, gallery.overviews._job)
    assert len(kept(gallery)) == 1
    monkeypatch.undo()
    gallery.context.settings.set("overviews_ahead", True)
    finish(veil.jobs, gallery.overviews._job)
    wait_for(lambda: len(kept(gallery)) == 3)
    before = gallery.overviews._job
    gallery.overviews.go_on()
    assert gallery.overviews._job == before, "nothing is missing, so nothing begins"


@needs_tools
def test_the_background_steps_back_and_goes_on_later(veil: Application, gallery: GalleryAddon, films: dict[str, int], monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    asked = []

    def step_back(self: Any) -> bool:
        asked.append(1)
        return len(asked) == 2  # After the first video, a game starts for a moment.

    monkeypatch.setattr("veil.core.job.Job.has_to_step_back", step_back)
    gallery.context.settings.set("overviews_ahead", True)
    wait_for(lambda: len(kept(gallery)) == 3)
    assert len(asked) >= 4


def test_the_background_work_survives_a_restart(gallery: GalleryAddon, veil: Application) -> None:
    assert isinstance(veil.jobs, JobEngine) and gallery.job_handlers["overviews"].resume


# --- Another moment as the small picture ---


@needs_tools
def test_another_moment_becomes_the_small_picture(veil: Application, browser: Browser, gallery: GalleryAddon, films: dict[str, int], media: Path) -> None:  # fmt: skip
    number = films["long.mp4"]
    usual = listed(browser, veil)["long.mp4"]
    assert colour(browser.get(usual["thumb"]).body) == "red" and not usual["cover"]
    content = (media / "long.mp4").read_bytes()
    item = browser.post(f"{BASE}cover", {"id": number, "at": 45.123}).json["item"]
    assert item["cover"] and item["thumb"] != usual["thumb"], "browsers would show the old one otherwise"
    assert colour(browser.get(item["thumb"]).body) == "blue"
    assert browser.get(f"{BASE}overview/{number}").status == 200, "the moving preview still works"
    # Looking for files again, and another name, change nothing about it.
    finish(veil.jobs, browser.post(BASE + "scan", {}).json["job"]["id"])
    assert browser.post(BASE + "rename", {"id": number, "name": "another name"}).status == 200
    now = next(item for item in listed(browser, veil).values() if item["id"] == number)
    assert now["cover"] and colour(browser.get(now["thumb"]).body) == "blue"
    back = browser.post(f"{BASE}cover", {"id": number, "at": None}).json["item"]
    assert not back["cover"] and colour(browser.get(back["thumb"]).body) == "red"
    assert content in [file.read_bytes() for file in media.glob("*.mp4")], "the video stays as it is"


@needs_tools
@pytest.mark.parametrize("at", [-1, True, "3", float("nan"), [1]])
def test_a_moment_has_to_be_a_time(browser: Browser, films: dict[str, int], at: Any) -> None:
    assert browser.post(f"{BASE}cover", {"id": films["long.mp4"], "at": at}).status == 400


@needs_tools
def test_a_moment_behind_the_end_is_the_last_one(veil: Application, browser: Browser, gallery: GalleryAddon, films: dict[str, int]) -> None:  # fmt: skip
    reply = browser.post(f"{BASE}cover", {"id": films["long.mp4"], "at": 9999})
    assert reply.status == 200 and colour(browser.get(reply.json["item"]["thumb"]).body) == "blue"
    assert browser.get(listed(browser, veil)["long.mp4"]["thumb"]).status == 200
    pictures = [item["id"] for item in listed(browser, veil).values() if item["kind"] == "image"]
    assert browser.post(f"{BASE}cover", {"id": pictures[0], "at": 1}).status == 400
