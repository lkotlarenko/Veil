# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The order of the Gallery by length, resolution, size and day, and the filters for descriptions and subtitles."""

from __future__ import annotations

import io
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from PIL import ExifTags, Image

from tests.files import picture
from tests.helpers import Browser, finish
from tests.tools import film, needs_tools, use_tools
from veil.addons.gallery.addon import GalleryAddon
from veil.addons.gallery.library import moment
from veil.app import Application
from veil.core.subtitles import Cue
from veil.core.transcription import Transcript

BASE = "/api/addons/gallery/"


@pytest.fixture
def media(gallery: GalleryAddon) -> Path:
    folder = gallery.context.folders("folders")[0]
    for item in folder.iterdir():
        item.unlink()
    return folder


def names(browser: Browser, gallery: GalleryAddon, **choice: Any) -> list[str]:
    """What the page shows in the end: it lets Veil read the files first if it says that something is missing."""
    gallery.index.scan(lambda: None, lambda seen: None)
    reply = browser.post(f"{BASE}browse", choice).json
    if reply["unread"]:
        finish(
            gallery.context._jobs, browser.post(f"{BASE}measure", {"what": reply["needs"]}).json["job"]["id"]
        )
        reply = browser.post(f"{BASE}browse", choice).json
    assert reply["unread"] == 0
    return [item["name"] for item in browser.get(f"{BASE}items?list={reply['list']}").json["items"]]


def photo(path: Path, taken: str) -> None:
    exif = Image.Exif()
    exif.get_ifd(ExifTags.IFD.Exif)[ExifTags.Base.DateTimeOriginal] = taken
    data = io.BytesIO()
    Image.new("RGB", (60, 40)).save(data, "JPEG", exif=exif.tobytes())
    path.write_bytes(data.getvalue())


def test_the_day_a_picture_was_taken_is_not_the_day_it_was_copied(browser: Browser, gallery: GalleryAddon, media: Path) -> None:  # fmt: skip
    photo(media / "summer.jpg", "2019:07:01 12:00:00")
    photo(media / "winter.jpg", "2022:12:24 18:00:00")
    photo(media / "clock not set.jpg", "0000:00:00 00:00:00")
    for name, day in (("summer.jpg", 2025), ("winter.jpg", 2024), ("clock not set.jpg", 2021)):
        when = datetime(day, 1, 1).timestamp()
        os.utime(media / name, (when, when))
    assert names(browser, gallery) == ["summer.jpg", "winter.jpg", "clock not set.jpg"]
    assert names(browser, gallery, sort="taken") == ["winter.jpg", "clock not set.jpg", "summer.jpg"]
    assert names(browser, gallery, sort="taken-old") == ["summer.jpg", "clock not set.jpg", "winter.jpg"]
    # A picture with another content is read again.
    photo(media / "summer.jpg", "2023:07:01 12:00:00")
    assert names(browser, gallery, sort="taken")[0] == "summer.jpg"


def test_size_and_resolution_go_both_ways(browser: Browser, gallery: GalleryAddon, media: Path) -> None:
    for name, (width, height) in {
        "small.png": (10, 10),
        "medium.png": (40, 40),
        "large.png": (90, 90),
    }.items():
        (media / name).write_bytes(picture(1, width, height))
    (media / "broken.png").write_bytes(b"\x89PNG broken" + b"x" * 90_000)
    assert names(browser, gallery, sort="sharpest") == ["large.png", "medium.png", "small.png", "broken.png"]
    assert names(browser, gallery, sort="coarsest") == ["small.png", "medium.png", "large.png", "broken.png"]
    assert names(browser, gallery, sort="largest")[0] == "broken.png"
    assert names(browser, gallery, sort="smallest")[-1] == "broken.png"


@needs_tools
def test_videos_in_the_order_of_their_length_and_pictures_after_them(veil: Application, browser: Browser, gallery: GalleryAddon, media: Path) -> None:  # fmt: skip
    use_tools(veil)
    for number in (3, 1, 2):
        film(media / f"{number} seconds.mp4", seconds=number, size="64x48", sound=False)
    film(
        media / "camera.mp4",
        "-metadata",
        "creation_time=2018-05-01T10:00:00Z",
        seconds=4,
        size="64x48",
        sound=False,
    )
    (media / "picture.png").write_bytes(picture(1))
    (media / "broken.mp4").write_bytes(b"no film")
    timed = ["camera.mp4", "3 seconds.mp4", "2 seconds.mp4", "1 seconds.mp4"]
    longest, shortest = names(browser, gallery, sort="longest"), names(browser, gallery, sort="shortest")
    assert longest[:4] == timed and shortest[:4] == timed[::-1]
    assert set(longest[4:]) == set(shortest[4:]) == {"picture.png", "broken.mp4"}
    assert names(browser, gallery, sort="taken", kind="video")[-1] == "camera.mp4"


def test_without_the_programs_the_order_still_works(
    browser: Browser, gallery: GalleryAddon, media: Path
) -> None:
    (media / "film.mp4").write_bytes(b"film")
    (media / "picture.png").write_bytes(picture(1))
    assert set(names(browser, gallery, sort="longest")) == {"film.mp4", "picture.png"}
    assert browser.post(f"{BASE}measure", {"what": "secrets"}).status == 400


def test_only_what_has_words(browser: Browser, gallery: GalleryAddon, media: Path) -> None:
    for name in ("one.mp4", "two.mp4", "two and a half.mp4", "three.mp4"):
        (media / name).write_bytes(name.encode())
    (media / "two.en.srt").write_text("1\n")
    (media / "described.png").write_bytes(picture(1))
    (media / "plain.png").write_bytes(picture(2))
    assert names(browser, gallery, captions=True) == []
    texts = gallery.context.captions.store
    ids = {item["name"]: str(item["id"]) for item in gallery.index.describe(gallery.index.find()) if item}
    for name in ("described.png", "three.mp4"):
        texts.remember("gallery", ids[name], name, "")
    texts.write("described.png", "plain", "en", "A lighthouse.", "test")
    texts.spoken.write("three.mp4", Transcript((Cue(0, 900, "Hello."),), "en"), "test")
    assert names(browser, gallery, captions=True) == ["described.png"]
    assert sorted(names(browser, gallery, subtitles=True)) == ["three.mp4", "two.mp4"]
    assert names(browser, gallery, captions=True, subtitles=True) == []
    assert len(names(browser, gallery, captions="yes")) == 6, "only a real yes counts"


@pytest.mark.parametrize("text", [None, 5, "", "yesterday", "2024", "0000:00:00 00:00:00", "2024:13:01 00:00:00", "1904-01-01T00:00:00Z", "9999:12:31 23:59:59", "2024:02:30 12:00:00", "x" * 5000])  # fmt: skip
def test_a_day_that_says_nothing_is_none(text: object) -> None:
    assert moment(text) == 0


def test_cameras_mean_their_own_clock_and_films_the_one_of_the_world() -> None:
    assert moment("2024:07:31 18:05:00") == datetime(2024, 7, 31, 18, 5).timestamp()
    assert moment("2024-07-31T18:05:00.000000Z") == datetime(2024, 7, 31, 18, 5, tzinfo=UTC).timestamp()
