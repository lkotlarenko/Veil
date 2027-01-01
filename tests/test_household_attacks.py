# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Anna has something in every part of Veil. Ben, who is logged in as well, tries everything to get it, and so do strangers.

These tests go through all routes that exist. A new route is tested as soon as it is there.
"""

from __future__ import annotations

import asyncio
import itertools
import json
import re
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest

from tests.books import epub
from tests.files import picture
from tests.helpers import Browser, FakeWeb, definition, finish, wait_for
from tests.household import Person, invite, open_folders
from tests.pdfs import pages as empty_pages
from veil.addons.booru.addon import BooruAddon
from veil.addons.gallery.addon import GalleryAddon
from veil.app import Application
from veil.core.errors import Problem
from veil.security.outbound import OutboundError
from veil.security.service_client import service_address
from veil.space import Space
from veil.web.endpoints import all_endpoints
from veil.web.exchange import Endpoint

PLAN = {"kind": "times", "times": [{"at": "08:00", "amount": 1}], "days": {"kind": "all"}, "from": "2026-03-01", "until": ""}  # fmt: skip
SECRET = "Pomegranate"  # In everything that Anna has.
# They belong to the computer. Whoever adds a route here or to the list below decides who may use it.
OF_THE_COMPUTER = {
    "POST /api/folders", "POST /api/network", "POST /api/port", "POST /api/certificate/own", "POST /api/certificate/own/remove",
    *(f"POST /api/users/{name}" for name in ("create", "change", "invite", "switch", "folders", "together", "delete")), "GET /api/users",
    *(f"POST /api/programs/{name}" for name in ("install", "remove", "look", "previous")),
    "GET /api/diagnostics/faults", "POST /api/diagnostics/faults/clear", "GET /api/computer", "GET /api/computer/now", *(f"POST /api/computer/{name}" for name in ("settings", "rest", "pin")),
    "GET /api/update", *(f"POST /api/update/{name}" for name in ("look", "regularly", "install", "dismiss")),
    "GET /api/startup", "POST /api/startup", "POST /api/icon", "GET /api/tunnel", "POST /api/tunnel", "POST /api/tunnel/pairing", "GET /api/desktop-icon", "POST /api/desktop-icon", "POST /api/quit", "POST /api/restart", "POST /api/uninstall",
    "GET /api/services", "POST /api/services", "POST /api/services/test", "POST /api/services/remove",
    "POST /api/backup/plan", "POST /api/backup/send", "GET /api/backup/snapshots", "GET /api/backup/snapshots/{name}",
    "GET /api/community", "GET /api/community/safety", "POST /api/community/permission", "POST /api/community/quarantine", *(f"POST /api/community/{name}" for name in (
        "allow", "discover", "offers", "repositories", "repositories/remove", "install", "file", "file/install", "retry", "remove", "forget")),
    "GET /api/diagnostics", *(f"POST /api/diagnostics/{name}" for name in ("seen", "clear", "report", "start")),
    "GET /api/studio", "POST /api/studio/check", "POST /api/studio/starter", "POST /api/studio/entry",
}  # fmt: skip
FOR_EVERYBODY = {
    "GET /api/health", "GET /api/session", "POST /api/setup", "POST /api/setup/link", "POST /api/login", "POST /api/join",
    "POST /api/password/reset", "POST /api/password/reset/link", "POST /api/pair",
}  # fmt: skip
# They end the session that makes the requests, or never end themselves.
LEFT_OUT = re.compile(r"/api/(logout|logout-all|password|events|join|login|setup.*|pair|password/.*)")


def named(endpoint: Endpoint) -> str:
    return f"{endpoint.method} {endpoint.path}"


def ask(browser: Browser, endpoint: Endpoint, value: Any = "x", body: Any = None) -> Any:
    path = re.sub(r"\{[^}]+\}", str(value), endpoint.path)
    if endpoint.method == "GET":
        return browser.get(path)
    if endpoint.upload:
        headers: dict[str, str | None] = {"Content-Type": "application/octet-stream", "Content-Length": "1"}
        return browser.send("POST", path, b"x", headers)
    return browser.post(path, body)


@pytest.fixture
def anna(veil: Application, browser: Browser, gallery: GalleryAddon, tmp_path: Path) -> Person:
    """Anna uses everything."""
    person = invite(veil, browser, f"{SECRET} Anna")
    (tmp_path / "media" / f"{SECRET}.png").write_bytes(picture(5))
    open_folders(browser, person, {tmp_path / "media": True})
    use(person, tmp_path)
    return person


@pytest.fixture
def ben(veil: Application, browser: Browser) -> Person:
    return invite(veil, browser, "Ben", "green")


def use(person: Person, tmp_path: Path) -> None:
    browser, space = person.browser, person.space

    def post(path: str, body: Any) -> Any:
        reply = browser.post(f"/api/{path}", body)
        assert reply.status == 200, (path, reply.body)
        if job := reply.json.get("job"):
            assert finish(space.jobs, job["id"]).state == "succeeded"
        return reply.json

    def upload(data: bytes, name: str) -> str:
        headers: dict[str, str | None] = {"Content-Type": "application/octet-stream", "Content-Length": str(len(data)), "X-Veil-Name": name}  # fmt: skip
        reply = browser.send("POST", "/api/files/upload", data, headers)
        assert reply.status == 200, reply.body
        return str(reply.json["file"]["ref"])

    post("addons/gallery/scan", {})
    post("addons/gallery/albums/new", {"name": f"{SECRET} album"})
    post("addons/notes/save", {"title": f"{SECRET} note", "body": f"{SECRET} body", "tags": [SECRET]})
    post("addons/cards/deck", {"name": f"{SECRET} deck"})
    space.database.write("INSERT INTO cards_media VALUES (?, ?, ?, 'image/png', ?, '', 1)", "a" * 32, f"{SECRET}.png", f"{SECRET}.png", 5)  # fmt: skip
    (space.folders.files / "cards").mkdir(parents=True, exist_ok=True)
    (space.folders.files / "cards" / ("a" * 32)).write_bytes(SECRET.encode())
    post("addons/meds/save", {"name": f"{SECRET} pill", "strength": 5, "unit": "mg", "form": "tablet", "colour": "blue", "note": "", "stock": None, "low": 0, "remind": True, "plan": PLAN})  # fmt: skip
    post("addons/calendar/save", {"calendar": 1, "title": f"{SECRET} event", "start": "2026-12-24T09:00", "finish": "2026-12-24T10:00"})  # fmt: skip
    shown = post("addons/docs/pictures", {"files": [upload(picture(2), "letterhead.png")]})["pictures"][0]
    letter = post("addons/docs/save", {"title": f"{SECRET} letter", "blocks": [{"t": "p", "r": [f"{SECRET} words"]}, {"t": "img", "src": shown["id"]}]})["document"]  # fmt: skip
    post("addons/docs/versions/keep", {"id": letter["id"], "name": f"{SECRET} version"})
    post("addons/docs/open", {"files": [upload(empty_pages((100, 100)), f"{SECRET}.pdf")]})
    post(
        "addons/docs/signatures/keep",
        {"lines": [[[0, 0], [1, 1]]], "w": 90, "h": 30, "c": "000000", "width": 2},
    )
    post("addons/tunes/playlist/save", {"name": f"{SECRET} songs", "songs": []})
    post("addons/books/take", {"files": [upload(epub(title=f"{SECRET} book"), "book.epub")]})
    post("addons/books/shelf/save", {"name": f"{SECRET} shelf"})
    post("themes", {"theme": {"name": f"{SECRET} sea", "accent": "#0088aa", "surface": "#ffffff", "raised": "#eeeeee", "text": "#111111",
                    "roundness": 100, "density": "comfortable", "contrast": "normal"}})  # fmt: skip
    post("addons/text/pattern", {"name": f"{SECRET} pattern", "pattern": SECRET, "instead": "", "tags": [SECRET], "exact": False, "dot": False})  # fmt: skip
    for name in ("feeds/sources", "kana/state"):
        assert browser.get(f"/api/addons/{name}").status == 200
    space.database.write("INSERT INTO kana_things VALUES (?, 1, 5)", SECRET)
    space.database.write("INSERT INTO feeds_folders VALUES (1, ?)", SECRET)
    space.database.write("INSERT INTO feeds_feeds (id, address, title, folder, added) VALUES (1, ?, ?, 1, 1)", f"https://news.example/{SECRET}", SECRET)  # fmt: skip
    space.database.write(
        "INSERT INTO feeds_items (id, feed, key, title, author, link, excerpt, files, published, added, seen, mark, starred)"
        " VALUES (1, 1, 'a', ?, '', '', ?, '[]', 1, 1, 1, '', 1)", SECRET, SECRET)  # fmt: skip
    space.database.write("INSERT INTO feeds_texts VALUES (1, ?, ?, '[]')", SECRET, SECRET)
    post("home", {"greeting": "own", "title": f"{SECRET} home"})
    upload(picture(1), f"{SECRET}.png")
    space.notifications.settings.set("on", True)
    space.secrets.set("tool/booru/key", f"{SECRET} key")
    post("backup/make", {"files": [], "encrypted": False, "passphrase": ""})


def everything(space: Space) -> str:
    """All that is in the database of somebody, except for when something was looked at."""
    lines = []
    for row in space.database.read("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name"):
        for values in space.database.read(f"SELECT * FROM {row['name']}"):  # noqa: S608 - names of our own tables
            lines.append(f"{row['name']} {tuple(values)!r}")
    return "\n".join(sorted(lines))


def files_of(space: Space) -> dict[str, int]:
    return {str(path): path.stat().st_size for path in space.folders.files.rglob("*") if path.is_file()}


def strings(value: Any) -> Iterator[Any]:
    if isinstance(value, dict):
        for item in value.values():
            yield from strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from strings(item)
    elif isinstance(value, str | int) and not isinstance(value, bool):
        yield value


def known_ids(person: Person) -> list[Any]:
    """Everything that could be the name of something of this person, from the answers and from the database."""
    found: dict[Any, None] = {}
    for endpoint in all_endpoints(person.space):
        if endpoint.method == "GET" and "{" not in endpoint.path and not LEFT_OUT.fullmatch(endpoint.path):
            reply = person.browser.get(endpoint.path)
            if reply.status == 200 and "json" in reply.headers.get("Content-Type", ""):
                found |= dict.fromkeys(strings(reply.json))
    for row in person.space.database.read("SELECT name FROM sqlite_master WHERE type = 'table'"):
        for values in person.space.database.read(f"SELECT * FROM {row['name']} LIMIT 20"):  # noqa: S608
            found |= dict.fromkeys(value for value in tuple(values) if isinstance(value, str))
    usual = [value for value in found if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_.-]{12,200}", value)]  # fmt: skip
    return [*dict.fromkeys(usual), 1, 2]


def own_ids(person: Person, other: Person) -> list[Any]:
    """Names of things that only this person has. What both know, such as the tools for Chat, belongs to Veil.
    Trying that, too, would be thousands of requests that prove nothing."""
    common = {value for value in known_ids(other) if isinstance(value, str)}
    return [value for value in known_ids(person) if value not in common]


# --- Who may use which route ---


def test_every_route_belongs_to_somebody(veil: Application) -> None:
    endpoints = all_endpoints(veil.own)
    assert {named(item) for item in endpoints if item.owner} == OF_THE_COMPUTER
    assert {named(item) for item in endpoints if item.public} == FOR_EVERYBODY


def test_a_member_gets_nothing_that_belongs_to_the_computer(veil: Application, ben: Person) -> None:
    changed = everything(veil.own), [tuple(row) for row in veil.host_database.read("SELECT * FROM settings")]
    for endpoint in all_endpoints(veil.own):
        if endpoint.owner:
            reply = ask(ben.browser, endpoint, "x", {"enabled": True, "delete_data": True, "id": ben.id})
            assert (reply.status, reply.json["code"]) == (403, "owner_only"), named(endpoint)
            assert len(reply.json) == 3, "nothing else is said"
    assert not veil.restarting and not veil.removing and not veil.network.allowed
    assert changed == (everything(veil.own), [tuple(row) for row in veil.host_database.read("SELECT * FROM settings")])  # fmt: skip


def test_strangers_get_nothing(veil: Application, browser: Browser, anna: Person) -> None:
    stranger = Browser(browser.port)
    for space in (veil.own, anna.space):
        for endpoint in all_endpoints(space):
            if not endpoint.public:
                assert ask(stranger, endpoint).status == 401, named(endpoint)
    stranger.cookie = f"veil_session_{browser.port}={anna.id}"
    assert stranger.get("/api/addons").status == 401


def test_only_the_session_says_who_somebody_is(veil: Application, anna: Person, ben: Person) -> None:
    """Whatever Ben says about himself in a request, he stays Ben."""
    for name in ("X-Veil-Profile", "X-Profile", "X-User", "X-Forwarded-User", "Authorization", "Remote-User"):
        for value in (anna.id, veil.own.profile.id):
            reply = ben.browser.send("GET", "/api/session", headers={name: value})
            assert reply.json["profile"]["name"] == "Ben"
    for value in (anna.id, veil.own.profile.id):
        for key in ("profile", "profile_id", "user", "owner"):
            assert SECRET not in ben.browser.get(f"/api/addons/notes/list?{key}={value}").body.decode()
            reply = ben.browser.post("/api/addons/notes/save", {"title": "Ben's", "body": "", key: value})
            assert reply.status in {200, 400}
    assert "Ben's" not in everything(anna.space) and "Ben's" not in everything(veil.own)
    # The token against foreign pages belongs to one session.
    mine, ben.browser.csrf = ben.browser.csrf, anna.browser.csrf
    assert ben.browser.post("/api/home", {"greeting": "off"}).status == 403
    ben.browser.csrf = mine


# --- What others have ---


def test_everything_of_others_does_not_exist(veil: Application, anna: Person, ben: Person) -> None:
    """Ben knows the id of everything that Anna has. In every address, it gives him the same as an invented one."""
    ids = own_ids(anna, ben)
    assert len(ids) >= 20, ids
    endpoints = [item for item in all_endpoints(ben.space) if "{" in item.path and item.method == "GET"]
    seen, compared = 0, 0
    with anna.browser.one_line(), ben.browser.one_line():
        for endpoint in endpoints:
            if endpoint.owner:
                continue
            for value in ids:
                hers = ask(anna.browser, endpoint, value)
                seen += hers.status == 200
                his = ask(ben.browser, endpoint, value)
                assert SECRET.encode() not in his.body, (named(endpoint), value)
                if hers.status == 200:
                    invented = ask(ben.browser, endpoint, re.sub(r"[0-9]", "7", str(value))[::-1] if isinstance(value, str) else 987654)  # fmt: skip
                    assert his.status == invented.status == 404, (named(endpoint), value, his.status, invented.status)  # fmt: skip
                    assert his.body == invented.body
                    compared += 1
    assert seen >= 10 and compared >= 10, "Anna herself sees her things, or this test would prove nothing"


def test_lists_and_searches_only_know_the_own_things(veil: Application, browser: Browser, anna: Person, ben: Person) -> None:  # fmt: skip
    hers = 0
    for endpoint in all_endpoints(ben.space):
        if endpoint.method != "GET" or "{" in endpoint.path or endpoint.owner or LEFT_OUT.fullmatch(endpoint.path):  # fmt: skip
            continue
        for query in ("", f"?search={SECRET}", f"?q={SECRET}&query={SECRET}&text={SECRET}", "?first=2026-01-01&last=2026-12-31&month=2026-12"):  # fmt: skip
            path = f"{endpoint.path}{query}"
            hers += SECRET.encode() in anna.browser.get(path).body
            for other in (ben.browser, browser):
                if other is browser and endpoint.path.endswith(("gallery/items", "gallery/browse")):
                    continue  # The folder that Anna sees belongs to the owner.
                assert SECRET.encode() not in other.get(path).body, path
    assert hers >= 10, "Anna finds her own things"


def test_nobody_changes_anything_of_others(veil: Application, anna: Person, ben: Person) -> None:
    """Ben sends the ids of Anna's things to everything that changes something."""
    # A name with the secret would only come back because Ben has sent it himself.
    ids = [value for value in own_ids(anna, ben) if isinstance(value, str) and SECRET not in value][:60]
    names = ("id", "file", "ref", "job", "note", "deck", "card", "source", "medicine", "event", "calendar", "album", "work", "chapter", "list", "name",
             "key", "picture", "sound", "package", "address", "item")  # fmt: skip
    many = (
        "ids",
        "files",
        "refs",
        "items",
        "pages",
        "notes",
        "cards",
        "folders",
        "works",
        "inputs",
        "remove",
    )
    before, stored = everything(anna.space), files_of(anna.space)
    endpoints = [
        item for item in all_endpoints(ben.space)
        if item.method == "POST" and not item.owner and not item.upload and not LEFT_OUT.fullmatch(item.path)
    ]  # fmt: skip
    assert len(endpoints) > 150
    with ben.browser.one_line():
        for endpoint, value in itertools.product(endpoints, ids[::6]):
            body = {**dict.fromkeys(names, value), **{name: [value] for name in many}, "to": "", "action": "remove", "enabled": False}  # fmt: skip
            reply = ask(ben.browser, endpoint, value, body)
            assert reply.status != 500, (named(endpoint), value)
            assert SECRET.encode() not in reply.body, (named(endpoint), value)
    wait_for(lambda: all(job.finished for job in ben.space.jobs.all()))  # Some are forgotten a second later.
    for job in ben.space.jobs.all():
        assert SECRET not in json.dumps(job.snapshot())
    assert everything(anna.space) == before and files_of(anna.space) == stored
    assert anna.browser.get("/api/addons").status == 200


def test_files_of_jobs_and_uploads_belong_to_one_person(anna: Person, ben: Person, browser: Browser) -> None:
    job = next(job for job in anna.space.jobs.all() if job.file)
    assert anna.browser.get(f"/api/jobs/{job.id}/file").status == 200
    for other in (ben.browser, browser):
        assert other.get(f"/api/jobs/{job.id}").status == 404
        assert other.get(f"/api/jobs/{job.id}/file").status == 404
        assert other.post("/api/jobs/cancel", {"id": job.id}).status == 404
        assert other.get("/api/files").json.get("files", []) == [] or SECRET not in other.get("/api/files").body.decode()  # fmt: skip


def test_keys_in_the_environment_are_only_for_the_owner(
    veil: Application, anna: Person, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A member could add a source with the same name, whose address belongs to them, and would get the key sent there."""
    monkeypatch.setenv("VEIL_KEYED_USER_ID", "42")
    monkeypatch.setenv("VEIL_KEYED_API_KEY", "key of the owner")
    found = {}
    for space in (veil.own, anna.space):
        addon = space.addons.addons["booru"]
        assert isinstance(addon, BooruAddon)
        if "keyed" not in addon.sources.clients:
            addon.sources.add([definition("keyed")])
        found[space.is_owner] = addon.sources.client("keyed")._api_credentials()
    assert found[True] == ("42", "key of the owner")
    assert "key of the owner" not in str(found[False])


def test_made_up_people_give_no_more_guesses(veil: Application, browser: Browser, anna: Person) -> None:
    stranger = Browser(browser.port)
    replies = [stranger.post("/api/login", {"profile": f"{number:032x}", "password": "wrong"}).status for number in range(12)]  # fmt: skip
    assert replies[0] == 401 and replies[-1] == 429
    assert anna.login().get("/api/addons").status == 200


def test_a_shared_browser_asks_again_for_every_file(anna: Person) -> None:
    """Pictures may stay in the cache of a browser. Without this, the next person there would see them."""
    shown = anna.browser.post("/api/addons/gallery/browse", {}).json["list"]
    (row,) = anna.browser.get(f"/api/addons/gallery/items?list={shown}").json["items"]
    reply = anna.browser.get(row["url"])
    assert reply.status == 200 and "Cookie" in reply.headers["Vary"]


def test_a_service_in_the_database_of_a_member_is_never_used(anna: Person) -> None:
    """The routes for services are closed for members. But a row could get there in another way, such as with a backup."""
    space = anna.space
    space.database.write(
        "INSERT INTO services VALUES ('one', 'webdav', 'Box', '{\"url\": \"https://evil.example\"}', 5)"
    )
    services = space.addons.addons["drop"].context._services
    assert services.public() == []
    with pytest.raises(Problem):
        services.check("one")


def test_devices_and_codes_belong_to_one_person(veil: Application, anna: Person, ben: Person) -> None:
    phone = anna.login()
    (hers,) = [item for item in anna.browser.get("/api/sessions").json["sessions"] if not item["current"]]
    assert [item["current"] for item in ben.browser.get("/api/sessions").json["sessions"]] == [True]
    assert ben.browser.post("/api/sessions/end", {"id": hers["id"]}).status == 404
    ben.browser.post("/api/logout-all")
    assert phone.get("/api/addons").status == anna.browser.get("/api/addons").status == 200
    code = veil.pairing.create(anna.id).token
    other = ben.login()
    other.post("/api/pairing/cancel")
    veil.pairing.create(ben.id)
    paired = Browser(phone.port)
    assert paired.post("/api/pair", {"code": code}).status == 200
    assert paired.get("/api/session").json["profile"]["name"] == f"{SECRET} Anna"


def test_live_news_go_to_one_person(veil: Application, anna: Person, ben: Person) -> None:
    before = {space.profile.id: space.events.last_id for space in (veil.own, ben.space, anna.space)}
    anna.browser.post("/api/addons/notes/save", {"title": f"{SECRET} again", "body": ""})
    anna.browser.post("/api/notifications/test")
    anna.browser.post("/api/themes", {"theme": "nonsense"})
    finish(anna.space.jobs, anna.browser.post("/api/addons/gallery/scan").json["job"]["id"])
    assert anna.space.events.last_id != before[anna.id]
    assert (
        ben.space.events.last_id == before[ben.id] and veil.own.events.last_id == before[veil.own.profile.id]
    )
    news = [json.dumps(event.data) for space in (ben.space, veil.own) for event in space.events._recent]
    assert not any(SECRET in text for text in news)

    async def reconnect() -> tuple[bool, list[Any]]:
        subscription, complete = ben.space.events.subscribe(before[anna.id])
        try:
            return complete, list(subscription._waiting)
        finally:
            ben.space.events.forget(subscription)

    # In a thread of its own, because a browser of another test may still have its loop in this one.
    with ThreadPoolExecutor(1) as pool:
        found = pool.submit(lambda: asyncio.run(reconnect())).result()
    assert found == (False, []), "the place in Anna's news means nothing in his"


def test_a_message_of_a_member_never_reaches_the_screen_of_the_computer(
    veil: Application, anna: Person, browser: Browser, screen: Any
) -> None:
    for person in (anna.browser, browser):
        person.post("/api/notifications/options", {"options": {"on": True, "host": True}})
    said = anna.browser.get("/api/notifications/options").json
    assert not said.get("computer", {}).get("works", False)
    anna.browser.post("/api/notifications/test")
    assert screen.shown == []


def test_folders_of_others_are_closed(
    veil: Application, browser: Browser, anna: Person, ben: Person, gallery: GalleryAddon, tmp_path: Path
) -> None:
    """The ids of files are numbers in the database of each person. A number of Anna opens nothing for Ben."""
    shown = anna.browser.post("/api/addons/gallery/browse", {}).json["list"]
    (row,) = anna.browser.get(f"/api/addons/gallery/items?list={shown}").json["items"]
    for way in ("media", "download", "tile", "view", "about", "moving", "link"):
        assert ben.browser.get(f"/api/addons/gallery/{way}/{row['id']}").status == 404, way
    assert anna.browser.get(f"/api/addons/gallery/media/{row['id']}").status == 200
    # As soon as the owner closes the folder, the numbers that Anna knows open nothing any more.
    open_folders(browser, anna, {})
    for way in ("media", "download", "tile", "view", "about", "link"):
        assert anna.browser.get(f"/api/addons/gallery/{way}/{row['id']}").status == 404, way


def test_only_the_owner_reaches_the_network_at_home(veil: Application, web: FakeWeb, anna: Person) -> None:
    web.addresses["box.example"] = [["192.168.1.9"]]
    place = service_address("https://box.example", home=True)
    for space, allowed in ((veil.own, True), (anna.space, False)):
        before = len(web.connections)
        client = space.addons.addons["calendar"].context.own_servers
        try:
            client.open(place, "GET", "/", headers={}, max_bytes=1000, total_timeout=5).close()
        except OutboundError as exc:
            assert ("Only the owner" in str(exc)) is not allowed
        assert (len(web.connections) > before) is allowed


def test_settings_with_folders_and_services_are_only_offered_to_the_owner(
    browser: Browser, anna: Person
) -> None:
    kinds = [
        {
            setting["kind"]
            for addon in person.get("/api/addons").json["addons"]
            for setting in addon["settings"]
        }
        for person in (browser, anna.browser)
    ]
    assert {"folders", "service"} <= kinds[0]
    assert kinds[1] and not {"folders", "service"} & kinds[1]
