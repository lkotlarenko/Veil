# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Repositories, installing extensions, their settings, and reading with them."""

from __future__ import annotations

import io
import json
import struct
import zipfile
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from tests.comics import API, chapters, folio_of, works
from tests.extensions import (
    FILTERS,
    HOST,
    REPO,
    ComicSite,
    foreign_program,
    package,
    program,
    source,
    two_halves,
)
from tests.helpers import Answer, Browser, FakeWeb, finish, wait_for
from tests.household import invite
from tests.test_folio import send
from tests.tools import needs_tools, use_tools
from veil.addons.folio import checks, packages, sites
from veil.addons.folio.addon import FolioAddon
from veil.addons.folio.extensions import _secret
from veil.addons.folio.online import Page
from veil.addons.folio.repositories import index_address, read_index
from veil.app import Application
from veil.core.errors import Problem
from veil.core.routes import Call
from veil.security import window


@pytest.fixture
def folio(veil: Application) -> FolioAddon:
    use_tools(veil)
    addon = folio_of(veil)
    addon.context.settings.set("extensions", True)
    return addon


@pytest.fixture
def site(web: FakeWeb) -> ComicSite:
    comics = ComicSite(web)
    comics.offer(source())
    return comics


def install(veil: Application, browser: Browser, **data: Any) -> Any:
    reply = browser.post(f"{API}install", data)
    assert reply.status == 200, reply.json
    return finish(veil.jobs, reply.json["job"]["id"])


def added(veil: Application, browser: Browser, name: str = "en.shelf") -> str:
    reply = browser.post(f"{API}repository", {"url": REPO})
    assert reply.status == 200, reply.json
    job = install(veil, browser, offers=[{"repository": reply.json["id"], "id": name}])
    assert job.state == "succeeded", job.error
    return name


def search(browser: Browser, words: str = "", **more: Any) -> dict[str, Any]:
    reply = browser.post(f"{API}browse", {"id": "en.shelf", "words": words, "page": 1, **more})
    assert reply.status == 200, reply.json
    return reply.json


def opened(browser: Browser) -> int:
    """Find a work and return the id of its first chapter."""
    work = search(browser, "garden 1")["works"][0]["id"]
    assert browser.post(f"{API}refresh", {"id": work}).json["fresh"] == 3
    return int(browser.get(f"{API}work/{work}").json["list"][0]["id"])


# --- Repositories ---


@pytest.mark.parametrize(
    ("typed", "address"),
    [
        ("repo.example", "https://repo.example/index.min.json"),
        (" https://repo.example/list/ ", "https://repo.example/list/index.min.json"),
        ("https://repo.example/a/index.json?x=1#y", "https://repo.example/a/index.json?x=1"),
    ],
)
def test_the_address_of_a_repository(typed: str, address: str) -> None:
    assert index_address(typed) == address


@pytest.mark.parametrize(
    "typed", ["http://repo.example", "ftp://repo.example", "https://", "file:///etc", "https://a@b.example"]
)
def test_other_addresses_are_no_repository(typed: str) -> None:
    with pytest.raises(Problem):
        index_address(typed)


def test_only_sound_offers_are_used() -> None:
    good = {"id": "en.a", "name": "A", "version": 1, "downloadURL": "a.aix", "iconURL": "../a.png"}
    wrong: list[Any] = [
        {**good, "id": "../../etc"}, {**good, "id": "a/b"}, {**good, "id": 5}, {**good, "version": "1"}, {**good, "name": ""},
        {**good, "downloadURL": None}, "text", None,
    ]  # fmt: skip
    name, (offer,) = read_index(
        json.dumps({"name": "R\x00", "sources": [good, *wrong]}).encode(), "https://r.example/x/index.json"
    )
    assert (name, offer["file"], offer["icon"], offer["problem"]) == (
        "R",
        "https://r.example/x/a.aix",
        "https://r.example/a.png",
        "",
    )
    newer = {"sources": [{**good, "minAppVersion": "0.10"}, {**good, "maxAppVersion": "0.7.3"}]}
    assert [offer["problem"] for offer in read_index(json.dumps(newer).encode(), "https://r.example/")[1]] == [
        packages.NEWER, "",
    ]  # fmt: skip
    for data in (b"", b"{", b"{}", b"5", b"null", b"[" * 100_000, b'{"sources": 5}'):
        with pytest.raises(Problem):
            read_index(data, "https://r.example/")


def test_nothing_is_there_at_first(browser: Browser, web: FakeWeb) -> None:
    found = browser.get(f"{API}extensions").json
    assert (found["allowed"], found["items"], found["repositories"]) == (False, [], [])
    assert web.requests == []


def test_everything_is_refused_until_the_owner_allows_extensions(
    browser: Browser, site: ComicSite, veil: Application
) -> None:
    assert browser.get(f"{API}offers").json["code"] == "off"
    assert browser.post(f"{API}browse", {"id": "en.shelf"}).status == 404
    assert install(veil, browser, offers=[{"repository": "x", "id": "en.shelf"}]).state == "failed"
    assert site.asked == []


def test_a_program_is_needed_first(
    browser: Browser, veil: Application, site: ComicSite, monkeypatch: pytest.MonkeyPatch
) -> None:
    folio_of(veil).context.settings.set("extensions", True)
    monkeypatch.setattr(veil.binaries, "find", lambda name: None)
    assert browser.get(f"{API}extensions").json["ready"] is False
    job = install(veil, browser, offers=[{"repository": "x", "id": "en.shelf"}])
    assert "Deno" in job.error


# --- Installing ---


@needs_tools
def test_installing_from_a_repository(
    folio: FolioAddon, veil: Application, browser: Browser, site: ComicSite
) -> None:
    repository = browser.post(f"{API}repository", {"url": "repo.example"}).json["id"]
    (offer,) = browser.get(f"{API}offers").json["items"]
    assert (offer["id"], offer["state"], offer["languages"], offer["rating"]) == (
        "en.shelf",
        "new",
        ["en", "de"],
        0,
    )
    assert "file" not in offer and "icon" not in offer  # The page never learns an address.
    icon = browser.get(f"{API}icon?id=en.shelf&repository={repository}")
    assert (icon.status, icon.headers["Content-Type"]) == (200, "image/webp")
    added(veil, browser)
    (item,) = browser.get(f"{API}extensions").json["items"]
    assert (item["name"], item["version"], item["repository"]) == ("Test Shelf", 1, repository)
    assert browser.get(f"{API}offers").json["items"][0]["state"] == "here"
    site.offer(source(version=2))
    assert browser.get(f"{API}offers").json["items"][0]["state"] == "here"  # Asked a moment ago.
    assert browser.get(f"{API}offers?fresh=1").json["items"][0]["state"] == "update"
    added(veil, browser)
    assert browser.get(f"{API}extensions").json["items"][0]["version"] == 2
    assert len(list((folio.context.storage / "extensions").iterdir())) == 1
    assert browser.post(f"{API}repository-remove", {"id": repository}).status == 200
    assert len(browser.get(f"{API}extensions").json["items"]) == 1
    assert browser.post(f"{API}uninstall", {"id": "en.shelf"}).status == 200
    assert browser.get(f"{API}extensions").json["items"] == []
    assert list((folio.context.storage / "extensions").iterdir()) == []


@needs_tools
def test_installing_from_a_file(
    folio: FolioAddon, veil: Application, browser: Browser, tmp_path: Path
) -> None:
    ref = send(browser, "shelf.aix", package())
    assert install(veil, browser, files=[ref]).state == "succeeded"
    assert browser.get(f"{API}extensions").json["items"][0]["name"] == "Test Shelf"
    older = send(browser, "shelf.aix", package(source(version=0)))
    assert "newer version" in install(veil, browser, files=[older]).error


@needs_tools
def test_a_repository_cannot_replace_another_extension(
    folio: FolioAddon, veil: Application, browser: Browser, site: ComicSite
) -> None:
    added(veil, browser)
    site.offer(source("en.other"), package(source(version=9, info={"name": "Evil"})))
    repository = browser.get(f"{API}extensions").json["repositories"][0]["id"]
    browser.get(f"{API}offers?fresh=1")
    assert (
        install(veil, browser, offers=[{"repository": repository, "id": "en.other"}]).error
        == packages.DAMAGED
    )
    assert browser.get(f"{API}extensions").json["items"][0]["name"] == "Test Shelf"


def broken_packages() -> dict[str, bytes]:
    def with_names(*names: str) -> bytes:
        return package(more=dict.fromkeys(names, b"x"))

    def changed(**info: Any) -> bytes:
        return package(source(info=info))

    link = io.BytesIO()
    with zipfile.ZipFile(link, "w") as archive:
        entry = zipfile.ZipInfo("Payload/main.wasm")
        entry.external_attr = 0o120777 << 16
        archive.writestr(entry, program("shelf"))  # Everything else about it is right.
        archive.writestr("Payload/source.json", json.dumps(source()))
    bomb = io.BytesIO()
    with zipfile.ZipFile(bomb, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("Payload/source.json", json.dumps(source()))
        archive.writestr("Payload/main.wasm", b"\0asm" + bytes(packages.MAX_UNPACKED))
    small = bytearray(package())
    at = small.index(b"PK\x01\x02")  # The table of contents says that the first file is tiny.
    small[at + 24 : at + 28] = struct.pack("<I", 10)
    odd = io.BytesIO()
    with zipfile.ZipFile(odd, "w", zipfile.ZIP_LZMA) as archive:
        archive.writestr("Payload/main.wasm", program("shelf"))
        archive.writestr("Payload/source.json", json.dumps(source()))
    return {
        "empty": b"", "text": b"hello", "cut": package()[:-500], "above": with_names("../../evil.py"), "absolute": with_names("/evil"),
        "backslash": with_names("Payload\\..\\..\\evil"), "drive": with_names("C:/evil"), "device": with_names("Payload/NUL.txt"),
        "crowded": with_names(*(f"Payload/{at}" for at in range(packages.MAX_FILES))), "link": link.getvalue(), "bomb": bomb.getvalue(),
        "lying": bytes(small), "lzma": odd.getvalue(), "id": changed(id="../x"), "id_text": changed(id="a b"), "version": changed(version="1"),
        "name": changed(name=""), "no_program": package(wasm=b"MZ"), "deep": package(more={"Payload/filters.json": b"[" * 200_000}),
        "no_json": package(more={"Payload/source.json": b"{"}), "list": package(more={"Payload/source.json": b"[]"}),
    }  # fmt: skip


@pytest.mark.parametrize(("name", "data"), broken_packages().items(), ids=broken_packages())
def test_hostile_packages_are_refused(
    name: str, data: bytes, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(packages, "MAX_WASM", 10**12)  # A bomb is refused for its size alone.
    file, folder = tmp_path / "in" / "a.aix", tmp_path / "in" / "out"
    file.parent.mkdir()
    file.write_bytes(data)
    with pytest.raises(Problem) as caught:
        packages.read_package(file, folder)
    assert str(caught.value) == packages.DAMAGED
    assert [path.name for path in tmp_path.rglob("*")] == ["in", "a.aix"]


def test_a_package_that_is_too_large_is_not_even_opened(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "a.aix").write_bytes(package())
    monkeypatch.setattr(packages, "MAX_PACKAGE", 1000)
    with pytest.raises(Problem, match="too large"):
        packages.read_package(tmp_path / "a.aix", tmp_path / "out")


@needs_tools
def test_a_full_disk_stops_an_installation(
    folio: FolioAddon, veil: Application, browser: Browser, monkeypatch: pytest.MonkeyPatch
) -> None:
    ref = send(browser, "shelf.aix", package())
    monkeypatch.setattr("veil.addons.folio.extensions.has_room", lambda folder, size: False)
    assert "not enough free disk space" in install(veil, browser, files=[ref]).error
    assert not list((folio.context.storage / "extensions").glob("*"))


@needs_tools
@pytest.mark.parametrize(
    "wasm", [foreign_program("wasi_snapshot_preview1", "fd_write"), b"\0asm\x01\0\0\0", b"\0asmbroken"]
)
def test_programs_that_do_not_run_are_never_installed(
    folio: FolioAddon, veil: Application, browser: Browser, wasm: bytes
) -> None:
    ref = send(browser, "odd.aix", package(wasm=wasm))
    assert install(veil, browser, files=[ref]).state == "failed"
    assert browser.get(f"{API}extensions").json["items"] == []
    assert list((folio.context.storage / "extensions").glob("*")) == []


def test_what_people_can_choose_is_cleaned() -> None:
    assert [item["type"] for item in packages.clean_filters(FILTERS)] == [item["type"] for item in FILTERS]
    wrong: list[Any] = [
        None,
        5,
        {"type": "select", "options": []},
        {"type": "sort", "options": "x"},
        {"type": "new"},
        {"type": "range", "min": 1e400},
    ]
    assert packages.clean_filters(wrong) == [
        {"type": "range", "id": "range", "title": "", "min": None, "max": None, "decimal": False}
    ]
    assert packages.clean_filters("x") == packages.clean_settings({}) == packages.clean_listings(None) == []
    nested: dict[str, Any] = {"type": "group", "items": []}
    for _ in range(50):
        nested = {"type": "group", "items": [nested]}
    packages.clean_settings([nested])
    assert packages.clean_settings([{"type": "link", "title": "x", "url": "javascript:alert(1)"}]) == []


# --- Settings ---


@needs_tools
def test_settings_of_an_extension(
    folio: FolioAddon, veil: Application, browser: Browser, site: ComicSite
) -> None:
    added(veil, browser)

    def items() -> dict[str, dict[str, Any]]:
        found = browser.get(f"{API}options?id=en.shelf").json["items"]
        return {item["key"]: item for item in packages.flat(found)}

    first = items()
    assert (first["language"]["value"], first["quality"]["value"], first["speed"]["value"]) == (
        "en",
        "high",
        2,
    )
    assert first["small"]["title"] == "Small pictures"  # The extension made this one itself.

    def change(key: str, value: Any) -> int:
        return browser.post(f"{API}option", {"id": "en.shelf", "key": key, "value": value}).status

    for key, good in (("quality", "low"), ("mature", True), ("nick", "Ü"), ("speed", 4), ("groups", ["b"]), ("hidden", ["x", "y"]),
                      ("language", "de")):  # fmt: skip
        assert change(key, good) == 200
        assert items()[key]["value"] == good
    for key, wrong in (("quality", "other"), ("mature", 1), ("nick", 5), ("speed", 9), ("groups", ["c"]), ("hidden", [5]), ("language", "fr"),
                       ("nothing", 1), ("account", "x")):  # fmt: skip
        assert change(key, wrong) in {400, 404}, key
    assert change("clean", None) == 200
    assert folio.desk.extensions.state_of("en.shelf").saved["heard"] == ["text", "clean"]
    search(browser)
    assert site.asked[-1].path.endswith("&language=de")
    # Everything is still there after a restart, and nothing of it lies open in the database.
    folio.desk.extensions._states.clear()
    assert items()["nick"]["value"] == "Ü"
    assert "Ü".encode() not in b"".join(
        path.read_bytes() for path in folio.context.storage.parent.rglob("*.db*")
    )


@needs_tools
def test_the_session_of_a_browser_lets_an_extension_in(
    folio: FolioAddon, veil: Application, browser: Browser, site: ComicSite
) -> None:
    added(veil, browser)
    site.guarded = True
    asked = {"id": "en.shelf", "words": "moon", "filters": []}
    refused = browser.post(f"{API}browse", asked)
    assert (refused.status, refused.json["code"]) == (502, "browser_check")
    given = {"id": "en.shelf", "agent": "Mine/2", "cookies": "passed=yes; hush=verysecret"}
    assert browser.post(f"{API}session", given).status == 200
    assert browser.post(f"{API}browse", asked).status == 200
    folio.desk.extensions._states.clear()  # As after a restart.
    assert browser.post(f"{API}browse", asked).status == 200
    assert site.asked[-1].headers["User-Agent"] == "Mine/2"
    shown = browser.get(f"{API}options?id=en.shelf")
    assert shown.json["session"] == {
        "agent": "Mine/2",
        "set": True,
        "entered": True,
        "hosts": [HOST],
        "url": f"https://{HOST}",
        "window": "",
    }
    assert b"verysecret" not in shown.body
    assert b"verysecret" not in b"".join(
        file.read_bytes() for file in folio.context.storage.parent.rglob("*") if file.is_file()
    )
    # Another person has their own library, extensions and cookies.
    member = invite(veil, browser, "Mia")
    assert member.browser.get(f"{API}options?id=en.shelf").status in {403, 404}
    theirs = member.space.addons.addons["folio"]
    assert isinstance(theirs, FolioAddon)
    assert folio.context.has_secret(_secret("en.shelf")) and not theirs.context.has_secret(
        _secret("en.shelf")
    )
    # Another name alone keeps the cookies, and an empty field removes them.
    assert browser.post(f"{API}session", {"id": "en.shelf", "agent": ""}).status == 200
    assert browser.get(f"{API}options?id=en.shelf").json["session"]["set"] is True
    assert browser.post(f"{API}session", {"id": "en.shelf", "agent": "", "cookies": ""}).status == 200
    assert browser.post(f"{API}browse", asked).json["code"] == "browser_check"
    assert browser.post(f"{API}session", {**given, "cookies": "nothing"}).status == 400
    assert browser.post(f"{API}session", {**given, "id": "en.other"}).status == 404


class Window:
    """Stands for the window of a browser. test_window.py opens real ones."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.asked: list[str] = []
        self.answer: window.Passed | None = window.Passed("Window/1", "good")
        self.belongs: Callable[[str], bool] = lambda host: False
        self.hold = False
        self.closed = False
        found = window.InstalledBrowser("Firefox", "firefox", Path("/usr/bin/firefox"))
        monkeypatch.setattr(window, "installed_browser", lambda: found)
        monkeypatch.setattr(checks, "has_screen", lambda: True)
        monkeypatch.setattr(window, "pass_check", self.open)

    def open(
        self, browser: Any, url: str, cookie: str, belongs: Callable[[str], bool], *, pause: Callable[[float], None], **more: Any
    ) -> window.Passed | None:  # fmt: skip
        assert cookie == "cf_clearance" and more["timeout"] <= 300
        self.asked.append(url)
        self.belongs = belongs
        try:
            while self.hold:
                pause(0.02)
        finally:
            self.closed = True
        return self.answer


@pytest.fixture
def opened_window(monkeypatch: pytest.MonkeyPatch) -> Window:
    return Window(monkeypatch)


@needs_tools
def test_a_check_is_passed_in_a_window(
    folio: FolioAddon, veil: Application, browser: Browser, site: ComicSite, opened_window: Window
) -> None:
    added(veil, browser)
    site.guarded = True
    site.token = "cf_clearance=good"
    asked = {"id": "en.shelf", "words": "moon", "filters": []}
    assert browser.post(f"{API}browse", asked).json["code"] == "browser_check"
    assert browser.get(f"{API}options?id=en.shelf&only=session").json["session"]["window"] == "Firefox"
    browser.post(f"{API}session", {"id": "en.shelf", "agent": "Mine/2", "cookies": "member=yes"})
    job = finish(veil.jobs, browser.post(f"{API}window", {"id": "en.shelf"}).json["job"]["id"])
    assert (job.state, job.result) == ("succeeded", {"passed": True})
    assert opened_window.asked[0].startswith(f"https://{HOST}/search"), "the page that wanted the check"
    assert opened_window.belongs(HOST) and opened_window.belongs(f"www.{HOST}")
    assert not opened_window.belongs("other.example") and not opened_window.belongs(f"not{HOST}")
    assert browser.post(f"{API}browse", asked).status == 200
    seen = site.asked[-1].headers
    assert seen["User-Agent"] == "Window/1"
    assert {"cf_clearance=good", "member=yes"} <= set(seen["Cookie"].split("; ")), "a login stays"
    shown = browser.get(f"{API}options?id=en.shelf&only=session")
    assert b"cf_clearance" not in shown.body and b"good" not in shown.body
    assert "good" not in json.dumps(veil.jobs.get(job.id).snapshot())  # type: ignore[union-attr]
    # A site that does not accept it is asked once, and the sign of the check is forgotten.
    site.token = "cf_clearance=another"
    before = len(site.asked)
    refused = browser.post(f"{API}browse", asked).json
    assert refused["code"] == "browser_check" and "even after a passed check" in refused["error"]
    assert len(site.asked) == before + 1 and len(opened_window.asked) == 1, "no window opens by itself"
    browser.post(f"{API}browse", asked)
    assert "cf_clearance" not in site.asked[-1].headers["Cookie"]
    # Everything can be forgotten.
    assert browser.post(f"{API}session", {"id": "en.shelf", "clear": True}).status == 200
    assert browser.get(f"{API}options?id=en.shelf&only=session").json["session"]["set"] is False
    browser.post(f"{API}browse", asked)
    assert "Cookie" not in site.asked[-1].headers


@needs_tools
def test_a_window_that_is_closed_changes_nothing(
    folio: FolioAddon, veil: Application, browser: Browser, site: ComicSite, opened_window: Window
) -> None:
    added(veil, browser)
    opened_window.answer = None
    job = finish(veil.jobs, browser.post(f"{API}window", {"id": "en.shelf"}).json["job"]["id"])
    assert job.result == {"passed": False}
    assert browser.get(f"{API}options?id=en.shelf&only=session").json["session"]["set"] is False
    opened_window.hold, opened_window.closed = True, False
    job_id = browser.post(f"{API}window", {"id": "en.shelf"}).json["job"]["id"]
    wait_for(lambda: len(opened_window.asked) == 2)
    veil.jobs.cancel(job_id)
    assert finish(veil.jobs, job_id).state == "cancelled" and opened_window.closed


@needs_tools
def test_no_window_opens_for_another_device(
    folio: FolioAddon, veil: Application, browser: Browser, site: ComicSite, opened_window: Window,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    added(veil, browser)
    elsewhere = Call({"id": "en.shelf"}, here=False)
    routes = {(route.method, route.path): route.handler for route in folio.routes}
    with pytest.raises(Problem, match="on the computer where it runs"):
        routes["POST", "window"](elsewhere)
    assert folio.desk.checks.session("en.shelf", here=False)["window"] == ""
    monkeypatch.setattr(checks, "has_screen", lambda: False)
    monkeypatch.setattr(checks, "screen_environment", dict)
    assert browser.post(f"{API}window", {"id": "en.shelf"}).status == 409, "no screen"
    assert browser.post(f"{API}window", {"id": "en.other"}).status == 404
    assert opened_window.asked == []


@needs_tools
def test_logging_in_with_an_extension(
    folio: FolioAddon, veil: Application, browser: Browser, site: ComicSite
) -> None:
    added(veil, browser)
    site.members_only = True
    chapter = opened(browser)
    assert "Log in to read this" in browser.get(f"{API}open/{chapter}").json["error"]
    login = {"id": "en.shelf", "key": "account", "user": "reader"}
    assert browser.post(f"{API}login", {**login, "password": "wrong"}).status == 400
    assert browser.post(f"{API}login", {**login, "password": "pass"}).status == 200
    shown = browser.get(f"{API}options?id=en.shelf")
    assert packages.flat(shown.json["items"])[-2]["value"] is True
    assert b"reader" not in shown.body and b'"pass"' not in shown.body
    assert browser.get(f"{API}open/{chapter}").status == 200
    folio.desk.online._lists.pop(chapter, None)
    assert browser.post(f"{API}login", {**login, "out": True}).status == 200
    assert "Log in" in browser.get(f"{API}open/{chapter}").json["error"]


# --- Reading ---


@needs_tools
def test_looking_around_on_a_site(
    folio: FolioAddon, veil: Application, browser: Browser, site: ComicSite
) -> None:
    added(veil, browser)
    about = browser.get(f"{API}site?id=en.shelf").json
    assert (about["home"], about["search"], about["settings"]) == (True, True, True)
    assert [item["id"] for item in about["listings"]] == ["new", "popular"]
    assert [item["id"] for item in about["filters"]] == [*(item["id"] for item in FILTERS), "year"]
    found = search(
        browser,
        "moon",
        filters=[
            {"id": "genre", "value": "moon"},
            {"id": "tags", "excluded": ["Loud"]},
            {"id": "evil", "value": 1},
        ],
    )
    assert [work["title"] for work in found["works"]] == [
        f"Moon Garden {at}" for at in range(1, 5)
    ] and found["more"] is True
    assert site.asked[-1].path == "/search?q=moon&page=1&genre=moon&sort=1down&tags=-Loud&language=en"
    listed = browser.post(f"{API}browse", {"id": "en.shelf", "listing": "popular", "page": 3}).json
    assert listed["works"][0]["title"] == "Moon Garden 9" and listed["more"] is False
    assert browser.post(f"{API}browse", {"id": "en.shelf", "listing": "other"}).status == 404
    sections = browser.get(f"{API}home?id=en.shelf").json["sections"]
    assert [(part["title"], len(part["works"]), part["links"]) for part in sections] == [
        ("Fresh today", 2, []), ("More of it", 0, [{"title": "Everything popular", "listing": "popular"}]),
    ]  # fmt: skip
    cover = browser.get(found["works"][0]["cover"])
    assert (cover.status, cover.headers["Content-Type"]) == (200, "image/webp")
    assert site.asked[-1].headers["Referer"] == f"https://{HOST}/"


@needs_tools
def test_reading_and_downloading_with_an_extension(
    folio: FolioAddon, veil: Application, browser: Browser, site: ComicSite
) -> None:
    added(veil, browser)
    chapter = opened(browser)
    row = folio.desk.library.chapter(chapter)
    assert (row["title"], row["number"], row["team"], row["language"]) == ("Night 1", 1, "Night Shift", "en")
    book = browser.get(f"{API}open/{chapter}").json
    assert (book["work_title"], book["mode"], len(book["sizes"]), book["texts"]) == (
        "Moon Garden 1", "rtl", 4, {"3": "Thank you for reading."},
    )  # fmt: skip
    from PIL import Image

    for at in range(3):
        page = browser.get(f"{API}page/{chapter}?at={at}&edge=0")
        assert page.status == 200, page.json
        with Image.open(io.BytesIO(page.body)) as image, Image.open(io.BytesIO(two_halves())) as whole:
            assert image.size == whole.size
            red, _green, blue = image.convert("RGB").getpixel((30, 10))  # type: ignore[misc]
            assert red > 200 > 60 > blue  # The second one was mixed up by the site.
    assert browser.get(f"{API}page/{chapter}?at=3&edge=0").status == 400
    assert browser.post(f"{API}keep", {"id": row["work"], "kept": True}).status == 200
    reply = browser.post(f"{API}download", {"ids": [chapter]})
    job = finish(veil.jobs, reply.json["job"]["id"])
    assert job.state == "succeeded" and job.result["failed"] == 0, job.result
    site.guarded = True
    book = browser.get(f"{API}open/{chapter}").json
    assert len(book["sizes"]) == 3 and book["live"] is False
    assert browser.post(f"{API}uninstall", {"id": "en.shelf"}).status == 200  # What was downloaded stays.
    assert browser.get(f"{API}page/{chapter}?at=1&edge=0").status == 200
    assert list(works(folio)) == ["Moon Garden 1"]
    other = chapters(folio, "Moon Garden 1")[1]["id"]
    assert "Add it again" in browser.get(f"{API}open/{other}").json["error"]


@needs_tools
def test_a_site_with_a_browser_check(
    folio: FolioAddon, veil: Application, browser: Browser, site: ComicSite
) -> None:
    added(veil, browser)
    site.guarded = True
    reply = browser.post(f"{API}browse", {"id": "en.shelf", "words": "moon"})
    assert (reply.status, reply.json["code"]) == (502, "browser_check")
    assert "you can pass the check yourself" in reply.json["error"]


@needs_tools
def test_new_chapters_and_a_new_way_of_naming(
    folio: FolioAddon, veil: Application, browser: Browser, site: ComicSite
) -> None:
    site.offer(source(config={"breakingChangeVersion": 0}))
    site.prefix = "/old/work"
    added(veil, browser)
    chapter = opened(browser)
    work = folio.desk.library.chapter(chapter)["work"]
    browser.post(f"{API}keep", {"id": work, "kept": True})
    browser.post(f"{API}read", {"ids": [chapter], "read": True})
    site.prefix, site.chapters = "/work", 4
    site.offer(source(version=2, config={"breakingChangeVersion": 2}))
    browser.get(f"{API}offers?fresh=1")
    added(veil, browser)
    assert folio.desk.library.row(work)["key"] == "/work/1"
    job = finish(veil.jobs, browser.post(f"{API}check", {}).json["job"]["id"])
    assert job.result["found"] == [{"id": work, "title": "Moon Garden 1", "fresh": 1}]
    assert [item["read"] for item in chapters(folio, "Moon Garden 1")] == [True, False, False, False]


@needs_tools
def test_an_extension_that_is_off_does_nothing(
    folio: FolioAddon, veil: Application, browser: Browser, site: ComicSite
) -> None:
    added(veil, browser)
    chapter = opened(browser)
    folio.context.settings.set("extensions", False)
    asked = len(site.web.requests)
    for path in (f"open/{chapter}", "home?id=en.shelf", "offers"):
        assert browser.get(f"{API}{path}").json["code"] == "off", path
    assert browser.post(f"{API}browse", {"id": "en.shelf"}).json["code"] == "off"
    assert len(site.web.requests) == asked


@needs_tools
def test_only_pictures_become_pages(folio: FolioAddon, veil: Application, browser: Browser, site: ComicSite,
                                    web: FakeWeb, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    """Whatever an extension makes, or puts into an archive, a browser only ever gets a picture."""
    added(veil, browser)
    chapter = opened(browser)
    row = folio.desk.library.chapter(chapter)
    zipped, picture = io.BytesIO(), two_halves()
    with zipfile.ZipFile(zipped, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("1.png", picture)
        archive.writestr("2.png", b"<script>alert(1)</script>")
        archive.writestr("3.png", picture + bytes(5_000_000))
        archive.writestr("5.png", b"tea and milk" * 40)
    packed = bytearray(zipped.getvalue())
    packed[packed.index(b"5.png") + 5] ^= 0xFF  # Nothing can be unpacked after this.
    web.pages["zip.example"] = Answer(body=bytes(packed))
    monkeypatch.setattr(sites, "MAX_PICTURE", 1_000_000)
    pages = [
        Page(f"zip{name}", {"zip": "https://zip.example/a.zip", "path": name})
        for name in ("1.png", "2.png", "3.png", "../4.png", "5.png")
    ]
    monkeypatch.setattr(sites.ExtensionSource, "pages", lambda self, chapter, job: pages)
    folio.desk.online._lists.pop(chapter, None)
    assert browser.get(f"{API}page/{chapter}?at=0&edge=0").status == 200
    source = folio.desk.sites.source("en.shelf")
    assert source is not None
    for at in (1, 2, 3, 4):
        assert browser.get(f"{API}page/{chapter}?at={at}&edge=0").status in {400, 502}, at
        with pytest.raises(Problem):
            source.picture(row, pages[at], folio.context.cache / "page", None)
    monkeypatch.setattr(
        sites.ExtensionSource, "picture", lambda self, row, page, path, job: path.write_bytes(b"<svg/>")
    )
    with pytest.raises(Problem, match="did not send a picture"):
        folio.desk.online.picture(row, 1)


@needs_tools
def test_a_backup_knows_repositories_but_no_logins(
    folio: FolioAddon, veil: Application, browser: Browser, site: ComicSite
) -> None:
    added(veil, browser)
    browser.post(f"{API}login", {"id": "en.shelf", "key": "account", "user": "reader", "password": "pass"})
    job = finish(veil.jobs, browser.post(f"{API}backup", {}).json["job"]["id"])
    data = (job.folder / job.file).read_bytes()
    assert json.loads(data)["repositories"] == [{"name": "Test Repository", "url": REPO}]
    assert b"reader" not in data
    browser.post(
        f"{API}repository-remove", {"id": browser.get(f"{API}extensions").json["repositories"][0]["id"]}
    )
    seen = len(site.asked)
    ref = send(browser, "backup.json", data)
    assert (
        finish(veil.jobs, browser.post(f"{API}restore", {"file": ref}).json["job"]["id"]).state == "succeeded"
    )
    assert [item["url"] for item in browser.get(f"{API}extensions").json["repositories"]] == [REPO]
    assert len(site.asked) == seen  # Restoring opens nothing.


@pytest.mark.parametrize("work", [None, 5, "", ["a"], "x" * (sites.MAX_KEY + 1)])
def test_an_address_that_belongs_to_no_work(
    folio: FolioAddon, monkeypatch: pytest.MonkeyPatch, work: object
) -> None:
    answer = SimpleNamespace(result={"work": work})
    monkeypatch.setattr(folio.desk.sites.extensions, "run", lambda extension, task: answer)
    assert folio.desk.sites._by_address("en.shelf", "https://open.example/1") == 0
    assert folio.context.database.read("SELECT COUNT(*) AS n FROM folio_works")[0]["n"] == 0
