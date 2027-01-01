# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""User IDs and API keys of sources: from the form to the site, and never anywhere else."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest

from tests.browser import CHECK_DESIGN, FAKE_PAD, OpenPage, playwright  # type: ignore[attr-defined]
from tests.helpers import Answer, Browser, FakeWeb, Seen, finish
from tests.test_backup import make
from tests.test_source_discovery import LISTING
from veil.addons.booru.addon import BooruAddon
from veil.app import Application
from veil.core.job import FAILED, SUCCEEDED, Job

expect = playwright.expect
BASE = "/api/addons/booru/"
KEY = "k3y-that-nobody-may-see"
DESKTOP = {"viewport": {"width": 1280, "height": 800}}
PHONE = {"viewport": {"width": 320, "height": 640}, "has_touch": True, "is_mobile": True}


class Site:
    """A site with a list of posts for everybody, and more for whoever has a key."""

    def __init__(self, web: FakeWeb, answers_at: str = "site.example") -> None:
        self.asked: list[dict[str, list[str]]] = []
        self.accounts = {("42", KEY), ("mia", KEY)}
        web.pages["site.example"] = self._answer
        web.pages[answers_at] = self._answer
        web.pages["thumbs.site.example"] = Answer(
            body=b"\xff\xd8\xff", headers={"Content-Type": "image/jpeg"}
        )
        self._answers_at = answers_at

    def _answer(self, seen: Seen) -> Answer:
        query = parse_qs(urlsplit(seen.path).query)
        if query.get("page") != ["dapi"]:
            return Answer(body=LISTING, headers={"Content-Type": "text/html"})
        self.asked.append(query)
        user = (query.get("user_id") or query.get("login") or [""])[0]
        if seen.host != self._answers_at or (user, query.get("api_key", [""])[0]) not in self.accounts:
            return Answer(401)
        post = {"id": 7, "tags": "sea", "preview_url": "https://site.example/thumbnails/1/thumbnail_a.jpg",
                "file_url": "https://thumbs.site.example/images/1/a.jpg"}  # fmt: skip
        return Answer(200, {"Content-Type": "application/json"}, json.dumps([post]).encode())


@pytest.fixture
def site(web: FakeWeb) -> Site:
    return Site(web)


def send(veil: Application, browser: Browser, route: str, **data: Any) -> Job:
    reply = browser.post(BASE + route, data)
    assert reply.status == 200, reply.json
    return finish(veil.jobs, reply.json["job"]["id"])


def source(browser: Browser, name: str = "site_example") -> dict[str, Any]:
    return next(dict(one) for one in browser.get(BASE + "sources").json["sources"] if one["id"] == name)


def nowhere(veil: Application, browser: Browser) -> None:
    """The key is not in any answer, and not in any file of Veil."""
    for route in ("sources", "sources/access?id=site_example"):
        assert KEY not in str(browser.get(BASE + route).json)
    assert KEY not in str(browser.get("/api/jobs").json)
    for path in veil.folders.data.parent.rglob("*"):
        assert not path.is_file() or KEY.encode() not in path.read_bytes(), path.name


@pytest.mark.parametrize("user", ["42", "mia"])
def test_a_site_is_added_with_a_key(veil: Application, browser: Browser, site: Site, user: str) -> None:
    job = send(veil, browser, "sources/add", urls="https://site.example/", user_id=user, api_key=KEY)
    assert job.result["added"] == 1 and "without" not in job.result["results"][0]["message"]
    assert source(browser)["has_key"]
    assert browser.get(BASE + "sources/access?id=site_example").json == {
        "ok": True,
        "user_id": user,
        "has_key": True,
    }
    assert site.asked[-1]["user_id" if user == "42" else "login"] == [user]
    site.asked.clear()
    found = browser.post(BASE + "search", {"source": "site_example", "tags": "sea"}).json
    assert site.asked and site.asked[0]["api_key"] == [KEY] and not found["error"]
    nowhere(veil, browser)


def test_the_key_can_belong_to_an_address_beside_the_site(
    veil: Application, browser: Browser, web: FakeWeb
) -> None:
    Site(web, "api.site.example")
    send(veil, browser, "sources/add", urls="https://site.example/", user_id="42", api_key=KEY)
    assert source(browser)["has_key"]


def test_a_wrong_key_is_explained_and_not_kept(veil: Application, browser: Browser, site: Site) -> None:
    job = send(veil, browser, "sources/add", urls="https://site.example/", user_id="42", api_key="wrong")
    (result,) = job.result["results"]
    assert result["status"] == "valid" and "did not accept" in result["message"]
    assert not source(browser)["has_key"] and not source(browser)["needs_key"]
    job = send(veil, browser, "sources/key", id="site_example", user_id="42", api_key="wrong")
    assert job.state == FAILED and "did not accept" in job.error
    for data in ({"user_id": "42"}, {"api_key": KEY}, {"user_id": "4 2", "api_key": KEY}, {"user_id": "42", "api_key": "a\nb"}):  # fmt: skip
        assert browser.post(BASE + "sources/key", {"id": "site_example", **data}).status == 400
        assert browser.post(BASE + "sources/add", {"urls": "https://new.example/", **data}).status == 400
    two = {"urls": "https://a.example/\nhttps://b.example/", "user_id": "42", "api_key": KEY}
    assert browser.post(BASE + "sources/add", two).status == 400, "a key never goes to another site"


def test_a_saved_key_stays_until_it_is_cleared(veil: Application, browser: Browser, site: Site) -> None:
    send(veil, browser, "sources/add", urls="https://site.example/", user_id="42", api_key=KEY)
    reply = browser.post(BASE + "sources/key", {"id": "site_example", "user_id": "mia", "api_key": ""})
    assert reply.status == 200 and "job" not in reply.json
    assert browser.get(BASE + "sources/access?id=site_example").json == {
        "ok": True,
        "user_id": "mia",
        "has_key": True,
    }
    assert veil.addons.addons["booru"].context.get_secret("site_example/api_key") == KEY
    assert browser.post(BASE + "sources/key", {"id": "site_example", "clear": True}).status == 200
    assert not source(browser)["has_key"] and not source(browser)["needs_key"]
    site.asked.clear()
    browser.post(BASE + "search", {"source": "site_example", "tags": "sea"})
    assert site.asked == [], "without a key, the site is read as everyone sees it"


def test_a_backup_without_encryption_has_no_key(
    veil: Application, browser: Browser, site: Site, tmp_path: Path
) -> None:
    send(veil, browser, "sources/add", urls="https://site.example/", user_id="42", api_key=KEY)
    path = make(browser, veil, tmp_path / "open.veil", phrase="", files=[])
    assert zipfile.is_zipfile(path)
    with zipfile.ZipFile(path) as archive:
        kept = {name: archive.read(name) for name in archive.namelist()}
    assert b"site_example" in kept["veil.db"]
    assert all(KEY.encode() not in data and b"site_example/api_key" not in data for data in kept.values())


def test_a_job_never_writes_down_the_key(veil: Application, browser: Browser, booru: BooruAddon, site: Site) -> None:  # fmt: skip
    job = send(veil, browser, "sources/add", urls="https://site.example/", user_id="42", api_key=KEY)
    assert job.state == SUCCEEDED
    rows = veil.database.read("SELECT * FROM jobs")
    assert KEY not in str([tuple(row) for row in rows])


@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_keys_in_the_page(open_page: OpenPage, filled: Application, site: Site, size: dict[str, Any]) -> None:
    page = open_page("", **size)
    page.add_init_script(FAKE_PAD)
    page.reload()
    page.evaluate("location.hash = '#/booru'")
    page.get_by_role("button", name="Sources", exact=True).click()
    page.get_by_role("dialog").get_by_role("button", name="Add a source").click()
    page.get_by_role("textbox", name="Addresses").fill("https://site.example/")
    page.get_by_text("This site requires a key").click()
    page.get_by_role("textbox", name="User ID or login name").fill("42")
    page.get_by_label("API key or token").fill(KEY)
    assert page.evaluate(CHECK_DESIGN) == [], "add"
    page.get_by_role("dialog").get_by_role("button", name="Add", exact=True).click()
    # The dialog and the message both say it for a moment.
    expect(page.get_by_text("Added Site Example").first).to_be_visible()

    page.get_by_role("button", name="Sources", exact=True).click()
    entry = page.get_by_role("dialog", name="Sources").get_by_role("listitem").filter(has_text="Site Example")
    expect(entry).to_contain_text("API key saved")
    entry.get_by_role("button", name="Edit").click()
    dialog = page.get_by_role("dialog", name="Edit Site Example")
    expect(dialog.get_by_role("textbox", name="User ID or login name")).to_have_value("42")
    key = dialog.get_by_label("API key or token")
    expect(key).to_have_value("")
    expect(key).to_have_attribute("placeholder", "Key saved (leave blank to keep)")
    assert page.evaluate(CHECK_DESIGN) == [], "edit"
    dialog.get_by_role("button", name="Test source").click()
    expect(dialog.get_by_text("Everything works")).to_be_visible()
    dialog.get_by_label("API key or token").fill(KEY)
    dialog.get_by_role("textbox", name="Name", exact=True).fill("Site Example!")
    dialog.get_by_role("button", name="Save", exact=True).click()
    expect(page.get_by_text("The key is saved.")).to_be_visible()
    dialog = page.get_by_role("dialog", name="Edit Site Example!")
    entry.get_by_role("button", name="Edit").click()
    dialog.get_by_role("button", name="Clear the key").click()
    expect(page.get_by_text("The key is removed.")).to_be_visible()
    expect(entry).not_to_contain_text("API key saved")
    entry.get_by_role("button", name="Edit").click()
    dialog.get_by_role("textbox", name="User ID or login name").fill("42")
    dialog.get_by_label("API key or token").fill("wrong")
    dialog.get_by_role("button", name="Save", exact=True).click()
    expect(dialog.get_by_role("alert")).to_contain_text("did not accept")
    assert KEY not in page.content()
