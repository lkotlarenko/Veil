# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Saving and restoring the library, and backups of Aidoku."""

from __future__ import annotations

import json
import plistlib
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from tests.catalogs import Catalog
from tests.comics import API, cbz, chapters, choose, folio_of, works
from tests.conftest import Serve
from tests.helpers import PASSWORD, Browser, FakeWeb, finish
from tests.test_folio import send
from tests.test_folio_catalogs import job_of, series
from veil.addons.folio.addon import FolioAddon
from veil.app import Application
from veil.core.folders import Folders

LOOKED = datetime(2024, 5, 1, 12, tzinfo=UTC)
WRITTEN = LOOKED.replace(tzinfo=None)  # Property lists have no time zones and always mean UTC.


@pytest.fixture
def folio(veil: Application) -> FolioAddon:
    return folio_of(veil)


def save(veil: Application, browser: Browser) -> bytes:
    job = job_of(veil, browser.post(f"{API}backup", {}))
    assert (job.state, job.file.endswith(".json")) == ("succeeded", True), job.error
    data: bytes = (job.folder / job.file).read_bytes()
    return data


def restore(veil: Application, browser: Browser, data: bytes, name: str = "Folio.json") -> Any:
    return job_of(veil, browser.post(f"{API}restore", {"file": send(browser, name, data)}))


def fill(folio: FolioAddon, browser: Browser, shelf: Path) -> None:
    for number in (1, 2, 3):
        cbz(shelf / "Moon" / f"Moon {number}.cbz")
    choose(folio, shelf)
    first, second, _ = chapters(folio, "Moon")
    browser.post(f"{API}read", {"ids": [first["id"]], "read": True})
    browser.post(f"{API}progress", {"id": second["id"], "page": 1})
    browser.post(f"{API}mark", {"id": second["id"], "page": 1, "note": "The well “here”"})
    train = browser.post(f"{API}shelf", {"name": "For the train"}).json["id"]
    moon = works(folio)["Moon"]["id"]
    browser.post(
        f"{API}work", {"id": moon, "status": "paused", "notes": "Ask Kim", "shelves": [train], "mode": "rtl"}
    )


def test_a_backup_brings_everything_back(
    veil: Application,
    folio: FolioAddon,
    browser: Browser,
    web: FakeWeb,
    tmp_path: Path,
    serve: Serve,
    request: pytest.FixtureRequest,
) -> None:
    Catalog(web, tmp_path / "site")
    shelf = tmp_path / "comics"
    fill(folio, browser, shelf)
    series(browser)
    online = chapters(folio, "Moon Garden")
    browser.post(f"{API}progress", {"id": online[1]["id"], "page": 1})
    data = save(veil, browser)
    assert str(tmp_path) not in data.decode()  # Where the folders lie is nobody's business.
    before = {title: folio.desk.library.show(work["id"]) for title, work in works(folio).items()}

    # Another computer, with a folder of the same name somewhere else.
    base = tmp_path / "other"
    shutil.copytree(shelf, base / "comics")
    other = Application(Folders(base / "d", base / "c", base / "l", base / "d"), outbound=web.client())
    other.start()
    request.addfinalizer(other.close)
    other.owner.set(PASSWORD)
    client = serve(other)
    client.login()
    there = folio_of(other)
    choose(there, base / "comics")
    job = restore(other, client, data)
    assert (job.state, job.result["works"], job.result["missing"]) == ("succeeded", 2, []), job.error
    after = {title: there.desk.library.show(work["id"]) for title, work in works(there).items()}
    for title in ("Moon", "Moon Garden"):
        for name in ("status", "notes", "mode", "people", "about", "unread", "kept"):
            assert after[title][name] == before[title][name], name
        names = ("title", "number", "read", "page", "opened", "online")
        assert [[item[name] for name in names] for item in after[title]["list"]] == [
            [item[name] for name in names] for item in before[title]["list"]
        ]
    (mark,) = there.desk.library.all_marks()
    assert (mark["note"], mark["mark"]) == ("The well “here”", 1)
    assert [shelf["name"] for shelf in there.desk.library.counts()["shelves"]] == ["For the train"]
    # The catalog is known again, too, so reading goes on.
    assert client.get(f"{API}open/{after['Moon Garden']['list'][0]['id']}").status == 200


def test_restoring_never_takes_anything_away(
    veil: Application, folio: FolioAddon, browser: Browser, tmp_path: Path
) -> None:
    fill(folio, browser, tmp_path / "comics")
    data = save(veil, browser)
    third = chapters(folio, "Moon")[2]["id"]
    moon = works(folio)["Moon"]["id"]
    browser.post(f"{API}read", {"ids": [third], "read": True})
    browser.post(f"{API}work", {"id": moon, "notes": "Newer"})
    for _ in range(2):
        assert restore(veil, browser, data).state == "succeeded"
    assert [item["read"] for item in chapters(folio, "Moon")] == [True, False, True]
    assert folio.desk.library.show(moon)["notes"] == "Newer"
    assert len(folio.desk.library.all_marks()) == 1


def test_a_folder_that_is_not_here_is_named(
    veil: Application, folio: FolioAddon, browser: Browser, tmp_path: Path
) -> None:
    fill(folio, browser, tmp_path / "comics")
    data = save(veil, browser).replace(b'"folder": "comics"', b'"folder": "elsewhere"')
    job = restore(veil, browser, data)
    assert job.result["missing"] == ["elsewhere"]


def aidoku() -> dict[str, Any]:
    def chapter(number: int) -> dict[str, Any]:
        return {"sourceId": "en.example", "mangaId": "m1", "id": f"c{number}", "title": f"Part {number}", "lang": "en",
                "chapter": float(number), "sourceOrder": 3 - number, "dateUploaded": WRITTEN}  # fmt: skip

    return {
        "library": [{"mangaId": "m1", "sourceId": "en.example", "categories": ["Favourites"], "dateAdded": WRITTEN,
                     "lastOpened": WRITTEN, "lastUpdated": WRITTEN, "lastRead": WRITTEN}],
        "manga": [
            {"id": "m1", "sourceId": "en.example", "title": "Moon Garden", "author": "A. Writer", "desc": "Quiet",
             "tags": ["Night"], "cover": "https://cdn.example/1.png", "status": 1, "nsfw": 0, "viewer": 1},
            {"id": "m2", "sourceId": "en.example", "title": "Only seen", "status": 0, "nsfw": 0, "viewer": 0},
        ],
        "chapters": [chapter(1), chapter(2), chapter(3)],
        "history": [
            {"sourceId": "en.example", "mangaId": "m1", "chapterId": "c1", "dateRead": WRITTEN, "completed": True},
            {"sourceId": "en.example", "mangaId": "m1", "chapterId": "c2", "dateRead": WRITTEN, "completed": False,
             "progress": 4, "total": 20},
        ],
        "categories": ["Favourites", {"title": "Later", "sort": 1}], "sources": ["en.example"], "date": WRITTEN,
    }  # fmt: skip


@pytest.mark.parametrize("form", [plistlib.FMT_XML, plistlib.FMT_BINARY])
def test_a_backup_of_aidoku(veil: Application, folio: FolioAddon, browser: Browser, form: Any) -> None:
    job = restore(veil, browser, plistlib.dumps(aidoku(), fmt=form), "Aidoku.aib")
    assert (job.state, job.result["works"], job.result["extensions"]) == ("succeeded", 1, ["en.example"]), (
        job.error
    )
    found = folio.desk.library.show(works(folio)["Moon Garden"]["id"])
    assert (found["mode"], found["state"], found["origin"]) == ("rtl", "ongoing", "ext:en.example")
    assert [(item["number"], item["read"], item["page"]) for item in found["list"]] == [
        (1, True, 0),
        (2, False, 3),
        (3, False, 0),
    ]
    assert found["list"][0]["opened"] == LOOKED.timestamp()
    shelves = {item["name"]: item["works"] for item in folio.desk.library.counts()["shelves"]}
    assert shelves == {"Favourites": 1, "Later": 0}
    # Its extension is not there yet, and Folio says so.
    reply = browser.get(f"{API}open/{found['list'][0]['id']}")
    assert (reply.status, "Add it again" in reply.json["error"]) == (404, True)


BOMB = '<?xml version="1.0"?><!DOCTYPE p [<!ENTITY a "aaaaaaaaaa">' + "".join(
    f'<!ENTITY {chr(98 + n)} "{f"&{chr(97 + n)};" * 10}">' for n in range(9)
) + ']><plist version="1.0"><string>&j;</string></plist>'  # fmt: skip


@pytest.mark.parametrize(
    ("data", "part"),
    [
        (b"nothing", "damaged"),
        (b"{}", "not a backup"),
        (b'{"format": "veil-folio", "version": 9}', "newer"),
        (b'{"a":' * 200_000, "damaged"),
        (BOMB.encode(), "damaged"),
        (b"bplist00" + b"\xdf" * 100_000, "damaged"),
        (b"bplist00\x3f\xff" + b"\0" * 6 + b"\0\0\0\0\0\0\x08\x08" + (2**60).to_bytes(8) + b"\0" * 8 + (8).to_bytes(8), "damaged"),
    ],
)  # fmt: skip
def test_hostile_backups_only_end_their_own_process(
    veil: Application, folio: FolioAddon, browser: Browser, data: bytes, part: str
) -> None:
    job = restore(veil, browser, data, "x.aib")
    assert job.state == "failed"
    assert part in job.error or "too large" in job.error
    assert works(folio) == {}


def test_strange_values_are_left_out(veil: Application, folio: FolioAddon, browser: Browser) -> None:
    strange = {
        "format": "veil-folio", "version": 1, "shelves": [1, "", "  Fine  ", None], "repositories": 5,
        "feeds": [{"url": "http://127.0.0.1/x"}, {"url": "file:///etc/passwd"}, 7, {"url": "https://a.example/o", "name": ""}],
        "works": [
            {"origin": "folder", "folder": "../..", "key": "../../etc/passwd"}, {"origin": "elsewhere", "key": "a"}, 5,
            {"origin": "own", "key": ""}, {"origin": "ext:../../x", "key": "a"},
            {"origin": "ext:a.b", "key": "k", "title": {"a": 1}, "status": "nonsense", "rating": 1e400, "opened": "now",
             "people": "x", "tags": [[], 5, "ok"], "mode": 3,
             "chapters": [{"key": "c", "number": -5, "page": -3, "read": "yes", "marks": [{"page": "x"}, 5]}, None, {"key": 5}]},
        ],
    }  # fmt: skip
    job = restore(veil, browser, json.dumps(strange).encode())
    assert (job.state, job.result["works"]) == ("succeeded", 1), job.error
    (work,) = works(folio).values()
    shown = folio.desk.library.show(work["id"])
    assert (shown["title"], shown["status"], shown["rating"], len(shown["list"])) == ("Untitled", "", 0, 1)
    assert not shown["list"][0]["read"]
    assert [item["host"] for item in browser.get(f"{API}feeds").json["items"]] == ["a.example"]
    assert [item["name"] for item in folio.desk.library.counts()["shelves"]] == ["Fine"]


def test_a_backup_can_be_stopped(veil: Application, folio: FolioAddon, browser: Browser) -> None:
    job = browser.post(f"{API}restore", {"file": send(browser, "a.json", b"{}")}).json["job"]
    browser.post("/api/jobs/cancel", {"id": job["id"]})
    assert finish(veil.jobs, job["id"]).state in {"cancelled", "failed"}
