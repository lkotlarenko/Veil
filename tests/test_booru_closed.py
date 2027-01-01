# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Sites that only answer with a key, and services that do not like many questions at once."""

from __future__ import annotations

import base64
import json
import time
from collections.abc import Iterator
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest

from tests.conftest import booru_of
from tests.helpers import Answer, Browser, FakeWeb, Seen
from tests.test_booru_keys import BASE, KEY, nowhere, send, source
from veil.addons.booru import definition, polite
from veil.app import Application
from veil.core.job import FAILED, SUCCEEDED

PICTURE = Answer(body=b"\xff\xd8\xff", headers={"Content-Type": "image/jpeg"})
SHUT = Answer(403, {"Content-Type": "text/html"}, b"<title>Just a moment</title>")
JSON = {"Content-Type": "application/json"}


class ClosedSite:
    """People meet a wall. Programs with a key get posts at an address beside the site, as XML or as JSON."""

    def __init__(self, web: FakeWeb, way: str, xml: bool = False) -> None:
        self.way, self.xml, self.seen = way, xml, list[Seen]()
        web.pages["closed.example"] = SHUT
        web.pages["api.closed.example"] = self._answer
        web.pages["pictures.closed.example"] = PICTURE

    def _allowed(self, seen: Seen) -> bool:
        query, word = parse_qs(urlsplit(seen.path).query), seen.headers.get("Authorization", "")
        if self.way == "query":
            return query.get("user_id") == ["42"] and query.get("api_key") == [KEY]
        if self.way == "login":
            return query.get("login") == ["mia"] and query.get("api_key") == [KEY]
        if self.way == "basic":
            return word == "Basic " + base64.b64encode(f"mia:{KEY}".encode()).decode()
        return word == f"Bearer {KEY}"

    def _answer(self, seen: Seen) -> Answer:
        self.seen.append(seen)
        if not self._allowed(seen):  # Some sites say so with the status of a good answer.
            if self.xml:
                return Answer(200, {"Content-Type": "text/xml"}, b"<error>Missing authentication.</error>")
            return Answer(200, JSON, b'"Missing authentication. Read the page about your account."')
        post = {"id": 7, "tags": "sea sky", "preview_url": "https://closed.example/thumbnails/1/thumbnail_a.jpg",
                "file_url": "https://pictures.closed.example//images/1/a.jpg"}  # fmt: skip
        if self.xml:
            facts = " ".join(f'{name}="{value}"' for name, value in post.items())
            return Answer(
                200, {"Content-Type": "text/xml"}, f'<posts count="1"><post {facts}/></posts>'.encode()
            )
        return Answer(200, JSON, json.dumps([post]).encode())


def add(veil: Application, browser: Browser, **data: Any) -> dict[str, Any]:
    job = send(veil, browser, "sources/add", urls="https://closed.example/", **data)
    return dict(job.result["results"][0])


@pytest.mark.parametrize("xml", [False, True], ids=["json", "xml"])
@pytest.mark.parametrize("way", ["query", "login", "basic", "bearer"])
def test_a_site_that_shows_nothing_without_a_key_is_added(
    veil: Application, browser: Browser, web: FakeWeb, way: str, xml: bool
) -> None:
    site = ClosedSite(web, way, xml)
    result = add(veil, browser, user_id="42" if way == "query" else "mia", api_key=KEY)
    assert result["status"] == "valid", result["message"]
    found = source(browser, "closed_example")
    assert found["has_key"] and found["needs_key"]
    reply = browser.post(BASE + "search", {"source": "closed_example", "tags": "sea"}).json
    assert not reply["error"] and [post["id"] for post in reply["items"]] == ["7"]
    job = send(veil, browser, "sources/test", id="closed_example")
    assert job.state == SUCCEEDED and "Everything works" in job.result["message"]
    # The key only ever goes to the host that answers with it.
    for seen in web.requests:
        if seen.host != "api.closed.example":
            assert (
                KEY not in seen.path and "Authorization" not in seen.headers
            ) or seen.host == "closed.example"
        if seen.host.startswith("pictures."):
            assert "Authorization" not in seen.headers
    assert site.seen
    nowhere(veil, browser)


@pytest.mark.parametrize("xml", [False, True], ids=["json", "xml"])
def test_a_site_that_needs_a_key_says_so(
    veil: Application, browser: Browser, web: FakeWeb, xml: bool
) -> None:
    ClosedSite(web, "query", xml)
    result = add(veil, browser)
    assert result["status"] == "failed" and result["needs_key"] and "user ID and API key" in result["message"]
    result = add(veil, browser, user_id="42", api_key="wrong")
    assert result["status"] == "failed" and "did not accept" in result["message"]
    assert not any(one["id"] == "closed_example" for one in browser.get(BASE + "sources").json["sources"])


def test_a_wall_without_an_account_is_not_called_a_key(
    veil: Application, browser: Browser, web: FakeWeb
) -> None:
    web.pages["closed.example"] = web.pages["api.closed.example"] = SHUT
    result = add(veil, browser)
    assert result["status"] == "failed" and not result["needs_key"] and "403" in result["message"]


@pytest.fixture
def short_rests(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(polite, "FIRST_REST", 0.02)
    yield


@pytest.mark.parametrize(
    ("status", "words"),
    [(401, "user ID and an API key"), (403, "only a browser"), (404, "no list of posts"), (429, "too many requests"), (503, "problem of its own")],
)  # fmt: skip
def test_the_test_of_a_source_names_the_cause(
    veil: Application, browser: Browser, web: FakeWeb, short_rests: None, status: int, words: str
) -> None:
    web.pages["gallery.example"] = Answer(status, {"Content-Type": "text/html"}, b"no")
    job = send(veil, browser, "sources/test", id="gallery")
    assert job.state == FAILED and words in job.error


class Service:
    """Many boards on one service, which counts the questions to all of them together."""

    def __init__(self, web: FakeWeb) -> None:
        self.times: list[float] = []
        self.refused = 0
        for board in "abcdef":
            web.pages[f"{board}.boards.example"] = self._answer
        web.pages["img.boards.example"] = PICTURE

    def _answer(self, seen: Seen) -> Answer:
        now = time.monotonic()
        recent = [at for at in self.times if now - at < 0.1]
        if len(recent) >= 2:
            self.refused += 1
            return Answer(429, {"Content-Type": "text/html"}, b"slow down")
        self.times.append(now)
        name = seen.host.split(".")[0]
        page = f'<title>Board {name}</title><span class="thumb"><a href="/index.php?page=post&s=view&id=5"><img src="https://img.boards.example/{name}//thumbnails/1/thumbnail_a.jpg"></a></span>'
        return Answer(200, {"Content-Type": "text/html"}, page.encode())


def test_many_boards_of_one_service_are_added_together(
    veil: Application, browser: Browser, web: FakeWeb, short_rests: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = Service(web)
    for module in (definition, polite):
        monkeypatch.setattr(module, "SHARED_HOSTS", ("boards.example",))
    monkeypatch.setattr(
        booru_of(veil).sources.outbound, "_interval", 0.2
    )  # A slow computer may be late by more than one rest.
    urls = "\n".join(f"https://{board}.boards.example/" for board in "abcdef")
    job = send(veil, browser, "sources/add", urls=urls)
    assert job.result["added"] == 6, job.result["results"]
    assert not service.refused, "they were asked one after another"


def test_a_site_that_wants_a_rest_gets_it(
    veil: Application, browser: Browser, web: FakeWeb, monkeypatch: pytest.MonkeyPatch
) -> None:
    rests: list[float] = []
    monkeypatch.setattr(polite.PoliteClient, "_rest", lambda self, name, seconds: rests.append(seconds))
    asked = 0

    def answer(seen: Seen) -> Answer:
        nonlocal asked
        asked += 1
        return (
            Answer(429, {"Retry-After": "3"}, b"")
            if asked < 3
            else Answer(200, {"Content-Type": "text/html"}, b"no posts found")
        )

    web.pages["gallery.example"] = answer
    job = send(veil, browser, "sources/test", id="gallery")
    assert asked == 3 and rests == [3.0, 3.0] and "no posts" in job.error
    # Nobody waits for hours, and nobody asks forever.
    asked = -10
    web.pages["gallery.example"] = Answer(429, {"Retry-After": "3600"}, b"")
    before = len(web.requests)
    job = send(veil, browser, "sources/test", id="gallery")
    assert len(web.requests) == before + 1 and "too many requests" in job.error


def test_a_source_gets_another_name(veil: Application, browser: Browser) -> None:
    assert browser.post(BASE + "sources/rename", {"id": "gallery", "name": "  Sea   pictures "}).status == 200
    assert source(browser, "gallery")["alias"] == "Sea pictures"
    keyed = source(browser, "keyed")["alias"]
    for name in ("", "x" * 81, "a\nb\x00", keyed):
        assert browser.post(BASE + "sources/rename", {"id": "gallery", "name": name}).status == 400, name
    assert source(browser, "gallery")["alias"] == "Sea pictures"
