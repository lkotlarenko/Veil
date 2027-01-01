# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The history of the Media Downloader: finding, loading again, forgetting, and that everybody has their own."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlencode

import pytest

from tests.helpers import Answer, Browser, delete
from tests.household import invite
from tests.test_downloader import Loader, clip, loader, page  # noqa: F401
from tests.tools import needs_tools
from veil.addons.downloader import history
from veil.core.job import FAILED, SUCCEEDED

BASE = "/api/addons/downloader"


def past(browser: Browser, **query: str) -> Any:
    return browser.get(f"{BASE}/history?{urlencode(query)}").json


@needs_tools
def test_a_video_is_found_again_and_loaded_once_more(loader: Loader, clip: bytes) -> None:  # noqa: F811
    loader.site("/film.mp4", clip, "video/mp4")
    url = loader.site("/a", page("A film"))
    assert loader.save(url, title="A film").state == SUCCEEDED
    (entry,) = past(loader.browser)["items"]
    assert (entry["title"], entry["site"], entry["state"], entry["url"]) == (
        "A film",
        "videos.example",
        "done",
        url,
    )
    assert entry["file"] and entry["place"] and entry["size"] > 0 and "work" not in entry
    reply = loader.browser.get(f"{BASE}/saved/{entry['file']}")
    assert reply.status == 200 and "attachment" in reply.headers["Content-Disposition"]
    (file,) = loader.files()
    delete(file)
    (entry,) = past(loader.browser)["items"]
    assert entry["file"] is None and entry["kept"]
    job = loader.again(entry["id"])
    assert job.state == SUCCEEDED and [path.name for path in loader.files()] == [file.name]
    assert past(loader.browser)["total"] == 2


@needs_tools
def test_what_did_not_work_is_there_too_and_everything_can_be_forgotten(loader: Loader, clip: bytes) -> None:  # noqa: F811
    loader.site("/film.mp4", clip, "video/mp4")
    assert loader.save(loader.site("/a", page("A film")), title="A film").state == SUCCEEDED
    loader.web.pages["videos.example/b"] = Answer(404, {}, b"")
    assert loader.save("http://videos.example/b", title="Nothing here").state == FAILED
    bad, good = past(loader.browser)["items"]
    assert bad["state"] == "failed" and bad["note"] and bad["file"] is None
    assert [one["id"] for one in past(loader.browser, shown="done")["items"]] == [good["id"]]
    assert [one["id"] for one in past(loader.browser, words="NOTHING")["items"]] == [bad["id"]]
    assert past(loader.browser, words="nowhere") == {"ok": True, "items": [], "total": 0, "any": True}
    loader.browser.post(f"{BASE}/history/remove", {"id": bad["id"]})
    assert past(loader.browser)["total"] == 1
    assert loader.browser.post(f"{BASE}/history/remove", {"all": True}).json["any"] is False
    assert past(loader.browser)["items"] == [] and len(loader.files()) == 1, "the files stay"
    assert loader.browser.post(f"{BASE}/history/again", {"id": good["id"]}).status == 404


@needs_tools
def test_nothing_is_remembered_if_somebody_does_not_want_that(loader: Loader, clip: bytes) -> None:  # noqa: F811
    loader.veil.addons.addons["downloader"].context.settings.set("history", False)
    loader.site("/film.mp4", clip, "video/mp4")
    assert loader.save(loader.site("/a", page("A film"))).state == SUCCEEDED
    assert past(loader.browser)["any"] is False


@needs_tools
def test_an_old_entry_is_checked_like_a_new_one(loader: Loader, clip: bytes) -> None:  # noqa: F811
    loader.site("/film.mp4", clip, "video/mp4")
    assert loader.save(loader.site("/a", page("A film"))).state == SUCCEEDED
    (entry,) = past(loader.browser)["items"]
    settings = loader.veil.addons.addons["downloader"].context.settings
    settings.set("enabled", False)
    assert loader.browser.post(f"{BASE}/history/again", {"id": entry["id"]}).status == 403
    settings.set("enabled", True)
    loader.web.addresses["videos.example"] = [["10.0.0.7"]]
    before = len(loader.veil.jobs.all())
    assert loader.browser.post(f"{BASE}/history/again", {"id": entry["id"]}).status == 400
    assert len(loader.veil.jobs.all()) == before


@needs_tools
def test_only_the_newest_ones_are_kept(loader: Loader, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    monkeypatch.setattr(history, "MAX_HISTORY", 3)
    mine: history.History = loader.veil.addons.addons["downloader"].history  # type: ignore[attr-defined]
    for number in range(5):
        order = {"items": [{"url": "http://videos.example/", "title": str(number)}], "choice": {"sound": ""}}
        mine.add(order, {"state": "done"}, "")
    assert [one["title"] for one in past(loader.browser)["items"]] == ["4", "3", "2"]


@needs_tools
def test_nobody_sees_the_history_of_somebody_else(loader: Loader, clip: bytes) -> None:  # noqa: F811
    loader.site("/film.mp4", clip, "video/mp4")
    assert loader.save(loader.site("/a", page("A film"))).state == SUCCEEDED
    (entry,) = past(loader.browser)["items"]
    ben = invite(loader.veil, loader.browser, "Ben").browser
    assert past(ben) == {"ok": True, "items": [], "total": 0, "any": False}
    assert ben.get(f"{BASE}/saved/{entry['file']}").status == 404
    assert ben.post(f"{BASE}/history/again", {"id": entry["id"]}).status == 404
    ben.post(f"{BASE}/history/remove", {"all": True})
    assert past(loader.browser)["total"] == 1
