# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tags, stars, albums and filters of the Gallery, and facts about a file."""

from __future__ import annotations

import io
import os
import time
from pathlib import Path
from typing import Any

import pytest
from PIL import ExifTags, Image

from tests.files import picture
from tests.helpers import Browser, finish
from veil.addons.gallery import marks
from veil.addons.gallery.about import AboutGallery
from veil.addons.gallery.addon import GalleryAddon
from veil.addons.gallery.choice import Choice
from veil.core.job import Job

BASE = "/api/addons/gallery/"


@pytest.fixture
def media(gallery: GalleryAddon) -> Path:
    return gallery.context.folders("folders")[0]


@pytest.fixture
def ids(gallery: GalleryAddon, media: Path) -> dict[str, int]:
    for name, (width, height) in {"wide.png": (64, 20), "tall.png": (20, 64), "square.png": (40, 40)}.items():
        (media / name).write_bytes(picture(1, width, height))
    (media / "trip").mkdir()
    (media / "trip" / "film.mp4").write_bytes(b"film")
    (media / "trip" / "film.en.srt").write_text("no")
    return again(gallery)


def again(gallery: GalleryAddon) -> dict[str, int]:
    gallery.index.scan(lambda: None, lambda seen: None)
    items = gallery.index.describe(gallery.index.find())
    return {item["name"]: item["id"] for item in items if item}


def shown(browser: Browser, **choice: Any) -> list[str]:
    reply = browser.post(f"{BASE}browse", choice).json
    items = browser.get(f"{BASE}items?list={reply['list']}").json["items"]
    return sorted(item["name"] for item in items)


def test_tags_stars_and_albums(browser: Browser, ids: dict[str, int]) -> None:
    both = [ids["wide.png"], ids["film.mp4"]]
    reply = browser.post(f"{BASE}mark", {"ids": both, "add": ["  Summer  2024 ", "SEA"], "stars": 4}).json
    assert reply["tags"] == [{"tag": "sea", "count": 2}, {"tag": "summer 2024", "count": 2}]
    browser.post(f"{BASE}mark", {"ids": [ids["wide.png"]], "remove": ["sea"], "stars": 5})
    assert shown(browser, tags=["summer 2024"]) == ["film.mp4", "wide.png"]
    assert shown(browser, tags=["summer 2024", "sea"]) == ["film.mp4"]
    assert shown(browser, search="summer wide") == ["wide.png"], "the search also finds tags"
    assert shown(browser, stars=5) == ["wide.png"]
    album = browser.post(f"{BASE}albums/new", {"name": "Best of"}).json["id"]
    reply = browser.post(f"{BASE}mark", {"ids": [*both, both[0]], "album": album}).json
    assert [(item["name"], item["count"]) for item in reply["albums"]] == [("Best of", 2)]
    assert reply["albums"][0]["cover"].endswith(f"tile/{ids['wide.png']}")
    assert shown(browser, album=album) == ["film.mp4", "wide.png"]
    assert shown(browser, album=album, kind="video") == ["film.mp4"]
    browser.post(f"{BASE}mark", {"ids": [ids["film.mp4"]], "album": album, "inside": False})
    about = browser.get(f"{BASE}about/{ids['wide.png']}").json
    assert (about["tags"], about["albums"], about["item"]["stars"]) == (["summer 2024"], [album], 5)
    assert browser.post(f"{BASE}albums/new", {"name": "best OF"}).status == 400
    browser.post(f"{BASE}albums/change", {"id": album, "name": "Favourites"})
    reply = browser.post(f"{BASE}albums/change", {"id": album, "delete": True}).json
    assert reply["albums"] == [] and shown(browser, stars=5) == ["wide.png"]


def test_the_files_never_change(
    browser: Browser, gallery: GalleryAddon, media: Path, ids: dict[str, int]
) -> None:
    before = {
        path: (path.read_bytes(), path.stat().st_mtime_ns) for path in media.rglob("*") if path.is_file()
    }
    browser.post(f"{BASE}mark", {"ids": list(ids.values()), "add": ["x"], "stars": 1})
    finish(gallery.context._jobs, browser.post(f"{BASE}measure", {}).json["job"]["id"])
    assert before == {
        path: (path.read_bytes(), path.stat().st_mtime_ns) for path in media.rglob("*") if path.is_file()
    }


def test_marks_stay_while_a_drive_is_away(browser: Browser, gallery: GalleryAddon, media: Path, ids: dict[str, int]) -> None:  # fmt: skip
    browser.post(f"{BASE}mark", {"ids": [ids["wide.png"]], "add": ["x"], "stars": 3})
    hidden = media / "wide.png"
    data = hidden.read_bytes()
    hidden.unlink()
    assert "wide.png" not in again(gallery)
    hidden.write_bytes(data)
    again(gallery)
    assert shown(browser, tags=["x"], stars=3) == ["wide.png"]


@pytest.mark.parametrize(
    "data",
    [{"ids": []}, {"ids": ["1"]}, {"ids": [True]}, {"ids": 5}, {"ids": list(range(1001))}, {"stars": 6}, {"stars": "5"},
     {"stars": -1}, {"add": "tag"}, {"add": ["a,b"]}, {"add": ["a" * 51]}, {"add": ["a\u202eb"]}, {"add": [5]},
     {"add": [str(number) for number in range(51)]}, {"album": 99}],
)  # fmt: skip
def test_wrong_marks_are_refused(browser: Browser, ids: dict[str, int], data: dict[str, Any]) -> None:
    assert browser.post(f"{BASE}mark", {"ids": [ids["wide.png"]], **data}).status in {400, 404}
    assert browser.get(f"{BASE}about/{ids['wide.png']}").json["tags"] == []


def test_a_file_has_a_limit_of_tags(browser: Browser, ids: dict[str, int]) -> None:
    for start in (0, 25):
        tags = [f"tag {number}" for number in range(start, start + 25)]
        assert browser.post(f"{BASE}mark", {"ids": [ids["wide.png"]], "add": tags}).status == 200
    assert browser.post(f"{BASE}mark", {"ids": [ids["wide.png"]], "add": ["one more"]}).status == 400
    assert len(browser.get(f"{BASE}about/{ids['wide.png']}").json["tags"]) == marks.MAX_TAGS


def test_filters_for_size_date_and_folder(browser: Browser, gallery: GalleryAddon, media: Path, ids: dict[str, int]) -> None:  # fmt: skip
    first = browser.post(f"{BASE}browse", {"shape": "wide"}).json
    assert (first["count"], first["unread"]) in {(0, 3), (0, 4)}, (
        "sizes are only read when someone needs them"
    )
    assert browser.post(f"{BASE}browse", {}).json["unread"] == 0
    finish(gallery.context._jobs, browser.post(f"{BASE}measure", {}).json["job"]["id"])
    assert browser.post(f"{BASE}browse", {"shape": "wide"}).json["unread"] == 0
    for shape in ("wide", "tall", "square"):
        assert shown(browser, shape=shape) == [f"{shape}.png"]
    assert shown(browser, edge=60) == ["tall.png", "wide.png"]
    reply = browser.post(f"{BASE}browse", {"sort": "sharpest", "kind": "image"}).json
    items = browser.get(f"{BASE}items?list={reply['list']}").json["items"]
    assert items[0]["name"] == "square.png"
    now = int(time.time())
    os.utime(media / "tall.png", (now - 86400, now - 86400))
    again(gallery)
    finish(gallery.context._jobs, browser.post(f"{BASE}measure", {}).json["job"]["id"])
    assert len(shown(browser, since=now - 3600)) == 3 and shown(browser, until=now - 3600) == ["tall.png"]
    assert shown(browser, since=now - 90000, until=now - 80000) == ["tall.png"]
    assert len(shown(browser, since="1", until=-5)) == 4
    folder = browser.get(f"{BASE}library").json["folders"][0]
    assert folder["name"] == media.name and str(media) not in str(browser.get(f"{BASE}library").json)
    assert len(shown(browser, folder=folder["id"])) == 4 and shown(browser, folder=folder["id"] + 1) == []
    # A changed file is read again.
    (media / "wide.png").write_bytes(picture(2, 20, 90))
    again(gallery)
    assert browser.post(f"{BASE}browse", {"shape": "wide"}).json["unread"] == 1


def test_what_a_camera_wrote_is_shown_without_the_place(
    browser: Browser, gallery: GalleryAddon, media: Path
) -> None:
    exif = Image.Exif()
    exif[ExifTags.Base.Model] = "Camera <b>9</b>\x00\x1b"
    exif[ExifTags.Base.Orientation] = 6
    inner = exif.get_ifd(ExifTags.IFD.Exif)
    inner[ExifTags.Base.DateTimeOriginal] = "2024:07:01 12:00:00"
    inner[ExifTags.Base.FNumber] = 2.8
    exif.get_ifd(ExifTags.IFD.GPSInfo)[ExifTags.GPS.GPSLatitude] = (52.0, 31.0, 12.0)
    data = io.BytesIO()
    Image.new("RGB", (60, 40)).save(data, "JPEG", exif=exif.tobytes())
    (media / "photo.jpg").write_bytes(data.getvalue())
    (media / "broken.jpg").write_bytes(b"\xff\xd8\xff broken")
    ids = again(gallery)
    facts = browser.get(f"{BASE}about/{ids['photo.jpg']}").json["facts"]
    assert (facts["width"], facts["height"], facts["format"]) == (40, 60, "JPEG")
    assert (facts["camera"], facts["taken"], facts["aperture"]) == (
        "Camera <b>9</b>",
        "2024:07:01 12:00:00",
        2.8,
    )
    assert facts["place"] is True and "52" not in str(facts), "only that there is a place, not where"
    assert browser.get(f"{BASE}about/{ids['broken.jpg']}").json["facts"] == {}
    assert browser.get(f"{BASE}about/999999").status == 404 and browser.get(f"{BASE}about/x").status == 404


def test_subtitles_are_only_offered_to_videos(
    browser: Browser, gallery: GalleryAddon, ids: dict[str, int]
) -> None:
    assert "film.en.srt" not in ids and shown(browser, search="srt") == []
    (item,) = browser.get("/api/files?source=gallery&kinds=subtitle").json["items"]
    assert (item["name"], item["kind"]) == ("film.en.srt", "subtitle")
    number = item["ref"].partition(":")[2]
    for way in ("media", "download", "tile", "view"):
        assert browser.get(f"{BASE}{way}/{number}").status == 404


def test_fifty_thousand_files_stay_quick(
    browser: Browser, gallery: GalleryAddon, ids: dict[str, int]
) -> None:
    folder = next(iter(gallery.index.folders()))
    database = gallery.context.database
    with database.transaction():
        for number in range(50_000):
            relative = f"many/picture {number}.jpg"
            database.write(
                "INSERT INTO gallery_media (folder, relative, directory, sort_name, search, mime, size, modified, looked,"
                " width, height) VALUES (?, ?, 'many', ?, ?, 'image/jpeg', 5, ?, 1, ?, 1000)",
                folder, relative, relative, relative, number, number % 3000,
            )  # fmt: skip
            if number % 5 == 0:
                database.write(
                    "INSERT INTO gallery_tags (folder, relative, tag) VALUES (?, ?, ?)",
                    folder,
                    relative,
                    f"tag {number % 20}",
                )
                database.write("INSERT INTO gallery_stars VALUES (?, ?, ?)", folder, relative, number % 5 + 1)
    started = time.perf_counter()
    choices: tuple[dict[str, Any], ...] = ({}, {"tags": ["tag 0"]}, {"stars": 1, "sort": "best"}, {"search": "picture 4 tag"}, {"shape": "wide"},
               {"tags": ["tag 0"], "stars": 1, "shape": "tall", "since": 100, "sort": "sharpest"})  # fmt: skip
    counts = [len(gallery.index.find(Choice(**choice))) for choice in choices]
    assert counts[0] == 50_004 and all(counts)
    assert time.perf_counter() - started < 6, "six lists, also on a slow computer"


def test_a_model_finds_and_orders_pictures(gallery: GalleryAddon, ids: dict[str, int]) -> None:
    job = Job.__new__(Job)
    assert {tool.name for tool in AboutGallery.agent_tools()} == {
        "find",
        "albums",
        "add_tags",
        "create_album",
    }
    told = gallery.tool_add_tags(job, [ids["wide.png"], ids["tall.png"], 99_999], ["Sea"]).text
    assert told == "2 files have these tags now. 1 of the ids do not exist or were named twice."
    found = gallery.tool_find(job, "sea")
    assert (
        f"id {ids['wide.png']}: wide.png, image" in found and "tags: sea" in found and "square" not in found
    )
    assert "None of these" in gallery.tool_add_tags(job, [99_999], ["x"]).text
    assert "No album was made" in gallery.tool_create_album(job, "Nothing", [99_999]).text
    made = gallery.tool_create_album(job, "Trip", [ids["tall.png"]])
    assert (
        made.path and "Trip, 1 files" in gallery.tool_albums(job) and "Tags: sea" in gallery.tool_albums(job)
    )
    assert "tall.png" in gallery.tool_find(job, album=1) and "wide" not in gallery.tool_find(job, album=1)
    assert gallery.tool_find(job, "nowhere") == "No pictures or videos were found."
