# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Fetch behind web pages and logins: which files belong to a page, and who gets which cookie."""

# ruff: noqa: F811 - the fixture ``desk`` comes from test_fetch.py
from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from tests.helpers import Answer, Browser, Seen, finish, wait_for
from tests.test_fetch import API, Desk, Site, desk  # noqa: F401 - a fixture
from veil.addons.fetch import services
from veil.addons.fetch.accounts import Accounts
from veil.core.routes import Call
from veil.security import window
from veil.security.window import Found, SignedIn

HTML = {"Content-Type": "text/html; charset=utf-8"}
JSON = {"Content-Type": "application/json"}
FILM = b"film" * 5000
NUMBER = "65f0c1d2e3a4b5c6d7e8f901"


def page(text: str) -> Answer:
    return Answer(200, HTML, text.encode())


# --- Patterns ---


def test_a_page_of_a_film_leads_to_its_file(desk: Desk) -> None:
    """The address of the page is enough. The file moves to another server, whose address only works for a while."""
    desk.web.pages["films.example"] = page("<title>A film</title>")
    desk.web.pages[f"films.example/api/videos/{NUMBER}/download"] = Answer(302, {"Location": "https://store.example/x.mp4?key=1"})  # fmt: skip
    site = Site(desk.web, FILM, path="store.example/x.mp4?key=1", name='attachment; filename="Our film.mp4"')
    urls = [
        f"https://films.example/video/our-film_{NUMBER}?from=home",
        f"https://films.example/video/{NUMBER.upper()}",
    ]
    (found,) = desk.look(" ".join(urls))
    assert found["name"] == "Our film.mp4" and found["size"] == len(FILM) and not found["page"]
    assert found["from"] == urls[0] and found["url"] == f"https://films.example/api/videos/{NUMBER}/download"
    desk.do("add", links=[found], folder=desk.folder())
    assert desk.ended()[0]["state"] == "done" and desk.saved()["Downloads/Our film.mp4"] == FILM
    assert site.asked, "loaded from where the page pointed"


@pytest.mark.parametrize(
    ("url", "target"),
    [
        ("/s/AbCdEf123456?dl=0", "/s/AbCdEf123456?dl=1"),
        ("/s/AbCdEf123456", "/s/AbCdEf123456/download"),
        ("/index.php/s/AbCdEf123456/", "/index.php/s/AbCdEf123456/download"),
        ("/file/d/1AbCdEfGhIjKlMnOpQr/view", "/uc?export=download&id=1AbCdEfGhIjKlMnOpQr"),
        ("/them/project/blob/main/docs/a.pdf", "/them/project/raw/main/docs/a.pdf"),
        ("/them/project/-/blob/main/a.pdf", "/them/project/-/raw/main/a.pdf"),
    ],
)
def test_shared_files(desk: Desk, url: str, target: str) -> None:
    desk.web.pages["cloud.example"] = page("<title>Shared</title>")
    desk.web.pages[f"cloud.example{target}"] = Answer(200, {"Content-Type": "application/pdf"}, b"%PDF")
    (found,) = desk.look(f"https://cloud.example{url}")
    assert found["url"] == f"https://cloud.example{target}" and not found["page"] and not found["error"]


def test_a_site_that_only_looks_alike_stays_a_page(desk: Desk) -> None:
    desk.web.pages["films.example"] = page("<title>All the same</title>")
    (found,) = desk.look(f"https://films.example/video/x_{NUMBER}")
    assert found["page"] and not found["error"] and "from" not in found


def test_servers_that_answer_with_data(desk: Desk) -> None:
    desk.web.pages["peer.example"] = page("<title>Player</title>")
    files = [{"resolution": {"id": size}, "fileDownloadUrl": f"https://peer.example/{size}.mp4"} for size in (480, 1080, 720)]  # fmt: skip
    for data in ({"files": files}, {"files": [], "streamingPlaylists": [{"files": files}]}):
        desk.web.pages["peer.example/api/v1/videos/kTr2mXy9pQ4sVb7nWc5dEf"] = Answer(200, JSON, json.dumps(data).encode())  # fmt: skip
        Site(desk.web, FILM, path="peer.example/1080.mp4")
        (found,) = desk.look("https://peer.example/w/kTr2mXy9pQ4sVb7nWc5dEf")
        assert found["url"] == "https://peer.example/1080.mp4", "the best one"
    desk.web.pages["social.example"] = page("")
    media = [{"url": "https://social.example/m/1.png"}, {"url": "https://social.example/m/2.png"}, {"url": "http://127.0.0.1/x.png"}]  # fmt: skip
    desk.web.pages["social.example/api/v1/statuses/112233445566"] = Answer(200, JSON, json.dumps({"media_attachments": media}).encode())  # fmt: skip
    for number in "12":
        desk.web.pages[f"social.example/m/{number}.png"] = Answer(200, {"Content-Type": "image/png"}, b"png")
    assert [item["name"] for item in desk.look("https://social.example/@them/112233445566")] == [
        "1.png",
        "2.png",
    ]


@pytest.mark.parametrize("data", [b"[]", b"nothing", b'{"files": 5}', b'{"files": [{}]}', b"null"])
def test_strange_data_is_no_file(desk: Desk, data: bytes) -> None:
    desk.web.pages["peer.example"] = page("<title>Player</title>")
    desk.web.pages["peer.example/api/v1/videos/kTr2mXy9pQ4sVb7nWc5dEf"] = Answer(200, JSON, data)
    (found,) = desk.look("https://peer.example/w/kTr2mXy9pQ4sVb7nWc5dEf")
    assert found["page"]


# --- Reading a page ---


@pytest.mark.parametrize(
    "text",
    [
        "<meta property='og:video' content='/v/1.mp4'>",
        "<video><source src='v/1.mp4'></video>",
        "<base href='https://pages.example/v/'><video src='1.mp4'></video>",
        '<script type=\'application/ld+json\'>{"@graph":[{"@type":"VideoObject","contentUrl":"https://pages.example/v/1.mp4"}]}</script>',
        "<a href='/v/1.mp4' download>Get it</a>",
        "<iframe src='https://player.example/embed/1'></iframe>",
    ],
)
def test_the_page_tells_where_its_film_is(desk: Desk, text: str) -> None:
    desk.web.pages["pages.example/a"] = page(f"<title>  Summer / at the lake </title>{text}")
    desk.web.pages["player.example/embed/1"] = page("<title>Summer at the lake</title><video src='https://pages.example/v/1.mp4'></video>")  # fmt: skip
    Site(desk.web, FILM, path="pages.example/v/1.mp4")
    (found,) = desk.look("https://pages.example/a")
    assert found["url"] == "https://pages.example/v/1.mp4" and found["size"] == len(FILM)
    assert re.fullmatch(r"Summer .*at the lake\.mp4", found["name"]) and "/" not in found["name"]


def test_a_list_of_files_is_offered_but_not_chosen(desk: Desk) -> None:
    links = "<a href='../'>Up</a><a href='a%20b.zip'>a</a><a href='c.mp4'>c</a><a href='about.html'>x</a><a href='view.php'>x</a><a href='https://other.example/d.zip'>d</a>"
    desk.web.pages["files.example/all/"] = page(links)
    found = desk.look("https://files.example/all/")
    assert [(item["name"], item["maybe"]) for item in found] == [("a b.zip", True), ("c.mp4", True)]


def test_a_page_cannot_lead_home_or_ask_for_everything(desk: Desk) -> None:
    text = "".join(f"<video src='https://pages.example/{n}.mp4'></video>" for n in range(500))
    desk.web.pages["pages.example/a"] = page("<video src='http://127.0.0.1/a.mp4'></video><video src='file:///etc/passwd'></video><video src='https://10.0.0.1:8443/x'></video>" + text)  # fmt: skip
    (found,) = desk.look("https://pages.example/a")
    assert found["page"] and len(desk.web.requests) <= services.MAX_TRIES + 1
    assert all(item.host == "pages.example" for item in desk.web.requests)


def test_a_server_that_only_answers_visitors_of_the_page(desk: Desk) -> None:
    """The site itself learns the page, another server only the site."""
    desk.web.pages["pages.example/a?x=private"] = page("<video src='https://store.example/1.mp4'></video>")
    site = Site(desk.web, FILM, path="store.example/1.mp4")
    site.change = lambda seen: (
        None if seen.headers.get("Referer") == "https://pages.example/" else Answer(403)
    )
    (found,) = desk.look("https://pages.example/a?x=private")
    desk.do("add", links=[found], folder=desk.folder())
    assert desk.ended()[0]["state"] == "done"
    assert not any("private" in item.headers.get("Referer", "") for item in desk.web.requests if item.host == "store.example")  # fmt: skip


def test_an_address_that_ran_out_is_found_again(desk: Desk) -> None:
    desk.web.pages["pages.example/a"] = page("<video src='https://store.example/1.mp4?until=1'></video>")
    Site(desk.web, FILM, path="store.example/1.mp4?until=1")
    (found,) = desk.look("https://pages.example/a")
    desk.do("add", links=[found], folder=desk.folder(), start=False)
    desk.web.pages["store.example/1.mp4?until=1"] = Answer(403)
    desk.web.pages["pages.example/a"] = page("<video src='https://store.example/1.mp4?until=2'></video>")
    Site(desk.web, FILM, path="store.example/1.mp4?until=2")
    desk.do("resume")
    assert desk.ended()[0]["state"] == "done" and FILM in desk.saved().values()


# --- Logins ---


def members_only(seen: Seen) -> Answer | None:
    return None if "member=yes" in seen.headers.get("Cookie", "") else Answer(403)


def test_a_login_opens_a_whole_batch(desk: Desk) -> None:
    for number in "12":
        Site(desk.web, FILM + number.encode(), path=f"www.club.example/{number}.mp4").change = members_only
    text = "https://www.club.example/1.mp4 https://www.club.example/2.mp4"
    assert [(item["login"], bool(item["error"])) for item in desk.look(text)] == [(True, True)] * 2
    answer = desk.do("sites/cookies", url="www.club.example", agent="Mine/1", cookies="Cookie: member=yes; theme=dark")  # fmt: skip
    assert answer["site"] == "club.example"
    found = desk.look(text)
    assert not any(item["login"] or item["error"] for item in found)
    desk.do("add", links=found, folder=desk.folder())
    assert [item["state"] for item in desk.ended(2)] == ["done", "done"]
    assert desk.web.requests[-1].headers["User-Agent"] == "Mine/1", "a login only counts with its browser"


def test_only_the_site_gets_its_login(desk: Desk) -> None:
    desk.do("sites/cookies", url="https://club.example/", agent="Mine/1", cookies="member=yes")
    Site(desk.web, FILM, path="store.example/1.mp4")
    desk.web.pages["club.example/1"] = Answer(302, {"Location": "https://store.example/1.mp4"})
    desk.look(
        "https://club.example/1 http://club.example/2 https://notclub.example/3 https://media.club.example/4"
    )
    got = {(item.host, item.path): item.headers.get("Cookie") for item in desk.web.requests}
    assert (
        got.pop(("club.example", "/1")) == "member=yes"
        and got.pop(("media.club.example", "/4")) == "member=yes"
    )
    assert got and set(got.values()) == {None}, "not another site, and nobody without encryption"


def test_a_login_is_a_secret(desk: Desk) -> None:
    desk.do("sites/cookies", url="https://club.example/", agent="Mine/1", cookies="member=S3cretValue")
    told = desk.browser.get(f"{API}sites")
    assert [item["site"] for item in told.json["sites"]] == ["club.example"] and "S3cret" not in json.dumps(told.json)  # fmt: skip
    for path in desk.addon.context.storage.parent.parent.rglob("*"):
        if path.is_file():
            assert b"S3cretValue" not in path.read_bytes(), path.name
    assert Accounts(desk.addon.context).headers("https://club.example/")["Cookie"] == "member=S3cretValue"
    desk.do("sites/forget", site="club.example")
    assert desk.browser.get(f"{API}sites").json["sites"] == []
    assert Accounts(desk.addon.context).headers("https://club.example/") == {}


@pytest.mark.parametrize(
    "wrong",
    [{"url": "http://club.example/"}, {"url": ""}, {"url": "file:///x"}, {"url": "https://club.example:8443/"}, {"cookies": ""},
     {"cookies": "a=1\r\nHost: x"}, {"cookies": "nothing"}, {"agent": "a\nb"}],
)  # fmt: skip
def test_strange_logins_are_refused(desk: Desk, wrong: dict[str, str]) -> None:
    given = {"url": "https://club.example/", "agent": "Mine/1", "cookies": "a=1", **wrong}
    assert desk.post("sites/cookies", **given).status == 400
    assert desk.browser.get(f"{API}sites").json["sites"] == []


class Window:
    """Stands for the window of a browser. test_window.py opens real ones."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.asked: list[str] = []
        self.cookies: tuple[Found, ...] = ()
        self.wait = False
        monkeypatch.setattr(window, "installed_browser", lambda: window.InstalledBrowser("Firefox", "firefox", Path("/usr/bin/firefox")))  # fmt: skip
        monkeypatch.setattr(window, "has_screen", lambda: True)
        monkeypatch.setattr(window, "sign_in", self.open)

    def open(self, browser: Any, url: str, belongs: Callable[[Found], bool], *, pause: Callable[[float], None],
             done: Callable[[], bool], **more: Any) -> SignedIn | None:  # fmt: skip
        self.asked.append(url)
        while self.wait and not done():
            pause(0.02)
        kept = tuple(found for found in self.cookies if belongs(found))
        return SignedIn("Window/1", kept) if kept else None


def test_signing_in_with_a_window(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    opened = Window(monkeypatch)
    opened.wait = True
    opened.cookies = (
        Found(".club.example", "member", "yes"), Found("www.club.example", "here", "1"), Found("www.club.example", "deep", "1", "/deep"),
        Found("other.example", "x", "1"), Found(".club.example", "bad", "a;b"),
    )  # fmt: skip
    assert desk.browser.get(f"{API}sites").json["window"] == "Firefox"
    job = desk.do("sites/window", url="https://www.club.example/films")["job"]["id"]
    wait_for(lambda: bool(opened.asked))
    desk.do("sites/done", job=job)
    assert finish(desk.veil.jobs, job).result == {"signed": True, "site": "club.example"}
    headers = desk.addon.accounts.headers
    assert headers("https://www.club.example/a") == {"Cookie": "member=yes; here=1", "User-Agent": "Window/1"}
    assert headers("https://www.club.example/deep/a")["Cookie"] == "member=yes; here=1; deep=1"
    assert headers("https://www.club.example/deeper")["Cookie"] == "member=yes; here=1"
    assert headers("https://api.club.example/a")["Cookie"] == "member=yes", "like a browser"
    assert headers("https://other.example/") == {}
    assert desk.post("sites/done", job="nothing").status == 404


def test_a_window_without_a_login_changes_nothing(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    Window(monkeypatch)
    job = desk.do("sites/window", url="club.example")["job"]["id"]
    assert finish(desk.veil.jobs, job).result == {"signed": False, "site": "club.example"}
    assert desk.browser.get(f"{API}sites").json["sites"] == []


def test_a_window_only_opens_for_somebody_at_this_computer(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened = Window(monkeypatch)
    with pytest.raises(Exception, match="on the computer where it runs"):
        desk.addon.sign_in(Call({"url": "https://club.example/"}, here=False))
    assert desk.addon.accounts.public(here=False)["window"] == "" and not opened.asked


def test_logins_belong_to_one_person(desk: Desk, server: Any) -> None:
    desk.do("sites/cookies", url="https://club.example/", agent="Mine/1", cookies="member=yes")
    assert Browser(server.port).get(f"{API}sites").status == 401
