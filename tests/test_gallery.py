# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The index of the Gallery and its previews."""

from __future__ import annotations

import io
import os
import struct
import sys
import time
import zlib
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from tests.files import picture
from tests.helpers import Browser, finish, wait_for
from veil.addons.gallery import disk as gallery_disk
from veil.addons.gallery import lists as gallery_lists
from veil.addons.gallery.addon import GalleryAddon
from veil.addons.gallery.choice import Choice
from veil.app import Application
from veil.core import workers
from veil.core.errors import Problem
from veil.core.job import CANCELLED, FAILED, SUCCEEDED
from veil.core.routes import Call
from veil.core.workers import WorkerCrash

BASE = "/api/addons/gallery/"


@pytest.fixture
def media(gallery: GalleryAddon) -> Path:
    return gallery.context.folders("folders")[0]


def add(folder: Path, name: str, data: bytes = b"x", age: float = 0) -> Path:
    path = folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    os.utime(path, (1_700_000_000 - age, 1_700_000_000 - age))
    return path


def scan(gallery: GalleryAddon) -> dict[str, int]:
    return gallery.index.scan(lambda: None, lambda seen: None)


def names(gallery: GalleryAddon, **query: Any) -> list[str]:
    ids = gallery.index.find(Choice(**query))
    return [item["name"] for item in gallery.index.describe(ids) if item]


# --- Index ---


def test_only_changes_are_written(gallery: GalleryAddon, media: Path) -> None:
    add(media, "a.jpg")
    add(media, "sub/deep/b.mp4")
    add(media, "notes.txt")
    add(media, ".hidden/c.jpg")
    assert scan(gallery) == {"files": 2, "changed": 2, "folders": 2}
    ids = set(gallery.index.find())
    assert scan(gallery) == {"files": 2, "changed": 0, "folders": 0}
    add(media, "a.jpg", b"longer")
    add(media, "sub/c.png")
    assert scan(gallery) == {"files": 3, "changed": 2, "folders": 0}
    assert ids < set(gallery.index.find()), "a file keeps its number"
    (media / "sub/deep/b.mp4").unlink()
    (media / "sub/deep").rmdir()
    assert scan(gallery) == {"files": 2, "changed": 1, "folders": 1}
    assert sorted(names(gallery)) == ["a.jpg", "c.png"]


def test_the_page_never_learns_real_paths(gallery: GalleryAddon, media: Path) -> None:
    add(media, "sub/a.jpg")
    scan(gallery)
    (item,) = gallery.index.describe(gallery.index.find())
    assert item is not None and item["place"] == "media/sub"
    assert str(media.parent) not in str(item)
    assert str(media.parent) not in str(gallery.context.settings.public())


def test_symbolic_links_cannot_leave_the_folder(gallery: GalleryAddon, media: Path) -> None:
    add(media.parent, "outside.jpg", b"outside")
    try:
        (media / "escape.jpg").symlink_to(media.parent / "outside.jpg")
        (media / "folder").symlink_to(media.parent, target_is_directory=True)
    except OSError:
        pytest.skip("this account cannot create symbolic links")
    assert scan(gallery)["files"] == 0
    # A file that is replaced by a link after it was found is refused as well.
    path = add(media, "a.jpg")
    scan(gallery)
    path.unlink()
    path.symlink_to(media.parent / "outside.jpg")
    (media_id,) = gallery.index.find()
    assert gallery.index.locate(media_id) is None


def test_files_can_be_sorted_searched_and_filtered(gallery: GalleryAddon, media: Path) -> None:
    add(media, "Trip/picture 10.jpg", b"1", age=10)
    add(media, "Trip/picture 9.jpg", b"333", age=30)
    add(media, "Trip/more/x.jpg", b"22", age=20)
    add(media, "Trip 2/film 100%.mp4", b"4444", age=5)
    scan(gallery)
    assert names(gallery) == ["film 100%.mp4", "picture 10.jpg", "x.jpg", "picture 9.jpg"]
    assert names(gallery, sort="oldest")[0] == "picture 9.jpg"
    assert names(gallery, sort="name") == ["film 100%.mp4", "picture 9.jpg", "picture 10.jpg", "x.jpg"]
    assert names(gallery, sort="largest")[0] == "film 100%.mp4"
    assert sorted(names(gallery, sort="random")) == sorted(names(gallery))
    assert names(gallery, kinds=["video"]) == ["film 100%.mp4"]
    assert names(gallery, search="PICTURE trip", sort="name") == ["picture 9.jpg", "picture 10.jpg"]
    assert names(gallery, search="100%") == ["film 100%.mp4"]
    assert names(gallery, search="' OR 1=1 --") == []
    folder = next(iter(gallery.index.folders()))
    assert sorted(names(gallery, folder=folder, inside="Trip")) == [
        "picture 10.jpg",
        "picture 9.jpg",
        "x.jpg",
    ]
    assert sorted(names(gallery, folder=folder, inside="Trip", deep=False)) == [
        "picture 10.jpg",
        "picture 9.jpg",
    ]


def test_several_folders_and_a_missing_drive(gallery: GalleryAddon, media: Path, tmp_path: Path) -> None:
    drive = tmp_path / "drive"
    add(media, "a.jpg")
    add(drive, "b.jpg")
    settings = gallery.context.settings
    settings.set("folders", [str(media), str(drive)])
    scan(gallery)
    assert sorted(names(gallery)) == ["a.jpg", "b.jpg"]
    gallery.change_saved(Call({"ids": list(gallery.index.find()), "saved": True}))

    drive.rename(tmp_path / "unplugged")
    assert names(gallery) == ["a.jpg"], "files of a missing drive are hidden"
    scan(gallery)
    settings.set("folders", [str(media), str(drive)])  # Other settings can still be saved.
    (tmp_path / "unplugged").rename(drive)
    assert sorted(names(gallery)) == ["a.jpg", "b.jpg"], "but they are not forgotten"

    settings.set("folders", [str(media)])
    assert gallery.index.count() == 1
    settings.set("folders", [str(media), str(drive)])
    scan(gallery)
    assert sorted(names(gallery, saved=True)) == ["a.jpg", "b.jpg"], "saved marks stay"
    with pytest.raises(Problem, match="already part of"):
        settings.set("folders", [str(tmp_path), str(media)])


def test_a_folder_that_cannot_be_read_keeps_its_files(gallery: GalleryAddon, media: Path) -> None:
    if sys.platform == "win32" or os.geteuid() == 0:
        pytest.skip("needs permissions that this account or system does not have")
    add(media, "private/a.jpg")
    scan(gallery)
    (media / "private").chmod(0)
    try:
        assert scan(gallery)["changed"] == 0
    finally:
        (media / "private").chmod(0o700)
    assert names(gallery) == ["a.jpg"]


def test_the_number_of_files_is_limited(
    gallery: GalleryAddon, media: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(gallery_disk, "MAX_FILES", 2)
    for number in range(3):
        add(media, f"{number}.jpg")
    with pytest.raises(Problem, match="up to 2 files"):
        scan(gallery)


# --- Requests ---


def open_gallery(browser: Browser, veil: Application, **query: Any) -> dict[str, Any]:
    """Browse, and wait until all files were found."""
    reply = browser.post(BASE + "browse", query).json
    if reply["scan"]:
        finish(veil.jobs, reply["scan"]["id"])
        reply = browser.post(BASE + "browse", query).json
    return dict(reply)


def test_a_page_reads_only_the_parts_it_shows(veil: Application, browser: Browser, media: Path) -> None:
    for number in range(250):
        add(media, f"{number}.jpg")
    reply = open_gallery(browser, veil, sort="name")
    assert (reply["count"], reply["scan"], reply["chosen"]) == (250, None, True)
    part = browser.get(f"{BASE}items?list={reply['list']}&from=200&limit=20").json["items"]
    assert [item["name"] for item in part] == [f"{number}.jpg" for number in range(200, 220)]
    assert len(browser.get(f"{BASE}items?list={reply['list']}&from=0&limit=9999").json["items"]) == 200
    stranger = Browser(browser.port)
    stranger.login()
    assert stranger.get(f"{BASE}items?list={reply['list']}").status == 409, "lists belong to one browser"
    for _ in range(gallery_lists.MAX_LISTS):
        browser.post(BASE + "browse", {})
    assert browser.get(f"{BASE}items?list={reply['list']}").json["code"] == "list_gone"


def test_without_a_folder_nothing_is_searched(
    veil: Application, browser: Browser, gallery: GalleryAddon
) -> None:
    gallery.context.settings.set("folders", [])
    reply = browser.post(BASE + "browse", {}).json
    assert (reply["count"], reply["chosen"], reply["scan"]) == (0, False, None)
    assert browser.post(BASE + "scan", {}).status == 400
    assert veil.jobs.all() == []


def test_files_that_disappeared_leave_a_gap(
    veil: Application, browser: Browser, gallery: GalleryAddon, media: Path
) -> None:
    add(media, "a.jpg")
    path = add(media, "b.jpg")
    reply = open_gallery(browser, veil, sort="name")
    path.unlink()
    scan(gallery)
    items = browser.get(f"{BASE}items?list={reply['list']}").json["items"]
    assert items[0]["name"] == "a.jpg" and items[1] is None


def test_a_search_for_files_can_be_cancelled(
    veil: Application, gallery: GalleryAddon, media: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    add(media, "a.jpg")

    def endless(check: Callable[[], None], progress: Callable[[int], None], **more: Any) -> dict[str, int]:
        while True:
            check()
            time.sleep(0.01)

    monkeypatch.setattr(gallery.index, "scan", endless)
    job = gallery.start_scan()
    assert gallery.start_scan()["id"] == job["id"], "there is only one search at a time"
    veil.jobs.cancel(job["id"])
    assert finish(veil.jobs, job["id"]).state == CANCELLED


# --- Previews ---


def test_a_search_that_had_to_wait_does_not_block_later_ones(
    gallery: GalleryAddon, media: Path, veil: Application, monkeypatch: pytest.MonkeyPatch
) -> None:
    add(media, "a.jpg")
    real = gallery.index.scan

    def slow(*args: Any, **more: Any) -> dict[str, int]:
        time.sleep(0.2)
        return real(*args, **more)

    monkeypatch.setattr(gallery.index, "scan", slow)
    for _ in range(4):
        gallery.context.submit("scan", {}, title="Something else")
    waiting = gallery.start_scan()
    assert waiting["state"] == "queued"
    assert finish(veil.jobs, waiting["id"]).state == SUCCEEDED
    assert gallery.start_scan()["id"] != waiting["id"]


def heic(width: int = 400, height: int = 300) -> bytes:
    heif = pytest.importorskip("pillow_heif")
    data = io.BytesIO()
    heif.from_pillow(Image.new("RGB", (width, height), (200, 30, 30))).save(data, quality=50)
    return data.getvalue()


def huge_png(width: int, height: int) -> bytes:
    """A few bytes that claim to be an enormous picture."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(b"\0" * 1000))
        + chunk(b"IEND", b"")
    )


def preview(browser: Browser, name: str, kind: str = "thumb") -> Any:
    """Return the answer for the picture of a file."""
    listing = browser.post(BASE + "browse", {"search": name}).json["list"]
    (item,) = browser.get(f"{BASE}items?list={listing}").json["items"]
    return browser.get(item[kind]) if item[kind] else None


def test_a_picture_that_is_repaired_meanwhile_is_not_forgotten(
    veil: Application, browser: Browser, gallery: GalleryAddon, media: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """While Veil still tries to read the broken file, somebody puts a good one in its place."""
    # Otherwise Veil may read the file before the test does.
    off = browser.post("/api/settings", {"addon": "gallery", "values": {"previews": False}})
    assert off.status == 200, off.body
    add(media, "bad.png", b"not a picture")
    open_gallery(browser, veil)
    read = gallery.previews.get

    def slow(*args: Any, **more: Any) -> Any:
        found = read(*args, **more)
        monkeypatch.setattr(gallery.previews, "get", read)
        add(media, "bad.png", picture(3))
        scan(gallery)
        return found

    monkeypatch.setattr(gallery.previews, "get", slow)
    assert preview(browser, "bad").status == 404
    assert preview(browser, "bad").status == 200


def test_previews_are_small_turned_and_kept(veil: Application, browser: Browser, media: Path) -> None:
    turned = Image.Exif()
    turned[0x0112] = 6
    photo = io.BytesIO()
    Image.effect_noise((1600, 1200), 50).convert("RGB").save(photo, "JPEG", exif=turned)
    add(media, "photo.jpg", photo.getvalue())
    add(media, "phone.heic", heic())
    add(media, "tiny.png", picture(1))
    open_gallery(browser, veil)
    reply = preview(browser, "photo")
    assert reply.headers["Content-Type"] == "image/webp"
    assert "immutable" in reply.headers["Cache-Control"]
    assert len(reply.body) < 100_000
    image = Image.open(io.BytesIO(reply.body))
    assert image.size == (320, 427), "the short side has the size of a tile, and the photo stands upright"
    assert not image.getexif()
    assert preview(browser, "photo").body == reply.body
    assert Image.open(io.BytesIO(preview(browser, "tiny").body)).size == (48, 36), "nothing is enlarged"
    # Browsers cannot show HEIC, so they receive another format. The download is the original.
    shown = preview(browser, "phone", "url")
    assert shown.headers["Content-Type"] == "image/webp"
    assert Image.open(io.BytesIO(shown.body)).size == (400, 300)
    assert preview(browser, "phone", "download_url").body == (media / "phone.heic").read_bytes()


@pytest.mark.parametrize("data", [b"not a picture", b"", huge_png(60_000, 60_000), b"<svg onload='x()'/>"])
def test_broken_and_hostile_pictures_only_lose_their_preview(
    veil: Application, browser: Browser, gallery: GalleryAddon, media: Path, data: bytes
) -> None:
    add(media, "bad.png", data)
    add(media, "good.png", picture(2))
    open_gallery(browser, veil)
    assert preview(browser, "bad").status == 404
    assert preview(browser, "bad") is None, "it is not tried again"
    assert preview(browser, "good").status == 200
    add(media, "bad.png", picture(3))
    scan(gallery)
    assert preview(browser, "bad").status == 200, "until the file changes"


def test_a_crashing_or_endless_helper_is_replaced(tmp_path: Path) -> None:
    script = tmp_path / "helper.py"
    script.write_text(
        "import json, os, sys, time\n"
        "for line in sys.stdin.buffer:\n"
        "    task = json.loads(line)\n"
        "    if task['do'] == 'crash': os.abort()\n"
        "    if task['do'] == 'wait': time.sleep(60)\n"
        "    data = os.environ.get('VEIL_TEST_SECRET', 'none').encode() * task.get('times', 1)\n"
        "    sys.stdout.buffer.write(len(data).to_bytes(4, 'big') + data); sys.stdout.buffer.flush()\n"
    )
    pool = workers.WorkerPool(script, parallel=1, memory=1024**3)
    os.environ["VEIL_TEST_SECRET"] = "secret"
    try:
        assert pool.ask({"do": "work"}, timeout=20, limit=10) == b"none", "variables stay hidden"
        for task, limit in (({"do": "crash"}, 10), ({"do": "work", "times": 100}, 10)):
            with pytest.raises(WorkerCrash):
                pool.ask(task, timeout=20, limit=limit)
        started = time.monotonic()
        with pytest.raises(WorkerCrash):
            pool.ask({"do": "wait"}, timeout=0.5, limit=10)
        assert time.monotonic() - started < 10
        assert pool.ask({"do": "work"}, timeout=20, limit=10) == b"none"
    finally:
        del os.environ["VEIL_TEST_SECRET"]
        pool.close()
    with pytest.raises(Problem):
        pool.ask({"do": "work"}, timeout=20, limit=10)


def test_helpers_end_when_nobody_needs_them(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(workers, "IDLE_SECONDS", 0.05)
    script = tmp_path / "helper.py"
    script.write_text(
        "import sys\nfor line in sys.stdin.buffer:\n    sys.stdout.buffer.write(bytes(4)); sys.stdout.flush()\n"
    )
    pool = workers.WorkerPool(script, parallel=2, memory=1024**3)
    pool.ask({}, timeout=20, limit=0)
    wait_for(lambda: not pool._free)
    pool.close()


def test_the_cache_has_a_limit(gallery: GalleryAddon, media: Path) -> None:
    for number in range(10):
        gallery.previews.get(add(media, f"{number}.png", picture(number)), str(number), tile=True)
    folder = gallery.context.cache / "previews"
    size = sum(file.stat().st_size for file in folder.glob("*/*"))
    gallery.previews.cache.clean(size // 2)
    left = list(folder.glob("*/*"))
    assert 0 < len(left) < 6
    assert not list(folder.glob("*/*.tmp"))


def test_all_previews_can_be_prepared(
    veil: Application, browser: Browser, gallery: GalleryAddon, media: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(type(gallery.films), "ready", False)
    for number in range(5):
        add(media, f"{number}.png", picture(number))
    add(media, "bad.jpg")
    add(media, "film.mp4")
    scan(gallery)
    job = browser.post(BASE + "prepare", {}).json["job"]
    done = finish(veil.jobs, job["id"])
    assert (done.state, done.done, done.total) == (SUCCEEDED, 6, 6)
    assert len(list((gallery.context.cache / "previews").glob("*/*.webp"))) == 5


def test_a_folder_with_too_many_files_is_explained(
    veil: Application, gallery: GalleryAddon, media: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(gallery_disk, "MAX_FILES", 0)
    add(media, "a.jpg")
    job = finish(veil.jobs, gallery.start_scan()["id"])
    assert job.state == FAILED and "Choose smaller folders" in job.error


def test_a_search_for_files_that_had_to_wait_does_not_block_later_ones(
    veil: Application, gallery: GalleryAddon, media: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("veil.core.jobs.MAX_RUNNING_JOBS", 0)
    first = gallery.start_scan()["id"]
    assert gallery.start_scan()["id"] == first  # It is still waiting.
    monkeypatch.setattr("veil.core.jobs.MAX_RUNNING_JOBS", 6)
    veil.jobs.start_waiting()
    finish(veil.jobs, first)
    assert gallery.start_scan()["id"] != first


def test_other_addons_see_files_that_were_just_added(gallery: GalleryAddon, media: Path) -> None:
    add(media, "new.png")
    assert gallery.find_files("", ["image"], 0, 10).total == 1
