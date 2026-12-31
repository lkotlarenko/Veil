# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Moving pictures in the Gallery: which files move is found out once, and previews stay small."""

# ruff: noqa: F811 - fixtures
from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from tests.animations import gif, gif_frame, moving, pictures_in, webp, webp_frame
from tests.files import picture
from tests.helpers import Answer, Browser, FakeWeb, finish
from tests.test_gallery import BASE, add, media, open_gallery, scan  # noqa: F401 - fixture
from tests.tools import film, needs_tools, use_tools
from veil.addons.gallery import motion
from veil.addons.gallery.addon import GalleryAddon
from veil.addons.gallery.motion import excerpt
from veil.app import Application
from veil.core.job import CANCELLED, SUCCEEDED
from veil.core.media.animated import AnimatedPictures
from veil.core.media.ffmpeg import FFmpeg
from veil.core.media.frame_plan import FramePlan, Step


def items(browser: Browser, veil: Application, **query: Any) -> dict[str, dict[str, Any]]:
    listing = open_gallery(browser, veil, **query)["list"]
    return {item["name"]: item for item in browser.get(f"{BASE}items?list={listing}").json["items"] if item}


def look(browser: Browser, *ids: Any) -> Any:
    return browser.post(BASE + "motion", {"ids": list(ids)})


def fill(folder: Path) -> None:
    add(folder, "party.gif", moving("GIF"))
    add(folder, "party.webp", moving("WEBP"))
    add(folder, "inside/party.png", moving("PNG"))
    add(folder, "still.gif", gif(1, 1, [gif_frame()]))
    add(folder, "still.png", picture(50, 80, 40))
    add(folder, "broken.gif", b"GIF89a and nothing else")


def test_files_are_looked_at_once_when_they_are_seen(veil: Application, browser: Browser, gallery: GalleryAddon, media: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    fill(media)
    add(media, "film.mp4")
    asked: list[str] = []
    real = AnimatedPictures.moves
    monkeypatch.setattr(AnimatedPictures, "moves", lambda self, path, name: asked.append(name) or real(self, path, name))  # type: ignore[func-returns-value]  # fmt: skip
    before = items(browser, veil)
    assert not asked, "a list never waits for this"
    assert before["party.gif"]["motion"] is None and before["film.mp4"]["motion"] == ""
    ids = {name: item["id"] for name, item in before.items()}
    found = look(browser, *ids.values()).json["motion"]
    assert {name: found[str(number)] for name, number in ids.items()} == {
        "party.gif": "GIF", "party.webp": "WebP", "party.png": "APNG",
        "still.gif": "", "still.png": "", "broken.gif": "", "film.mp4": "",
    }  # fmt: skip
    assert len(asked) == 6
    look(browser, *ids.values())
    assert len(asked) == 6, "no one has to look a second time"
    now = items(browser, veil)["party.gif"]
    assert now["motion"] == "GIF" and now["moving"].startswith(f"{BASE}moving/{now['id']}?")


def test_only_moving_pictures(
    veil: Application, browser: Browser, gallery: GalleryAddon, media: Path
) -> None:
    fill(media)
    first = open_gallery(browser, veil, kind="moving")
    assert (first["count"], first["unlooked"]) == (0, 6)
    job = finish(veil.jobs, browser.post(BASE + "motion/all", {}).json["job"]["id"])
    assert job.state == SUCCEEDED
    now = browser.post(BASE + "browse", {"kind": "moving"}).json
    assert (now["count"], now["unlooked"]) == (3, 0) and now["version"] != first["version"]
    # The cards of folders count and show the same.
    root = browser.get(BASE + "library").json["folders"][0]["place"]
    (card,) = browser.get(f"{BASE}folders?place={root}&kind=moving&covers=1").json["folders"]
    assert (card["name"], card["count"], len(card["covers"])) == ("inside", 1, 1)
    # A file that changes is looked at again.
    add(media, "party.gif", gif(1, 1, [gif_frame()]), age=-5)
    scan(gallery)
    assert open_gallery(browser, veil, kind="moving")["unlooked"] == 1


def test_looking_at_all_files_can_be_stopped(veil: Application, browser: Browser, gallery: GalleryAddon, media: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    fill(media)
    scan(gallery)
    monkeypatch.setattr(motion, "STORED_AT_ONCE", 1)
    seen: list[int] = []
    started = threading.Event()

    def of(media_id: int) -> None:
        started.wait(10)
        seen.append(media_id)
        if len(seen) == 2:
            veil.jobs.cancel(number)

    monkeypatch.setattr(gallery.motion, "of", of)
    number = browser.post(BASE + "motion/all", {}).json["job"]["id"]
    started.set()
    assert finish(veil.jobs, number).state == CANCELLED
    assert len(seen) == 2


def test_a_preview_moves_and_is_small(veil: Application, browser: Browser, media: Path) -> None:
    frames = [Image.new("RGBA", (900, 600), (shade, 40, 90, 255)) for shade in range(0, 250, 10)]
    original = add(media, "large.gif", moving("GIF", frames, [100] * len(frames)))
    before = original.read_bytes()
    item = items(browser, veil)["large.gif"]
    look(browser, item["id"])
    address = items(browser, veil)["large.gif"]["moving"]
    reply = browser.get(address)
    assert (reply.status, reply.headers["Content-Type"]) == (200, "image/webp")
    made, times = pictures_in(reply.body)
    assert made[0].size == (480, 320) and len(made) == 25 and sum(times) == 2500
    assert browser.get(address).body == reply.body
    assert original.read_bytes() == before
    assert not list(veil.folders.cache.rglob("new-*"))


def test_a_preview_has_few_frames_and_ends() -> None:
    quick = excerpt(FramePlan(tuple(Step(0, at, 20) for at in range(3000)), 3))
    assert quick.plays == 0 and len(quick.steps) <= 90
    assert all(step.delay >= motion.SHORTEST for step in quick.steps)
    slow = excerpt(FramePlan(tuple(Step(0, at, 4000) for at in range(10)), 0))
    assert len(slow.steps) == 1


def test_links_to_the_web_are_never_opened(veil: Application, browser: Browser, media: Path, web: FakeWeb) -> None:  # fmt: skip
    web.pages["pictures.example"] = lambda seen: Answer(headers={"Content-Type": "image/gif"}, body=moving("GIF"))  # fmt: skip
    reply = browser.post(f"{BASE}links/add", {"address": "https://pictures.example/party.gif"})
    look(browser, reply.json["id"])
    (row,) = veil.database.read("SELECT moving FROM gallery_media WHERE id = ?", reply.json["id"])
    assert row["moving"] == 0, "no one knows, so no one says that it stands still"


@pytest.mark.parametrize("ids", [None, [], "1", ["1"], [True], [1.5], [None], list(range(51))])
def test_wrong_questions_are_refused(browser: Browser, media: Path, ids: Any) -> None:
    assert browser.post(BASE + "motion", {"ids": ids}).status == 400


def test_other_files_are_neither_opened_nor_named(veil: Application, browser: Browser, media: Path, tmp_path: Path) -> None:  # fmt: skip
    secret = tmp_path / "secret.gif"
    secret.write_bytes(moving("GIF"))
    try:
        (media / "way.gif").symlink_to(secret)
    except OSError:
        pytest.skip("no links here")
    add(media, "still.png", picture(50, 80, 40))
    found = items(browser, veil)
    assert "way.gif" not in found
    assert look(browser, 999, -1, 0).json["motion"] == {}
    for number in (999, 0, "..%2Fsecret.gif", "x", found["still.png"]["id"]):
        assert browser.get(f"{BASE}moving/{number}").status == 404


@pytest.mark.parametrize("data", [
    gif(65535, 65535, [gif_frame(delay=5)] * 3), gif(4000, 4000, [gif_frame()] * 4000), webp(16000, 16000, [webp_frame(0, 0, 16000, 16000)] * 3),
], ids=["wide", "long", "webp"])  # fmt: skip
def test_a_bomb_is_only_a_still_picture(
    veil: Application, browser: Browser, media: Path, data: bytes
) -> None:
    name = "bomb.webp" if data[:4] == b"RIFF" else "bomb.gif"
    add(media, name, data)
    item = items(browser, veil)[name]
    assert look(browser, item["id"]).json["motion"] == {str(item["id"]): ""}
    assert browser.get(f"{BASE}moving/{item['id']}").status == 404


def test_details_tell_how_long_it_moves(veil: Application, browser: Browser, media: Path) -> None:
    add(media, "party.gif", moving("GIF", [Image.new("RGBA", (20, 20), (one, 0, 0, 255)) for one in (0, 99, 200)], [400] * 3))  # fmt: skip
    item = items(browser, veil)["party.gif"]
    facts = browser.get(f"{BASE}about/{item['id']}").json["facts"]
    assert (facts["frames"], facts["milliseconds"]) == (3, 1200)


@needs_tools
def test_videos_tell_how_long_they_are(
    veil: Application, browser: Browser, gallery: GalleryAddon, media: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_tools(veil)
    film(media / "talk.mp4", "-c:v", "libx264", "-pix_fmt", "yuv420p")
    add(media, "broken.mp4")
    before = items(browser, veil)
    assert before["talk.mp4"]["seconds"] is None, "a list never waits for this"
    ids = {name: item["id"] for name, item in before.items()}
    found = look(browser, *ids.values()).json["seconds"]
    assert found[str(ids["talk.mp4"])] == pytest.approx(2, abs=0.2) and found[str(ids["broken.mp4"])] == 0
    monkeypatch.setattr(FFmpeg, "look_at", None)
    look(browser, *ids.values())  # Nobody has to look a second time.
    assert items(browser, veil)["talk.mp4"]["seconds"] == found[str(ids["talk.mp4"])]


@needs_tools
def test_one_request_never_waits_for_many_videos(
    veil: Application, browser: Browser, gallery: GalleryAddon, media: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_tools(veil)
    for name in ("a.mp4", "b.mp4"):
        add(media, name)
    ids = [items(browser, veil)[name]["id"] for name in ("a.mp4", "b.mp4")]
    monkeypatch.setattr(motion, "PATIENCE", -1.0)
    assert set(look(browser, *ids).json["seconds"].values()) == {None}, "the page asks again"
