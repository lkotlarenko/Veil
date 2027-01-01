# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Seek: searching, what it remembers and what it does not, and what its results can become."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

import pytest

from tests.files import picture
from tests.helpers import Answer, Browser, FakeWeb
from tests.household import invite
from tests.searching import ENGINE, WIKI, add, add_wiki, results, serve, site
from veil.addons.seek.addon import SeekAddon
from veil.addons.seek.answers import instant
from veil.app import Application
from veil.core.finding import Query
from veil.core.web.asking import Hit

BASE = "/api/addons/seek/"


@pytest.fixture
def seek(veil: Application) -> SeekAddon:
    addon = veil.addons.addons["seek"]
    assert isinstance(addon, SeekAddon)
    return addon


def search(browser: Browser, words: str = "ships", status: int = 200, **more: Any) -> Any:
    reply = browser.post(f"{BASE}search", {"words": words, **more})
    assert reply.status == status, reply.body
    return reply.json


def state(browser: Browser) -> Any:
    return browser.get(f"{BASE}state").json


def ref(found: Any, at: int = 0) -> str:
    return f"{found['id']}.{at}"


def settings(browser: Browser, **values: Any) -> None:
    assert browser.post("/api/settings", {"addon": "seek", "values": values}).status == 200


# --- Answers without a website ---


@pytest.mark.parametrize(
    ("words", "value"),
    [("12*(3+4)", "84"), ("2^10 =", "1024"), ("sqrt(16)", "4"), ("200 * 19%", "38"), ("1,5 + 1", "2.5"), ("7 km in miles", "4.3495983 miles"), ("100 f to c", "37.78 c"), ("-40 °C in °F", "-40 °F"),
     ("2 gib in mb", "2147.4836 mb"), ("3 horas em minutos", "180 minutos"), ("0 km in m", "0 m"), ("#f0a", "#ff00aa"), ("rgb(1, 2, 3)", "#010203")],
)  # fmt: skip
def test_veil_answers_by_itself(words: str, value: str) -> None:
    found = instant(words)
    assert found is not None and found["value"] == value


@pytest.mark.parametrize("words", ["", "ships", "2026-03-31", "31/12/2026", "+49 30 123456", "030-123456", "1 km in kg", "5", "rgb(300,0,0)", "9**9**9**9", "1/0", "#12", "__import__('os')", "a" * 5000, "(" * 200 + "1+1"])  # fmt: skip
def test_veil_does_not_guess(words: str) -> None:
    assert instant(words) is None


def test_a_sum_needs_no_engine(browser: Browser, web: FakeWeb) -> None:
    assert search(browser, "6*7")["instant"]["value"] == "42"
    assert search(browser, "ships", 400)["error"]
    assert web.requests == []


# --- Searching ---


def test_a_search_with_its_results(browser: Browser, web: FakeWeb) -> None:
    serve(web)
    add(browser)
    found = search(browser)
    assert [one["title"] for one in found["results"][:2]] == ["Result 1 of one", "Result 2 of one"]
    assert found["results"][0]["site"] == "one1.example" and found["results"][0]["engines"] == ["Find"]
    assert found["engines"] == [{"name": "Find", "found": 8, "problem": "", "resting": False}]
    search(browser, page=2)
    assert "p=2" in web.requests[-1].path


def test_shortcuts_in_front_of_the_words(browser: Browser, web: FakeWeb) -> None:
    serve(web)
    add(browser)
    add_wiki(browser, web)
    web.requests.clear()
    assert search(browser, "!wi harbour")["engines"][0]["name"] == "Wiki"
    assert {seen.host for seen in web.requests} == {WIKI}
    assert search(browser, "ships !img")["kind"] == "pictures"
    assert search(browser, "!strange ships")["words"] == "!strange ships"
    saved = browser.post(f"{BASE}shortcut/save", {"short": "m!", "name": "Maps", "address": "maps.example/?q={query}"})  # fmt: skip
    assert saved.status == 400, "an address needs its beginning"
    assert browser.post(f"{BASE}shortcut/save", {"short": "m!", "name": "Maps", "address": "https://maps.example/?q={query}"}).status == 200  # fmt: skip
    asked = len(web.requests)
    assert search(browser, "!m fish & chips")["open"] == "https://maps.example/?q=fish%20%26%20chips"  # fmt: skip
    assert len(web.requests) == asked


@pytest.mark.parametrize("address", ["javascript:alert({query})", "https://{query}.example/", "https://maps.example/", "data:text/html,{query}"])  # fmt: skip
def test_strange_shortcuts_are_refused(browser: Browser, address: str) -> None:
    assert browser.post(f"{BASE}shortcut/save", {"short": "m", "name": "x", "address": address}).status == 400
    assert state(browser)["shortcuts"] == []


def test_lenses_and_rules(browser: Browser, web: FakeWeb) -> None:
    serve(web)
    serve(web, "other.example", *(site(number, "two") for number in range(1, 5)))
    add(browser)
    second = add(browser, "Other", "other.example")
    lens = browser.post(f"{BASE}lens/save", {"name": "Ships", "engines": [second], "raised": ["https://two3.example/x"], "hidden": ["two1.example", "nonsense"]}).json["id"]  # fmt: skip
    found = search(browser, lens=lens)
    assert [one["site"] for one in found["results"]] == ["two3.example", "two2.example", "two4.example"]
    assert browser.post(f"{BASE}lens/save", {"name": "ships"}).status == 400
    browser.post(f"{BASE}rule", {"site": "one1.example", "rule": "hide"})
    browser.post(f"{BASE}rule", {"site": "one8.example", "rule": "raise"})
    plain = search(browser)
    assert plain["results"][0]["site"] == "one8.example" and "one1.example" not in json.dumps(plain)
    assert state(browser)["rules"] == [{"site": "one1.example", "rule": "hide"}, {"site": "one8.example", "rule": "raise"}]  # fmt: skip
    browser.post(f"{BASE}rule", {"site": "one1.example", "rule": "none"})
    assert "one1.example" in json.dumps(search(browser))


# --- What Veil remembers ---


def kept_words(veil: Application) -> bytes:
    return b"".join(path.read_bytes() for path in veil.folders.data.rglob("*") if path.is_file())


def test_nothing_is_remembered_unless_somebody_wants_it(veil: Application, browser: Browser, web: FakeWeb, caplog: pytest.LogCaptureFixture) -> None:  # fmt: skip
    caplog.set_level("DEBUG")
    serve(web)
    add(browser)
    search(browser, "secretword")
    assert state(browser)["history"] == [] and b"secretword" not in kept_words(veil)
    settings(browser, history=True)
    search(browser, "openword")
    search(browser, "hiddenword", private=True)
    assert [one["words"] for one in state(browser)["history"]] == ["openword"]
    assert b"hiddenword" not in kept_words(veil)
    assert not any(word in caplog.text for word in ("secretword", "hiddenword", "openword"))
    browser.post(f"{BASE}history/forget", {})
    assert state(browser)["history"] == []


def test_saved_searches_and_collections(browser: Browser, web: FakeWeb, seek: SeekAddon) -> None:
    serve(web)
    add(browser)
    found = search(browser)
    for name in ("Boats", "My boats"):
        browser.post(f"{BASE}saved/add", {"words": "ships", "kind": "news", "since": "week", "name": name})
    (saved,) = state(browser)["saved"]
    assert (saved["name"], saved["words"], saved["kind"], saved["since"]) == ("My boats", "ships", "news", "week")  # fmt: skip
    for at in (0, 1, 1):
        reply = browser.post(f"{BASE}pin/add", {"id": ref(found, at), "collection": "harbour" if at else "Harbour"})  # fmt: skip
        assert reply.status == 200
    assert state(browser)["collections"] == [{"name": "Harbour", "count": 2}]
    pins = browser.get(f"{BASE}pins?collection=Harbour").json["items"]
    assert [one["title"] for one in pins] == ["Result 2 of one", "Result 1 of one"]
    titles = [one.title for one in seek.find_items(Query.of("result"))]
    assert titles[:2] == ["Result 2 of one", "Result 1 of one"] and "Search the web for “result”" in titles
    glance = seek.glance("saved")
    assert glance is not None and glance.value == "One saved search"
    browser.post(f"{BASE}pin/remove", {"id": pins[0]["id"]})
    browser.post(f"{BASE}saved/remove", {"id": saved["id"]})
    assert state(browser)["saved"] == [] and state(browser)["collections"][0]["count"] == 1


# --- Opening results through Veil ---


def test_reading_a_page(browser: Browser, web: FakeWeb) -> None:
    serve(web)
    web.pages["one1.example"] = Answer(body=f"<title>Harbour</title><article><h1>Harbour</h1><p>{'Ships come and go. ' * 30}</p><script>evil()</script></article>".encode(), headers={"Content-Type": "text/html"})  # fmt: skip
    web.pages["one2.example"] = Answer(body=b"<div id=app></div>", headers={"Content-Type": "text/html"})
    add(browser)
    found = search(browser)
    page = browser.post(f"{BASE}read", {"id": ref(found)}).json
    assert page["title"] == "Harbour" and "Ships come and go." in json.dumps(page["content"]) and "evil" not in json.dumps(page)  # fmt: skip
    told = web.requests[-1].headers
    assert told["User-Agent"] == "Veil" and not {"Cookie", "Referer", "X-Forwarded-For"} & set(told)
    assert browser.post(f"{BASE}read", {"id": ref(found, 1)}).status == 400


@pytest.mark.parametrize("name", ["", "x", "https://evil.example/", "../../etc/passwd", "AAAAAAAAAAAAAAAA.0", "pin.999", "pin.-1", "pin.١"])  # fmt: skip
def test_only_results_can_be_opened(browser: Browser, web: FakeWeb, name: str) -> None:
    """A page cannot use Veil to ask any other address."""
    assert browser.post(f"{BASE}read", {"id": name}).status in {400, 404}
    assert browser.post(f"{BASE}pin/add", {"id": name, "collection": "x"}).status in {400, 404}
    assert web.requests == []


def test_pictures_come_through_veil(veil: Application, browser: Browser, web: FakeWeb) -> None:
    add_wiki(browser, web)
    found = search(browser, kind="pictures")
    assert "pictures.example" not in json.dumps([{key: value for key, value in one.items() if key != "url"} for one in found["results"]])  # fmt: skip
    small = browser.get(f"{BASE}picture/{ref(found)}")
    assert small.status == 200 and small.body == picture(4, 300, 200) and small.headers["Content-Type"] == "image/png"  # fmt: skip
    assert web.requests[-1].path == "/small/1.png"
    asked = len(web.requests)
    browser.get(f"{BASE}picture/{ref(found)}")
    assert len(web.requests) == asked, "it is kept"
    browser.get(f"{BASE}picture/{ref(found)}?whole=1")
    assert web.requests[-1].path == "/1.png"
    web.pages["pictures.example"] = Answer(body=b"<svg onload=evil()>", headers={"Content-Type": "image/png"})
    assert browser.get(f"{BASE}picture/{ref(found, 2)}").status == 404
    settings(browser, pictures=False)
    assert browser.get(f"{BASE}picture/{ref(found)}").status == 404
    assert not search(browser, kind="pictures")["results"][0]["preview"]


def test_results_go_to_other_tools(veil: Application, browser: Browser, web: FakeWeb) -> None:
    add_wiki(browser, web)
    web.pages[f"{WIKI}/wiki/Harbour"] = Answer(body=f"<title>A/B: Harbour</title><article><p>{'Ships come and go. ' * 30}</p></article>".encode(), headers={"Content-Type": "text/html"})  # fmt: skip
    found = search(browser, kind="pictures")
    file = veil.addons.inputs.open(f"seek:{ref(found)}")
    assert file.name == "Ship 1.png" and file.kind == "image"
    found = search(browser, "harbour")
    add_wiki_page = veil.addons.inputs.open(f"seek:text:{ref(found)}")
    assert add_wiki_page.name == "A B Harbour.md" and "Ships come and go." in add_wiki_page.path.read_text("utf-8")  # fmt: skip
    short = veil.addons.inputs.open(f"seek:text:{ref(found, 1)}").path.read_text("utf-8")
    assert "The harbour of Ship & sea" in short, "without the page, there is what the engine said"


def test_other_tools_can_choose_what_was_kept(veil: Application, browser: Browser, web: FakeWeb) -> None:
    add_wiki(browser, web)
    assert browser.get("/api/files?source=seek&kinds=image,text").json["total"] == 0
    for kind in ("pictures", "web"):
        found = search(browser, "harbour", kind=kind)
        reply = browser.post(f"{BASE}pin/add", {"id": ref(found), "collection": "Sea", "kind": kind})
        assert reply.status == 200
    asked = len(web.requests)
    both = browser.get("/api/files?source=seek&kinds=image,text&limit=9").json
    assert [item["kind"] for item in both["items"]] == ["text", "image"] and both["total"] == 2
    (picture,) = browser.get("/api/files?source=seek&kinds=image").json["items"]
    assert picture["name"] == "Ship 1.jpg" and browser.get(picture["thumb"]).status == 200
    assert browser.get("/api/files?source=seek&kinds=text&search=100%25").json["total"] == 0
    assert len(web.requests) - asked <= 1, "the list asks nobody, only the small picture is fetched"
    assert veil.addons.inputs.open(picture["ref"]).kind == "image"


def test_two_pictures_of_one_page_are_both_kept(seek: SeekAddon) -> None:
    for number in (1, 2, 2):
        seek.store.pin("Sea", Hit("https://a.example/", f"{number}", "", "", f"https://a.example/{number}.png"), "pictures")  # fmt: skip
    assert seek.store.pins("Sea", 0)["total"] == 2


# --- People ---


def test_people_do_not_see_each_other(veil: Application, browser: Browser, web: FakeWeb) -> None:
    serve(web)
    add(browser)
    settings(browser, history=True)
    found = search(browser, "mine")
    browser.post(f"{BASE}pin/add", {"id": ref(found), "collection": "Mine"})
    browser.post(f"{BASE}saved/add", {"words": "mine", "name": "Mine"})
    browser.post(f"{BASE}rule", {"site": "one1.example", "rule": "hide"})
    member = invite(veil, browser, "Anna").browser
    other = state(member)
    assert not any(other[part] for part in ("engines", "history", "saved", "collections", "rules"))
    for name in (ref(found), "pin.1"):
        assert member.post(f"{BASE}read", {"id": name}).status == 404
        assert member.get(f"{BASE}picture/{name}").status == 404


def test_the_backup_has_no_pictures_of_others(seek: SeekAddon) -> None:
    """Every table begins with the name of the addon, or belongs to the search of the core."""
    tables = {row["name"] for row in seek.context.database.read("SELECT name FROM sqlite_master WHERE name LIKE 'seek%' AND type = 'table'")}  # fmt: skip
    assert tables == {"seek_lenses", "seek_saved", "seek_pins", "seek_shortcuts", "seek_history"}
    with pytest.raises(sqlite3.Error):
        seek.context.database.write("INSERT INTO seek_shortcuts VALUES (NULL, NULL, NULL)")


def test_a_page_with_evil_results_stays_a_page(browser: Browser, web: FakeWeb) -> None:
    title = "<img src=x onerror=alert(1)> is a long title"
    web.pages[ENGINE] = Answer(body=results(site(1), ("https://evil.example/", title, "<script>alert(1)</script> and some more words here")))  # fmt: skip
    add(browser)
    reply = browser.post(f"{BASE}search", {"words": "x y"})
    assert reply.headers["Content-Type"].startswith("application/json")
    assert reply.json["results"][1]["title"] == title, "it stays a plain text"
