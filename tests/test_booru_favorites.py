# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Boards: saved posts as files, small pictures from memory, and sites that want a rest."""

from __future__ import annotations

import json
import threading
import time
from email.utils import formatdate
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import pytest

from tests.files import picture
from tests.helpers import Answer, Browser, FakeWeb, Seen, finish
from tests.household import invite
from tests.test_booru_keys import BASE
from tests.test_keep import IMAGE, PNG, files, media  # noqa: F401 - a fixture
from veil.addons.booru import thumbs
from veil.addons.booru.polite import wanted_rest
from veil.app import Application
from veil.core import filing

THUMB = "https://img.gallery.example/gallery//thumbnails/105/"


def post(number: int = 7, name: str = "abc.png") -> dict[str, Any]:
    return {"id": f"p{number}", "url": IMAGE + name, "source": "gallery", "tags": ["sea", "sky"]}


def switch_on(browser: Browser, **more: bool) -> None:
    values = {"keep_favorites": True, **more}
    assert browser.post("/api/settings", {"addon": "booru", "values": values}).status == 200


def save(veil: Application, browser: Browser, *posts: dict[str, Any]) -> Any:
    reply = browser.post(BASE + "library/save", {"source": "gallery", "items": list(posts)})
    assert reply.status == 200, reply.body
    return finish(veil.jobs, reply.json["job"]["id"]) if "job" in reply.json else reply.json


def test_saved_posts_become_files_only_if_somebody_wants_that(
    veil: Application, browser: Browser, media: Path, web: FakeWeb  # noqa: F811
) -> None:  # fmt: skip
    web.pages["img.gallery.example"] = Answer(body=picture(1), headers=PNG)
    assert save(veil, browser, post())["added"] == 1
    assert files(media) == {}
    switch_on(browser, favorite_details=True)
    job = save(veil, browser, post(8, "b.png"))
    assert job.state == "succeeded" and job.result["saved"] == 1, job.error
    found = files(media)
    assert set(found) == {"Board Favorites/gallery/8 b.png", "Board Favorites/gallery/8 b.json"}
    about = json.loads(found["Board Favorites/gallery/8 b.json"])
    assert about["id"] == "8" and about["tags"] == ["sea", "sky"] and about["page"].endswith("id=8")


def test_a_post_is_stored_once_and_stays(
    veil: Application, browser: Browser, media: Path, web: FakeWeb  # noqa: F811
) -> None:  # fmt: skip
    web.pages["img.gallery.example"] = Answer(body=picture(1), headers=PNG)
    switch_on(browser)
    save(veil, browser, post())
    asked = len(web.requests)
    browser.post(BASE + "library/unsave", {"source": "gallery", "urls": [IMAGE + "abc.png"]})
    assert list(files(media)) == ["Board Favorites/gallery/7 abc.png"], "the file stays"
    browser.post(BASE + "sources/rename", {"id": "gallery", "name": "Other name"})
    job = save(veil, browser, post(7, "renamed.png"))
    assert (job.result["saved"], job.result["present"]) == (0, 1) and len(web.requests) == asked
    assert len(files(media)) == 1


def test_favorites_need_room_and_a_folder(
    veil: Application, browser: Browser, media: Path, web: FakeWeb, monkeypatch: pytest.MonkeyPatch  # noqa: F811
) -> None:  # fmt: skip
    web.pages["img.gallery.example"] = Answer(body=picture(1), headers=PNG)
    switch_on(browser)
    monkeypatch.setattr("veil.addons.booru.downloads.has_room", lambda folder: False)
    job = save(veil, browser, post())
    assert job.state == "failed" and "free space" in job.error and files(media) == {}
    assert filing.has_room(media)
    for name in ("../../etc", "no such folder"):
        assert browser.post(BASE + "favorites/folder", {"folder": name}).status == 400


def test_a_member_only_fills_folders_that_are_open(
    veil: Application, browser: Browser, media: Path, web: FakeWeb  # noqa: F811
) -> None:  # fmt: skip
    ben = invite(veil, browser, "Ben").browser
    state = ben.get(BASE + "favorites").json
    assert state["folder"] == "" and state["folders"] == []
    (own,) = browser.get(BASE + "favorites").json["folders"]
    assert ben.post(BASE + "favorites/folder", {"folder": own["id"]}).status == 400


def test_small_pictures_are_asked_for_once(veil: Application, browser: Browser, web: FakeWeb) -> None:
    started, wait = threading.Event(), threading.Event()

    def slow(seen: Seen) -> Answer:
        started.set()
        wait.wait(10)
        return Answer(body=picture(1), headers=PNG)

    web.pages["img.gallery.example"] = slow
    address = (
        f"{BASE}media?{urlencode({'source': 'gallery', 'url': THUMB + 'thumbnail_a.jpg', 'kind': 'thumb'})}"
    )
    bodies: list[bytes] = []
    readers = [threading.Thread(target=lambda: bodies.append(browser.get(address).body)) for _ in range(4)]
    for reader in readers:
        reader.start()
    assert started.wait(10)
    wait.set()
    for reader in readers:
        reader.join(10)
    assert bodies == [picture(1)] * 4 and len(web.requests) == 1
    assert browser.get(address).body == picture(1) and len(web.requests) == 1


def test_a_large_small_picture_is_passed_on_and_not_kept(
    veil: Application, browser: Browser, web: FakeWeb, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(thumbs, "LARGEST", 20)
    web.pages["img.gallery.example"] = Answer(body=picture(1), headers=PNG)
    address = (
        f"{BASE}media?{urlencode({'source': 'gallery', 'url': THUMB + 'thumbnail_a.jpg', 'kind': 'thumb'})}"
    )
    assert browser.get(address).body == picture(1) and browser.get(address).body == picture(1)
    assert len(web.requests) == 2


class Body:
    def __init__(self, data: bytes) -> None:
        self.media_type, self.url, self._data = "image/png", "https://a.example/a.png", data

    def read(self, count: int) -> bytes:
        part, self._data = self._data[:count], self._data[count:]
        return part

    def close(self) -> None:
        pass


def test_the_memory_has_a_limit_and_is_free_again_later() -> None:
    kept = thumbs.Thumbs(most=250, kept=0.3)
    asked: list[str] = []

    def load(name: str) -> Any:
        asked.append(name)
        return Body(b"x" * 100)

    for name in ("a", "b", "c", "a"):
        kept.get(name, lambda name=name: load(name))  # type: ignore[misc]
    assert asked == ["a", "b", "c", "a"], "the oldest one had to go"
    deadline = time.monotonic() + 10
    while kept._size and time.monotonic() < deadline:
        time.sleep(0.05)
    time.sleep(0.05)
    assert kept._size == 0 and kept._end is None, "and then nothing wakes up any more"


def test_a_site_that_wants_a_long_rest_is_left_alone(
    veil: Application, browser: Browser, web: FakeWeb
) -> None:
    web.pages["gallery.example"] = Answer(503, {"Retry-After": "600"}, b"")
    for tags in ("sea", "sky", "sun"):
        reply = browser.post(BASE + "search", {"source": "gallery", "tags": tags})
        assert reply.status >= 400
    assert "10 minutes" in reply.json["error"] and len(web.requests) == 1


def test_the_time_of_a_rest_is_read_in_both_ways() -> None:
    assert wanted_rest("120") == 120 and wanted_rest("") is None and wanted_rest("soon") is None
    found = wanted_rest(formatdate(time.time() + 60, usegmt=True))
    assert found is not None and 55 < found <= 61
    assert wanted_rest("-5") is None and wanted_rest("9" * 400) is None
