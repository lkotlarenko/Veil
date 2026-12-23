# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Catalogs on the internet (OPDS), downloads, and looking for new chapters."""

from __future__ import annotations

import json
import zipfile
from collections import namedtuple
from pathlib import Path
from typing import Any

import pytest

from tests.catalogs import HOST, LOGIN, ROOT, Catalog, feed, json_feed, link, manifest
from tests.comics import API, UPRIGHT, cbz, chapters, choose, folio_of, works
from tests.files import picture
from tests.helpers import Answer, Browser, FakeWeb, finish, wait_for
from veil.addons.folio import opds
from veil.addons.folio.addon import FolioAddon
from veil.app import Application
from veil.core.jobs import DISK_RESERVE


@pytest.fixture
def folio(veil: Application) -> FolioAddon:
    return folio_of(veil)


@pytest.fixture
def site(web: FakeWeb, tmp_path: Path) -> Catalog:
    return Catalog(web, tmp_path / "site")


def add(browser: Browser, **more: Any) -> str:
    reply = browser.post(f"{API}feed", {"url": ROOT, **more})
    assert reply.status == 200, reply.json
    return str(reply.json["id"])


def look(browser: Browser, feed_id: str, to: str = "", words: str = "") -> dict[str, Any]:
    reply = browser.get(f"{API}feed/{feed_id}?to={to}&words={words}")
    assert reply.status == 200, reply.json
    return reply.json


def job_of(veil: Application, reply: Any) -> Any:
    assert reply.status == 200, reply.json
    return finish(veil.jobs, reply.json["job"]["id"])


def series(browser: Browser) -> int:
    """Put the series of the test site into the library."""
    feed_id = add(browser)
    top = look(browser, feed_id)
    reply = browser.post(f"{API}keep-list", {"feed": feed_id, "to": top["folders"][0]["to"]})
    assert reply.status == 200, reply.json
    return int(reply.json["work"])


# --- Pages of catalogs ---


def test_a_catalog_in_version_two() -> None:
    found = opds.read_feed(json.dumps(json_feed()).encode(), "https://a.example/v2")
    assert (found.title, found.next) == ("New Library", "https://a.example/v2?page=2")
    assert [(part.title, part.address) for part in found.folders] == [
        ("Everything", "https://a.example/all"),
        ("Picked", "https://a.example/v2/picked"),
    ]
    (book,) = found.books
    assert (book.title, book.number, book.people) == ("Moon Garden 4", 4, ("A. Writer", "B. Artist"))
    assert (book.cover, book.tags, book.language) == (
        "https://a.example/cover/4.png",
        ("Night", "Quiet"),
        "en",
    )
    assert (book.file, book.kind, book.manifest) == (
        "https://a.example/file/4.cbz",
        "zip",
        "https://a.example/v2/4",
    )
    assert opds.fill_in(found.search, "moon & sun") == "https://a.example/v2/find?query=moon%20%26%20sun"
    assert opds.read_manifest(manifest(), "https://a.example/v2/4") == [
        "https://a.example/stream/4/0",
        "https://a.example/stream/4/1",
    ]


@pytest.mark.parametrize(
    ("address", "expected"),
    [
        ("/x", "https://a.example/x"),
        ("http://b.example/x", "https://b.example/x"),
        ("https://b.example:443/x", "https://b.example:443/x"),
        ("https://b.example:8443/x", ""),
        ("http://b.example:8080/x", ""),
        ("file:///etc/passwd", ""),
        ("javascript:alert(1)", ""),
        ("data:text/html,x", ""),
        ("//b.example/x y", "https://b.example/x%20y"),
        ("https://[x", ""),
    ],
)
def test_only_usual_addresses_stay(address: str, expected: str) -> None:
    assert opds.complete("https://a.example/feed", address) == expected


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"<html><body>Hello</body></html>",
        b"{}",
        b"[" * 100_000,
        b'{"metadata":' * 50_000,
        b"<a>" * 100_000,
        b'<!DOCTYPE feed [<!ENTITY a "b">]><feed xmlns="http://www.w3.org/2005/Atom"><title>&a;</title></feed>',
        '<?xml version="1.0" encoding="utf-16"?><!DOCTYPE feed><feed xmlns="http://www.w3.org/2005/Atom"/>'.encode(
            "utf-16"
        ),
    ],
)
def test_what_is_no_catalog(data: bytes) -> None:
    with pytest.raises(opds.BadFeed):
        opds.read_feed(data, "https://a.example/")


# --- Finding something ---


def test_looking_around_in_a_catalog(browser: Browser, site: Catalog) -> None:
    feed_id = add(browser)
    (known,) = browser.get(f"{API}feeds").json["items"]
    assert (known["name"], known["host"]) == ("Test Library", HOST)
    top = look(browser, feed_id)
    assert [part["title"] for part in top["folders"]] == ["All series", "Files only"]
    first = look(browser, feed_id, top["folders"][0]["to"])
    assert [work["title"] for work in first["works"]] == ["Moon Garden 1", "Moon Garden 2"]
    second = look(browser, feed_id, first["next"])
    assert [work["title"] for work in second["works"]] == ["Moon Garden 3"]
    assert second["next"] == ""
    one = first["works"][0]
    shown = browser.get(f"{API}work/{one['id']}").json
    assert (shown["about"], shown["people"], shown["source"]) == (
        "Part 1 & more\nx()",  # Only text, whatever it was.
        ["A. Writer"],
        "Test Library",
    )
    assert not shown["kept"]
    cover = browser.get(one["cover"])
    assert (cover.status, cover.headers["Content-Type"]) == (200, "image/webp")
    # It is only looked at, so it is not in the library.
    assert browser.get(f"{API}works").json["total"] == 0
    browser.post(f"{API}keep", {"id": one["id"], "kept": True})
    assert browser.get(f"{API}works").json["total"] == 1


def test_searching_in_a_catalog(browser: Browser, site: Catalog) -> None:
    feed_id = add(browser)
    top = look(browser, feed_id)
    found = look(browser, feed_id, top["search"], "garden%202")
    assert [work["title"] for work in found["works"]] == ["Moon Garden 2"]
    assert browser.get(f"{API}feed/{feed_id}?to={top['search']}").status == 400
    assert browser.get(f"{API}feed/{feed_id}?to={found['here']}&words=x").status == 400


def test_only_places_of_the_catalog_can_be_opened(browser: Browser, site: Catalog) -> None:
    feed_id = add(browser)
    before = len(site.asked)
    for place in ("https://other.example/", "0" * 24, "../../x"):
        assert browser.get(f"{API}feed/{feed_id}?to={place}").status == 404
    assert browser.get(f"{API}feed/unknown").status == 404
    assert len(site.asked) == before


def test_a_name_and_password_only_go_to_the_catalog(browser: Browser, web: FakeWeb, site: Catalog) -> None:
    site.locked = True
    reply = browser.post(f"{API}feed", {"url": ROOT})
    assert (reply.status, "name and a password" in reply.json["error"]) == (502, True)
    feed_id = add(browser, user="reader", password="pass", name="Mine")
    assert "pass" not in browser.get(f"{API}feeds").body.decode().replace("password", "")
    # Pictures on another site never see it.
    pages = feed("Mixed", f"<entry><title>Out</title><id>o</id>{link('http://opds-spec.org/image', 'https://cdn.example/1.png', 'image/png')}"
                 f"{link('http://opds-spec.org/acquisition', 'https://cdn.example/1.cbz', 'application/x-cbz')}</entry>")  # fmt: skip
    web.pages[f"{HOST}/opds"] = Answer(body=pages)
    web.pages["cdn.example"] = Answer(200, {"Content-Type": "image/png"}, picture(1, *UPRIGHT))
    (work,) = look(browser, feed_id)["works"]
    assert browser.get(work["cover"]).status == 200
    by_host = {seen.host: seen.headers.get("Authorization") for seen in web.requests}
    assert by_host == {HOST: LOGIN, "cdn.example": None}
    # Changing the name keeps the password.
    add(browser, user="reader", name="Renamed")
    assert browser.get(f"{API}feeds").json["items"][0]["name"] == "Renamed"


def test_catalogs_inside_the_network_are_refused(browser: Browser, web: FakeWeb) -> None:
    web.addresses["books.example"] = [["192.168.1.5"]]
    reply = browser.post(f"{API}feed", {"url": ROOT})
    assert (reply.status, "Private" in reply.json["error"]) == (502, True)
    for url in ("http://books.example/", "https://books.example:8080/", "file:///x", "ftp://a.example"):
        assert browser.post(f"{API}feed", {"url": url}).status == 400
    assert web.connections == []
    assert browser.get(f"{API}feeds").json["items"] == []


# --- Reading and downloading ---


def test_a_series_is_read_from_the_internet(folio: FolioAddon, browser: Browser, site: Catalog) -> None:
    work = series(browser)
    listed = chapters(folio, "Moon Garden")
    assert [(item["number"], item["online"], item["here"]) for item in listed] == [
        (1, True, False),
        (2, True, False),
        (3, True, False),
    ]
    opened = browser.get(f"{API}open/{listed[1]['id']}").json
    assert (opened["live"], opened["sizes"]) == (True, [[0, 0]] * 3)
    before = len(site.asked)
    page = browser.get(f"{API}page/{listed[1]['id']}?at=2")
    assert (page.status, page.headers["Content-Type"], page.body) == (200, "image/png", picture(22, *UPRIGHT))
    browser.get(f"{API}page/{listed[1]['id']}?at=2")
    assert len(site.asked) == before + 1  # The second time, it came from Veil.
    assert browser.get(f"{API}page/{listed[1]['id']}?at=3").status == 400
    browser.post(f"{API}progress", {"id": listed[1]["id"], "page": 1})
    assert browser.get(f"{API}work/{work}").json["next"] == listed[1]["id"]


def test_new_chapters_are_only_looked_for_on_request(
    veil: Application, folio: FolioAddon, browser: Browser, site: Catalog
) -> None:
    series(browser)
    first = chapters(folio, "Moon Garden")
    browser.post(f"{API}read", {"ids": [first[0]["id"]], "read": True})
    before = len(site.asked)
    browser.get(f"{API}overview")
    browser.get(f"{API}works")
    assert len(site.asked) == before
    site.books = (2, 3, 4, 5)
    job = job_of(veil, browser.post(f"{API}check", {}))
    assert [(item["title"], item["fresh"]) for item in job.result["found"]] == [("Moon Garden", 2)]
    assert [item["number"] for item in chapters(folio, "Moon Garden")] == [2, 3, 4, 5]
    site.books = (1, 2, 3, 4, 5)  # It is back, and so is what somebody knows about it.
    job_of(veil, browser.post(f"{API}check", {}))
    assert chapters(folio, "Moon Garden")[0]["read"]
    # A catalog with a problem takes nothing away.
    site.web.pages[f"{HOST}/series"] = Answer(503)
    job = job_of(veil, browser.post(f"{API}check", {}))
    assert (job.state, "status 503" in job.error) == ("failed", True)
    assert len(chapters(folio, "Moon Garden")) == 5


def test_chapters_are_downloaded_and_read_without_the_internet(
    veil: Application, folio: FolioAddon, browser: Browser, site: Catalog, web: FakeWeb
) -> None:
    series(browser)
    ids = [item["id"] for item in chapters(folio, "Moon Garden")]
    # A stream of single pages is bound into a CBZ.
    web.pages[f"{HOST}/series"] = web.pages[f"{HOST}/series?from=2"] = Answer(404)
    folio.context.database.write(
        "UPDATE folio_chapters SET extra = replace(extra, '\"kind\": \"zip\", ', '') WHERE id = ?", ids[0]
    )
    job = job_of(veil, browser.post(f"{API}download", {"ids": ids[:2]}))
    assert (job.state, job.result["failed"]) == ("succeeded", 0)
    web.pages[HOST] = Answer(500)
    folio.desk.online._lists.pop(ids[0], None)
    first, second, third = (browser.get(f"{API}open/{chapter}") for chapter in ids)
    assert (first.json["live"], first.json["sizes"]) == (False, [list(UPRIGHT)] * 3)
    assert browser.get(f"{API}page/{ids[0]}?at=1").body == picture(11, *UPRIGHT)
    assert len(second.json["sizes"]) == 4  # This one was a whole file.
    assert third.json["live"]
    stored = folio.context.storage / str(
        folio.context.database.read("SELECT file FROM folio_chapters WHERE id = ?", ids[0])[0]["file"]
    )
    with zipfile.ZipFile(stored) as archive:
        assert archive.namelist() == ["ComicInfo.xml", "0001.png", "0002.png", "0003.png"]
        assert b"<Series>Moon Garden</Series>" in archive.read("ComicInfo.xml")
    # Deleting a download keeps the chapter.
    browser.post(f"{API}delete", {"ids": ids[:2]})
    assert list(folio.context.storage.iterdir()) == []
    assert [item["here"] for item in chapters(folio, "Moon Garden")] == [False] * 3


def test_a_download_can_be_stopped(
    veil: Application, folio: FolioAddon, browser: Browser, site: Catalog, web: FakeWeb
) -> None:
    series(browser)
    ids = [item["id"] for item in chapters(folio, "Moon Garden")]
    started = []

    def forever(write: Any) -> None:
        started.append(1)
        while True:
            write(b"PK\x03\x04" + b"x" * 1000)
            import time

            time.sleep(0.01)

    web.pages[f"{HOST}/file/1.cbz"] = Answer(chunks=forever)
    job = browser.post(f"{API}download", {"ids": ids}).json["job"]
    wait_for(lambda: started)
    browser.post("/api/jobs/cancel", {"id": job["id"]})
    done = finish(veil.jobs, job["id"])
    assert done.state == "cancelled"
    assert list(folio.context.storage.iterdir()) == []
    assert not any(path.is_file() for path in done.folder.rglob("*"))
    assert not any(item["here"] for item in chapters(folio, "Moon Garden"))


def test_a_full_disk_or_folio_downloads_nothing(
    veil: Application, folio: FolioAddon, browser: Browser, site: Catalog, monkeypatch: pytest.MonkeyPatch
) -> None:
    series(browser)
    ids = [item["id"] for item in chapters(folio, "Moon Garden")][:1]
    usage = namedtuple("usage", "total used free")
    monkeypatch.setattr("shutil.disk_usage", lambda path: usage(10**12, 10**12, DISK_RESERVE - 1))
    before = len(site.asked)
    reply = browser.post(f"{API}download", {"ids": ids})
    error = reply.json["error"] if reply.status != 200 else job_of(veil, reply).error
    assert "free" in error
    assert browser.get(f"{API}page/{ids[0]}?at=0").status == 507
    assert len(site.asked) == before
    assert list(folio.context.storage.iterdir()) == []


@pytest.mark.parametrize(
    ("answer", "part"),
    [
        (Answer(200, {"Content-Type": "image/png"}, b"<svg xmlns='http://www.w3.org/2000/svg'><script/></svg>" * 9), "something else"),
        (Answer(200, {"Content-Type": "text/html"}, b"<html>not here</html>" * 9), "something else"),
        (Answer(403, {"cf-mitigated": "challenge"}, b"x"), "check your browser"),
        (Answer(403, {"Server": "cloudflare", "Content-Type": "text/html; charset=UTF-8"}, b"x"), "check your browser"),
        (Answer(429), "a break"),
        (Answer(302, {"Location": "https://127.0.0.1/x.png"}), "Private"),
        (Answer(302, {"Location": "http://books.example/x.png"}), "HTTPS"),
        (Answer(200, {}, b"\x89PNG\r\n\x1a\n" + b"x" * 33 * 1024**2), "too large"),
    ],
)  # fmt: skip
def test_only_pictures_are_passed_on(
    folio: FolioAddon, browser: Browser, site: Catalog, web: FakeWeb, answer: Answer, part: str
) -> None:
    series(browser)
    chapter = chapters(folio, "Moon Garden")[0]
    web.pages[f"{HOST}/stream/1/0?w=2200"] = answer
    web.addresses["127.0.0.1"] = [["127.0.0.1"]]
    reply = browser.get(f"{API}page/{chapter['id']}?at=0")
    assert reply.status in {400, 502}
    assert part in reply.json["error"]
    assert not list((folio.context.cache / "arriving").glob("*"))


def test_a_catalog_with_whole_files_only(
    veil: Application, folio: FolioAddon, browser: Browser, site: Catalog
) -> None:
    feed_id = add(browser)
    found = look(browser, feed_id, look(browser, feed_id)["folders"][1]["to"])
    assert found["other"] == 2  # An EPUB and something to buy.
    comic, manual = found["works"]
    for work in (comic, manual):
        browser.post(f"{API}keep", {"id": work["id"], "kept": True})
    chapter = chapters(folio, manual["title"])[0]["id"]
    reply = browser.get(f"{API}open/{chapter}")
    assert (reply.status, reply.json["code"]) == (409, "download_first")
    assert job_of(veil, browser.post(f"{API}download", {"ids": [chapter]})).state == "succeeded"
    opened = browser.get(f"{API}open/{chapter}").json
    assert (opened["drawn"], len(opened["sizes"])) == (True, 2)


def test_a_removed_catalog_leaves_the_library(
    folio: FolioAddon, veil: Application, browser: Browser, site: Catalog
) -> None:
    series(browser)
    ids = [item["id"] for item in chapters(folio, "Moon Garden")]
    job_of(veil, browser.post(f"{API}download", {"ids": ids[:1]}))
    (feed_id,) = (item["id"] for item in browser.get(f"{API}feeds").json["items"])
    browser.post(f"{API}feed-remove", {"id": feed_id})
    assert browser.get(f"{API}open/{ids[0]}").status == 200
    reply = browser.get(f"{API}open/{ids[1]}")
    assert (reply.status, "Add it again" in reply.json["error"]) == (404, True)
    add(browser)  # The same address brings it back.
    assert browser.get(f"{API}open/{ids[1]}").status == 200


# --- Handing out ---


def test_chapters_as_files(veil: Application, folio: FolioAddon, browser: Browser, tmp_path: Path) -> None:
    shelf = tmp_path / "comics"
    cbz(shelf / "Moon" / "Moon 1.cbz")
    (shelf / "Loose" / "Chapter 1").mkdir(parents=True)
    for number in (1, 2):
        (shelf / "Loose" / "Chapter 1" / f"{number}.png").write_bytes(picture(number, *UPRIGHT))
    choose(folio, shelf)
    moon, loose = chapters(folio, "Moon")[0]["id"], chapters(folio, "Loose")[0]["id"]
    single = job_of(veil, browser.post(f"{API}export", {"ids": [loose]}))
    assert single.file == "Loose - Chapter 1.cbz"
    with zipfile.ZipFile(single.folder / single.file) as archive:
        assert archive.read("0002.png") == picture(2, *UPRIGHT)
    both = job_of(veil, browser.post(f"{API}export", {"ids": [moon, loose]}))
    with zipfile.ZipFile(both.folder / both.file) as archive:
        assert sorted(archive.namelist()) == ["Loose - Chapter 1.cbz", "Moon 1.cbz"]
    kept = job_of(veil, browser.post(f"{API}export", {"ids": [moon], "to": "drop"}))
    assert kept.result["to"] == "drop"
    # Other addons can take the files themselves, too.
    offered = browser.get("/api/files?source=folio&kinds=book").json
    assert [(item["name"], item["kind"]) for item in offered["items"]] == [("Moon 1.cbz", "book")]
    file = folio.context.inputs.open(offered["items"][0]["ref"])
    assert file.path.read_bytes()[:2] == b"PK"


def test_pages_go_into_a_gallery_folder(
    veil: Application, folio: FolioAddon, browser: Browser, tmp_path: Path
) -> None:
    shelf, pictures = tmp_path / "comics", tmp_path / "pictures"
    pictures.mkdir()
    cbz(shelf / "Moon" / "Moon 1.cbz")
    choose(folio, shelf)
    veil.addons.addons["gallery"].context.settings.set("folders", [str(pictures)])
    (folder,) = browser.get("/api/shared-folders").json["folders"]
    chapter = chapters(folio, "Moon")[0]["id"]
    job = job_of(veil, browser.post(f"{API}export", {"ids": [chapter], "folder": folder["id"]}))
    assert (job.result["saved"], job.result["folder"]) == (3, "pictures")
    assert sorted(path.name for path in (pictures / "Moon - Chapter 1").iterdir()) == [
        "0001.png",
        "0002.png",
        "0003.png",
    ]
    again = job_of(veil, browser.post(f"{API}export", {"ids": [chapter], "folder": folder["id"]}))
    assert again.result["saved"] == 0
    assert browser.post(f"{API}export", {"ids": [chapter], "folder": "unknown"}).status == 400


def test_works_that_somebody_only_looked_at_are_forgotten(
    folio: FolioAddon, browser: Browser, site: Catalog
) -> None:
    feed_id = add(browser)
    look(browser, feed_id, look(browser, feed_id)["folders"][0]["to"])
    library = folio.desk.library
    first, second = (
        row["id"] for row in folio.context.database.read("SELECT id FROM folio_works ORDER BY id")
    )
    library.keep(first, True)
    library.forget_visited(0)
    assert [row["id"] for row in folio.context.database.read("SELECT id FROM folio_works")] == [first]
    assert second != first
    assert set(works(folio)) == {"Moon Garden 1"}
