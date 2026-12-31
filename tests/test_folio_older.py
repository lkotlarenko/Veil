# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Lists for Rakuyomi, and extensions with the older interface that these lists offer."""

from __future__ import annotations

import json
import time
from typing import Any

import pytest

from tests.comics import API, folio_of
from tests.extensions import HOST, REPO, SECRET, ComicSite, foreign_program, package, program, source_mark
from tests.helpers import Answer, Browser, FakeWeb, finish
from tests.test_folio_engine import CHAPTER, WORK, Runner
from tests.tools import Listener, needs_tools, use_tools
from veil.addons.folio import engine as engines
from veil.addons.folio import older, packages
from veil.addons.folio.engine import Refusal
from veil.addons.folio.repositories import OTHER_LIST, addresses, read_index
from veil.app import Application
from veil.core.errors import Problem

LIST = "https://repo.example/index.min.json"
SOURCE: dict[str, Any] = {
    "info": {"id": "en.older", "lang": "en", "name": "Old Shelf", "version": 3, "url": f"https://{HOST}", "nsfw": 1},
    "listings": [{"name": "New"}, {"name": "Popular"}],
    "languages": [{"code": "en"}, {"code": "de", "default": True}],
    "languageSelectType": "single",
}  # fmt: skip
FILTERS: list[dict[str, Any]] = [
    {"type": "title"},
    {"type": "author"},
    {"type": "select", "name": "Status", "options": ["All", "Ongoing"], "default": 1},
    {"type": "sort", "name": "Sort", "canAscend": True, "options": ["Name", "Newest"], "default": {"index": 1, "ascending": False}},
    {"type": "group", "name": "Tags", "filters": [
        {"type": "check", "name": "Finished", "canExclude": True},
        {"type": "genre", "name": "Quiet", "id": "q-1", "canExclude": True},
        {"type": "genre", "name": "Loud", "id": "l-2", "canExclude": True},
    ]},
]  # fmt: skip
SETTINGS = [
    {
        "type": "group",
        "title": "Reading",
        "items": [
            {"type": "segment", "key": "size", "title": "Size", "values": ["Small", "Large"], "default": 1}
        ],
    }
]
MORE = {"Payload/filters.json": json.dumps(FILTERS).encode(), "Payload/settings.json": json.dumps(SETTINGS).encode()}  # fmt: skip


def entry(**more: Any) -> dict[str, Any]:
    return {"id": "en.older", "name": "Old Shelf", "version": 3, "lang": "en", "nsfw": 1,
            "file": "en.older-v3.aix", "icon": "en.older-v3.png", **more}  # fmt: skip


@pytest.fixture
def runner(veil: Application) -> Runner:
    return Runner(veil)


@pytest.fixture
def site(web: FakeWeb) -> ComicSite:
    comics = ComicSite(web)
    comics.files["/sources/en.older-v3.aix"] = package(SOURCE, program("older"), MORE)
    web.pages["repo.example"] = lambda seen: (
        Answer(body=json.dumps([entry()]).encode())
        if seen.path == "/index.min.json"
        else comics.repository(seen)
    )
    return comics


def said(runner: Runner, words: str) -> str:
    found = runner.run("older", {"do": "search", "words": words, "page": 1, "filters": []})
    return str(found.result["entries"][0]["title"])


# --- Lists ---


def test_a_list_for_rakuyomi_is_read() -> None:
    wrong: list[Any] = [
        entry(file="../../etc/passwd"), entry(file="a/b.aix"), entry(file=""), entry(file=5), entry(version="3"), "text", None,
        entry(file="https://evil.example/x.aix"),
    ]  # fmt: skip
    name, offers = read_index(json.dumps([entry(), *wrong]).encode(), "https://r.example/list/index.min.json")
    assert (name, len(offers)) == ("", 1)
    assert offers[0] == {
        "id": "en.older", "name": "Old Shelf", "version": 3, "file": "https://r.example/list/sources/en.older-v3.aix",
        "icon": "https://r.example/list/icons/en.older-v3.png", "languages": ["en"], "rating": 1, "other_names": [], "problem": "",
    }  # fmt: skip


@pytest.mark.parametrize(
    "item",
    [
        {"name": "A", "pkg": "org.example.a", "apk": "a.apk", "lang": "en", "version": "1.4.2"},
        {"id": 12, "name": "A", "version": "0.1", "sourceCodeUrl": "https://r.example/a.dart"},
        {
            "id": "a",
            "name": "A",
            "site": "https://a.example",
            "version": "1.0.0",
            "url": "https://r.example/a.js",
        },
    ],
    ids=["kotlin", "dart", "javascript"],
)
def test_lists_for_other_programs_are_explained(item: dict[str, Any]) -> None:
    with pytest.raises(Problem, match="another kind") as caught:
        read_index(json.dumps([item]).encode(), "https://r.example/index.json")
    assert str(caught.value) == OTHER_LIST


def test_addresses_are_found_in_what_people_paste() -> None:
    one, two = "https://a.example/index.min.json", "https://b.example/index.json"
    assert addresses(f"  {one} ") == [one]
    assert addresses(f"{one}\n\n{two}\r\n{one}") == [one, two]
    assert addresses(json.dumps({"source_lists": [one, {"url": two, "type": "aidoku"}, 5, {}], "languages": ["en"]})) == [one, two]  # fmt: skip
    assert len(addresses("\n".join(f"https://{at}.example" for at in range(100)))) == 30
    for typed in ("", "  ", "{", "[]", "{}", '{"source_lists": 5}', "[" * 20_000):
        with pytest.raises(Problem):
            addresses(typed)


def test_one_broken_list_does_not_stop_the_others(veil: Application, browser: Browser, web: FakeWeb) -> None:
    folio_of(veil).context.settings.set("extensions", True)
    web.pages["good.example"] = Answer(body=json.dumps([entry()]).encode())
    web.pages["bad.example"] = Answer(body=b"<html>")
    web.pages["home.example"] = Answer(body=json.dumps([entry()]).encode())
    web.addresses["home.example"] = [["192.168.1.1"]]
    pasted = "https://bad.example/i.json\nhttps://good.example/i.json\nhttps://home.example/i.json"
    reply = browser.post(f"{API}repository", {"url": pasted}).json
    assert reply["added"] == 1
    assert [item["name"] for item in reply["problems"]] == [
        "https://bad.example/i.json",
        "https://home.example/i.json",
    ]
    assert [item["url"] for item in browser.get(f"{API}extensions").json["repositories"]] == ["https://good.example/i.json"]  # fmt: skip
    # A single one that does not work is explained at once.
    assert browser.post(f"{API}repository", {"url": "https://bad.example/i.json"}).status == 502


# --- Descriptions ---


def test_an_older_description_is_understood() -> None:
    assert older.is_older(SOURCE, FILTERS)
    about, filters, settings = older.renewed(SOURCE, FILTERS, SETTINGS)
    assert about["info"]["languages"] == ["en", "de"] and about["info"]["contentRating"] == 1
    assert packages.clean_listings(about["listings"])[0] == {"id": "New", "name": "New", "kind": 0}
    clean = packages.clean_filters(filters)
    assert [(item["type"], item["id"]) for item in clean] == [
        ("text", "author"), ("select", "select:Status"), ("sort", "sort:Sort"), ("check", "check:Finished"), ("multi-select", "genres:Tags"),
    ]  # fmt: skip
    assert clean[1]["value"] == "1" and clean[1]["options"][0] == {"id": "0", "name": "All"}
    assert clean[4]["options"] == [
        {"id": "Quiet\x1fq-1", "name": "Quiet"},
        {"id": "Loud\x1fl-2", "name": "Loud"},
    ]
    (group,) = packages.clean_settings(settings)
    assert [option["name"] for option in group["items"][0]["options"]] == ["Small", "Large"]


def test_strange_older_descriptions_do_no_harm() -> None:
    deep: dict[str, Any] = {"type": "group", "name": "x"}
    for _ in range(50):
        deep = {"type": "group", "name": "x", "filters": [deep], "items": [deep]}
    strange = [
        deep, 5, None, {"type": "select", "options": 5}, {"type": "sort", "options": None}, {"type": "genre"},
        {"type": "genre", "name": 7, "id": []}, {"type": "check", "name": {}}, {"type": ["title"]}, {"type": "select", "options": [1, 2], "default": {}},
    ]  # fmt: skip
    info = {"lang": ["x"], "nsfw": "yes"}
    for languages in (5, [5, {"code": 5}, {}], None):
        about, filters, settings = older.renewed(
            {"info": info, "languages": languages, "listings": 5}, strange, strange
        )
        packages.clean_filters(filters)
        packages.clean_settings(settings)
        assert packages.languages(about["info"]["languages"]) == []


# --- What a harmless older extension does ---


def test_the_older_test_extension_belongs_to_its_source() -> None:
    assert program("older").endswith(source_mark("older")), "Run python -m tests.extensions."


@needs_tools
def test_an_older_extension_searches_and_lists(runner: Runner, site: ComicSite) -> None:
    filters = [
        {"type": "text", "id": "author", "value": "Ä"}, {"type": "select", "id": "select:Status", "value": "1"},
        {"type": "sort", "id": "sort:Sort", "index": 1, "ascending": True}, {"type": "check", "id": "check:Finished", "value": -1},
        {"type": "multi-select", "id": "genres:Tags", "included": ["Quiet\x1fq-1"], "excluded": ["Loud\x1fl-2"]},
    ]  # fmt: skip
    runner.saved["languages"] = ["texts", ["de"]]
    found = runner.run("older", {"do": "search", "words": "moon", "page": 1, "filters": filters}).result
    assert [work["title"] for work in found["entries"]] == [f"Moon Garden {at}" for at in range(1, 5)]
    cover = f"https://{HOST}/art/cover/1.png"
    first = found["entries"][0]
    assert (first["key"], first["cover"], first["viewer"], found["more"]) == ("/work/1", cover, 2, True)
    assert found["covers"][cover]["headers"]["referer"] == f"https://{HOST}/"
    query = site.asked[-1].path
    for part in ("page=1", "q=moon", "Status=1", "Sort=1up", "Finished=no", "Quiet=+q-1", "Loud=-l-2", "language=de"):  # fmt: skip
        assert part in query, query
    assert site.asked[-1].headers["X-Older"] == "yes"
    last = runner.run("older", {"do": "list", "listing": {"id": "New", "name": "New", "kind": 0}, "page": 3}).result  # fmt: skip
    assert (last["entries"][0]["title"], last["more"]) == ("Moon Garden 9", False)
    assert site.asked[-1].path == "/list/new?page=3"


@needs_tools
def test_an_older_extension_reads_a_work_and_its_pages(runner: Runner, site: ComicSite) -> None:
    found = runner.run("older", {"do": "update", "work": WORK, "details": True, "chapters": True}).result
    assert (found["key"], found["title"], found["about"], found["authors"], found["tags"]) == (
        "/work/1", "Moon Garden 1", "A garden & its moon.", ["A. Writer"], ["Quiet", "Moon"],
    )  # fmt: skip
    assert (found["status"], found["rating"], found["viewer"], found["artists"]) == (1, 2, 4, None)
    first = found["chapters"][0]
    assert (first["key"], first["title"], first["number"], first["volume"], first["teams"], first["language"]) == (
        "/work/1/chapter/3", "Night 3", 3, None, ["Night Team"], "en",
    )  # fmt: skip
    assert first["published"] == 1709424000 and first["url"] == f"https://{HOST}/work/1/chapter/3"
    outcome = runner.run("older", {"do": "pages", "work": WORK, "chapter": CHAPTER, "most": 100})
    pages = outcome.result
    assert pages[0]["url"] == f"https://{HOST}/art/page/1.png"
    assert pages[0]["headers"] == {"referer": f"https://{HOST}/", "x-key": SECRET}
    assert pages[3] == {"image": 0} and pages[4] == {"text": "Thank you for reading."}
    link = runner.run("older", {"do": "link", "url": f"https://{HOST}/work/2"}).result
    assert link == {"work": "/work/2", "chapter": None, "listing": None}
    assert "older" in runner.run("older", {"do": "look"}).result["can"]


@needs_tools
def test_values_are_like_in_the_older_interface(runner: Runner) -> None:
    runner.run("older", {"do": "notify", "name": "own list"})
    # Kinds and numbers are exact, a list that was read twice changes only once, and "gone" is no value.
    assert runner.saved["said"] == ["text", "1993225236007now73out"]
    assert runner.saved["own list"] == ["texts", ["a", "b", "c"]]
    assert not runner.saved.get("gone")


@needs_tools
def test_an_older_extension_is_installed_and_read(
    veil: Application, browser: Browser, site: ComicSite
) -> None:
    use_tools(veil)
    folio_of(veil).context.settings.set("extensions", True)
    repository = browser.post(f"{API}repository", {"url": json.dumps({"source_lists": [REPO]})}).json["id"]
    reply = browser.post(f"{API}install", {"offers": [{"repository": repository, "id": "en.older"}]})
    job = finish(veil.jobs, reply.json["job"]["id"])
    assert job.state == "succeeded", job.error
    about = browser.get(f"{API}site?id=en.older").json
    assert [item["name"] for item in about["listings"]] == ["New", "Popular"]
    wanted = {"id": "en.older", "words": "garden 1", "page": 1}
    work = browser.post(f"{API}browse", wanted).json["works"][0]["id"]
    assert browser.post(f"{API}refresh", {"id": work}).json["fresh"] == 3
    chapter = browser.get(f"{API}work/{work}").json["list"][0]["id"]
    opened = browser.get(f"{API}open/{chapter}").json
    assert (len(opened["sizes"]), opened["texts"]) == (5, {"4": "Thank you for reading."}), opened
    for at in (0, 3):  # From the site, and one that the extension brought with it.
        page = browser.get(f"{API}page/{chapter}?at={at}&edge=0")
        assert page.status == 200 and page.body, page.json


# --- What a hostile older extension tries ---


@needs_tools
def test_an_older_extension_reaches_nothing_but_the_internet(runner: Runner, web: FakeWeb) -> None:
    web.pages["open.example/"] = Answer(body=b"hello")
    assert said(runner, "!get https://open.example/") == "all:hello"
    web.addresses |= {"home.example": [["192.168.1.1"]], "cloud.example": [["169.254.169.254"]], "self.example": [["127.0.0.1"]]}  # fmt: skip
    for name in ("home.example", "cloud.example", "self.example"):
        web.pages[name] = Answer(body=b"secret")
        web.pages[f"{name}.jump.example"] = Answer(302, {"Location": f"https://{name}/"})
        assert said(runner, f"!get https://{name}.jump.example/") == "nothing", name
        web.connections.clear()
        assert said(runner, f"!get https://{name}/") == "nothing", name
        assert web.connections == []
    seen: list[str] = []
    with Listener(seen) as port:
        for url in (f"http://127.0.0.1:{port}/", f"https://localhost:{port}/", "https://[::1]/", "file:///etc/passwd"):  # fmt: skip
            assert said(runner, f"!get {url}") == "nothing", url
    assert seen == []


@needs_tools
@pytest.mark.parametrize("order", ["!spin", "!keep"])
def test_endless_older_work_is_ended(runner: Runner, monkeypatch: pytest.MonkeyPatch, order: str) -> None:
    before = time.monotonic()
    with monkeypatch.context() as short, pytest.raises(Refusal) as caught:
        short.setattr(engines, "MAX_TURN", 4.0)
        said(runner, order)
    assert caught.value.kind == "crash" and time.monotonic() - before < 15
    assert said(runner, "!numbers") == "1"


@needs_tools
@pytest.mark.parametrize("order", ["!grow", "!long", "!outside", "!abort"])
def test_nonsense_of_an_older_extension_is_no_answer(runner: Runner, order: str) -> None:
    with pytest.raises(Refusal):
        said(runner, order)


@needs_tools
def test_an_older_extension_cannot_nest_values_without_end(runner: Runner) -> None:
    assert said(runner, "!json") == "-1"
    empty = runner.run("older", {"do": "search", "words": "!nest", "page": 1, "filters": []})
    assert empty.result["entries"] == []


@needs_tools
def test_older_programs_get_no_other_functions(runner: Runner) -> None:
    for group, name in (
        ("env", "sleep"),
        ("canvas", "new_context"),
        ("js", "context_create"),
        ("std", "exit"),
    ):
        with pytest.raises(Refusal):
            runner.engine.run(foreign_program(group, name), runner.visitor, {"do": "look", "saved": {}})
