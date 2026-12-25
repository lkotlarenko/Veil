# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Calendars elsewhere: updates in both directions, and servers that are broken, slow or hostile."""

from __future__ import annotations

import gzip
import json
import logging
import threading
import time
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from tests.calendar_servers import AT_HOME, HOST, PASSWORD, PUBLIC, USER, CalendarServer, event, many, one
from tests.conftest import Serve
from tests.helpers import PASSWORD as VEIL_PASSWORD
from tests.helpers import finish, wait_for
from veil.addons.calendar import dav, sync
from veil.addons.calendar.addon import CalendarAddon
from veil.addons.calendar.remote import Remote, RemoteProblem, clean_address, related
from veil.addons.calendar.schema import MAX_SOURCES
from veil.addons.calendar.timer import Timer
from veil.app import Application
from veil.core.errors import Problem
from veil.core.folders import Folders
from veil.core.jobs import Job
from veil.core.sleeper import PlainSleeper

HOME, WORK = "/cal/me/home/", "/cal/me/work/"
FEED = "https://dav.example.org/feed.ics?key=not-so-secret-1"


@pytest.fixture
def server() -> Iterator[CalendarServer]:
    found = CalendarServer()
    yield found
    found.close()


@pytest.fixture
def app(folders: Folders, server: CalendarServer) -> Iterator[Application]:
    found = Application(folders, addons=[CalendarAddon], outbound=server.outbound(), announce=lambda code: None)  # fmt: skip
    found.owner.set(VEIL_PASSWORD)
    found.jobs.start()
    yield found
    found.close()


@pytest.fixture
def addon(app: Application) -> CalendarAddon:
    found = app.addons.addons["calendar"]
    assert isinstance(found, CalendarAddon)
    return found


def connect(app: Application, **more: Any) -> Job:
    """What the page does with its form."""
    addon = app.addons.addons["calendar"]
    assert isinstance(addon, CalendarAddon)
    given = {"kind": "dav", "url": f"https://{HOST}/", "user": USER, "password": PASSWORD, "every": 0, **more}
    return finish(app.jobs, addon._start(addon.sync.add(given), first=True).id)


def update(app: Application, source: int = 1) -> Job:
    addon = app.addons.addons["calendar"]
    assert isinstance(addon, CalendarAddon)
    return finish(app.jobs, addon._start(addon.sync.get(source)).id)


def titles(addon: CalendarAddon) -> list[str]:
    found, _ = addon.book.between(date(2026, 1, 1), date(2026, 12, 31))
    return sorted(item["title"] for item in found)


def calendar(addon: CalendarAddon, name: str) -> int:
    return next(item.id for item in addon.book.calendars() if item.name == name)


def enter(addon: CalendarAddon, title: str, into: str = "Work", **more: Any) -> dict[str, Any]:
    return addon.book.save({"calendar": calendar(addon, into), "title": title, "start": "2026-03-10T09:00", "finish": "2026-03-10T10:00", **more})  # fmt: skip


def shown(addon: CalendarAddon, title: str) -> dict[str, Any]:
    found, _ = addon.book.between(date(2026, 1, 1), date(2026, 12, 31))
    item = next(item for item in found if item["title"] == title)
    detail = addon.book.detail(item["id"], item["moment"])
    return {name: detail[name] for name in ("id", "moment", "calendar", "title", "place", "note", "all_day", "start", "finish", "reminders", "rule")}  # fmt: skip


# --- Accounts ---


def test_an_account_brings_all_its_calendars(
    app: Application, addon: CalendarAddon, server: CalendarServer
) -> None:
    server.files = {f"{HOME}a.ics": event("a", "Garden"), f"{WORK}b.ics": event("b", "Meeting")}
    server.read_only = {WORK}
    assert connect(app).state == "succeeded"
    found = {item.name: item for item in addon.book.calendars()}
    assert list(found) == ["My calendar", "Home & garden", "Work"]
    assert (found["Home & garden"].colour, found["Home & garden"].writable, found["Work"].writable) == ("red", True, False)  # fmt: skip
    assert titles(addon) == ["Garden", "Meeting"]
    with pytest.raises(Problem, match="only be read"):
        enter(addon, "x")
    asked = len(server.log)
    update(app)
    assert not [entry for entry in server.log[asked:] if entry[0] == "REPORT"], (
        "nothing changed, nothing is fetched"
    )


def test_changes_go_both_ways(app: Application, addon: CalendarAddon, server: CalendarServer) -> None:
    server.files = {f"{WORK}a.ics": event("a", "One"), f"{WORK}b.ics": event("b", "Two")}
    connect(app)
    enter(addon, "Three", reminders=[15])
    addon.book.save({**shown(addon, "One"), "title": "One, later"})
    addon.book.remove(shown(addon, "Two")["id"], "", "all")
    assert addon.sync.waiting(1) == 3
    assert update(app).state == "succeeded"
    assert addon.sync.waiting(1) == 0
    texts = b"\n".join(server.files.values()).decode()
    assert len(server.files) == 2 and "One\\, later" in texts and "SUMMARY:Three" in texts and "TRIGGER:-PT15M" in texts  # fmt: skip
    server.files[f"{WORK}a.ics"] = event("a", "One, moved")
    server.files[f"{WORK}c.ics"] = event("c", "Four")
    update(app)
    assert titles(addon) == ["Four", "One, moved", "Three"]
    server.files.clear()
    update(app)
    assert titles(addon) == [] and server.asked("PUT") and all(path.startswith(WORK) for path in server.asked("PUT"))  # fmt: skip


@pytest.mark.parametrize("hides", [True, False])
def test_a_server_may_keep_the_mark_of_a_new_event_to_itself(app: Application, addon: CalendarAddon, server: CalendarServer, hides: bool) -> None:  # fmt: skip
    server.hides_etag = hides
    connect(app)
    enter(addon, "New")
    update(app)
    addon.book.save({**shown(addon, "New"), "title": "Newer"})
    update(app)
    assert titles(addon) == ["Newer"] and len(server.files) == 1


def test_what_both_sides_changed_stays_twice(
    app: Application, addon: CalendarAddon, server: CalendarServer
) -> None:
    server.files = {f"{WORK}a.ics": event("a", "One")}
    connect(app)
    addon.book.save({**shown(addon, "One"), "title": "Mine"})
    server.files[f"{WORK}a.ics"] = event("a", "Theirs")
    update(app)
    assert titles(addon) == ["Mine", "Theirs"]
    assert sorted(text.decode().split("SUMMARY:")[1].split()[0] for text in server.files.values()) == ["Mine", "Theirs"]  # fmt: skip
    assert addon.sync.waiting(1) == 0
    # The server deleted what was changed here: nothing is lost.
    addon.book.save({**shown(addon, "Mine"), "title": "Mine again"})
    server.files = {f"{WORK}a.ics": event("a", "Theirs")}
    update(app)
    assert titles(addon) == ["Mine again", "Theirs"] and len(server.files) == 2
    # Deleted here, changed there: the change comes back.
    addon.book.remove(shown(addon, "Theirs")["id"], "", "all")
    server.files[f"{WORK}a.ics"] = event("a", "Theirs, changed")
    update(app)
    assert titles(addon) == ["Mine again", "Theirs, changed"]


def test_a_change_during_the_update_is_not_lost(app: Application, addon: CalendarAddon, server: CalendarServer) -> None:  # fmt: skip
    server.files = {f"{WORK}a.ics": event("a", "One")}
    connect(app)
    addon.book.save({**shown(addon, "One"), "title": "Two"})
    changed: list[str] = []

    def answers(method: str, path: str, body: bytes) -> None:
        if method == "PUT" and not changed:
            changed.append(path)
            addon.book.save({**shown(addon, "Two"), "title": "Three"})

    server.answers = answers
    update(app)
    assert titles(addon) == ["Three"] and b"SUMMARY:Three" in server.files[f"{WORK}a.ics"] and len(server.files) == 1  # fmt: skip


def test_a_change_while_veil_fetches_the_same_event_is_not_lost(app: Application, addon: CalendarAddon, server: CalendarServer) -> None:  # fmt: skip
    server.files = {f"{WORK}a.ics": event("a", "One")}
    connect(app)
    server.files[f"{WORK}a.ics"] = event("a", "Theirs")
    changed: list[str] = []

    def answers(method: str, path: str, body: bytes) -> None:
        if b"calendar-multiget" in body and not changed:
            changed.append(path)
            addon.book.save({**shown(addon, "One"), "title": "Mine"})

    server.answers = answers
    update(app)
    assert changed and titles(addon) == ["Mine", "Theirs"]


def test_a_refused_change_stays_here_and_does_not_stop_the_rest(app: Application, addon: CalendarAddon, server: CalendarServer) -> None:  # fmt: skip
    connect(app)
    enter(addon, "Refused")
    enter(addon, "Fine", "Home & garden")
    server.answers = lambda method, path, body: (415, b"", {}) if method == "PUT" and path.startswith(WORK) else None  # fmt: skip
    assert update(app).state == "succeeded"
    assert addon.sync.get(1).problem == "The server did not accept 1 of your changes. It is still here."
    assert titles(addon) == ["Fine", "Refused"] and len(server.files) == 1 and addon.sync.waiting(1) == 1
    server.answers = lambda method, path, body: None
    update(app)
    assert len(server.files) == 2 and addon.sync.get(1).problem == ""


def test_an_event_that_veil_cannot_read_is_fetched_once(app: Application, addon: CalendarAddon, server: CalendarServer) -> None:  # fmt: skip
    server.files = {f"{WORK}a.ics": b"BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:a\nEND:VEVENT\nEND:VCALENDAR", f"{WORK}b.ics": b"nonsense", f"{WORK}c.ics": event("c", "Fine")}  # fmt: skip
    connect(app)
    assert titles(addon) == ["Fine"]
    server.files[f"{WORK}d.ics"] = event("d", "New")
    asked = len(server.log)
    update(app)
    assert [entry[0] for entry in server.log[asked:]].count("REPORT") == 2 and titles(addon) == [
        "Fine",
        "New",
    ]


def test_a_calendar_that_is_gone_disappears(
    app: Application, addon: CalendarAddon, server: CalendarServer
) -> None:
    connect(app)
    del server.calendars[WORK]
    server.calendars["/cal/me/new/"] = "New"
    update(app)
    assert [item.name for item in addon.book.calendars()] == ["My calendar", "Home & garden", "New"]


def test_a_single_calendar_can_be_connected(
    app: Application, addon: CalendarAddon, server: CalendarServer
) -> None:
    connect(app, url=f"https://{HOST}{WORK}")
    assert "Work" in [item.name for item in addon.book.calendars()]


# --- Addresses of files ---


def feed(*events_: str) -> tuple[int, bytes, dict[str, str]]:
    parts = "".join(f"BEGIN:VEVENT\nUID:{title}\nSUMMARY:{title}\nDTSTART:20260310T090000\nBEGIN:VALARM\nACTION:DISPLAY\nTRIGGER:-PT5M\nEND:VALARM\nEND:VEVENT\n" for title in events_)  # fmt: skip
    return 200, f"BEGIN:VCALENDAR\nX-WR-CALNAME:School\n{parts}END:VCALENDAR".encode(), {"ETag": '"1"', "Last-Modified": "Mon, 09 Mar 2026 12:00:00 GMT"}  # fmt: skip


def test_an_address_is_read_and_only_read(
    app: Application, addon: CalendarAddon, server: CalendarServer
) -> None:
    server.answers = lambda method, path, body: feed("A", "B")
    assert connect(app, kind="ics", url=FEED.replace("https", "webcal")).state == "succeeded"
    school = addon.book.calendars()[-1]
    assert (school.name, school.writable, school.remind, titles(addon)) == (
        "School",
        False,
        False,
        ["A", "B"],
    )
    assert server.log[-1][1] == "/feed.ics?key=not-so-secret-1" and "Authorization" not in server.log[-1][2]
    kept = shown(addon, "B")["id"]
    server.answers = lambda method, path, body: (304, b"", {})
    assert update(app).state == "succeeded" and titles(addon) == ["A", "B"]
    assert server.log[-1][2]["If-None-Match"] == '"1"'
    server.answers = lambda method, path, body: feed("B", "C")
    update(app)
    assert titles(addon) == ["B", "C"] and shown(addon, "B")["id"] == kept
    server.answers = lambda method, path, body: (404, b"", {})
    assert update(app).state == "failed" and titles(addon) == ["B", "C"], "a broken server takes nothing away"
    assert addon.sync.get(1).stopped and "no calendar at this address" in addon.sync.get(1).problem


def test_a_server_can_send_veil_to_another_address(app: Application, addon: CalendarAddon, server: CalendarServer) -> None:  # fmt: skip
    server.answers = lambda method, path, body: (302, b"", {"Location": "https://files.example.net/x.ics?a=b c"}) if path.startswith("/feed") else feed("A")  # fmt: skip
    connect(app, kind="ics", url=FEED)
    assert titles(addon) == ["A"] and server.log[-1][1] == "/x.ics?a=b c" and server.log[-1][2]["Host"] == "files.example.net"  # fmt: skip


# --- Secrets ---


def test_the_password_and_the_address_stay_secret(app: Application, addon: CalendarAddon, server: CalendarServer, serve: Serve, caplog: pytest.LogCaptureFixture) -> None:  # fmt: skip
    browser = serve(app)
    browser.login()
    with caplog.at_level(logging.DEBUG):
        reply = browser.post("/api/addons/calendar/connect", {"kind": "dav", "url": f"https://{HOST}/", "user": USER, "password": PASSWORD, "every": 0})  # fmt: skip
        finish(app.jobs, reply.json["job"]["id"])
        server.answers = lambda method, path, body: feed("A")
        reply = browser.post("/api/addons/calendar/connect", {"kind": "ics", "url": FEED, "every": 0})
        finish(app.jobs, reply.json["job"]["id"])
        server.answers = lambda method, path, body: (401, b"", {})
        finish(app.jobs, browser.post("/api/addons/calendar/update", {"id": 1}).json["job"]["id"])
    state = browser.get("/api/addons/calendar/state").json
    assert (
        state["connections"][0]["problem"] == "The server refused the name or the password. Enter them again."
    )
    said = json.dumps(state) + json.dumps(browser.get("/api/jobs").json) + caplog.text
    app.database.write("PRAGMA wal_checkpoint(TRUNCATE)")
    said += Path(app.database.path).read_bytes().decode("latin-1")
    for secret in (PASSWORD, "not-so-secret-1", "/feed.ics"):
        assert secret not in said


def test_a_connection_is_forgotten_with_its_secrets(app: Application, addon: CalendarAddon, server: CalendarServer, serve: Serve) -> None:  # fmt: skip
    server.files = {f"{WORK}a.ics": event("a", "One")}
    connect(app)
    assert [name for name in app.secrets.names() if "calendar" in name]
    browser = serve(app)
    browser.login()
    assert browser.post("/api/addons/calendar/connection/remove", {"id": 1}).status == 200
    assert not [name for name in app.secrets.names() if "calendar" in name]
    assert titles(addon) == [] and len(addon.book.calendars()) == 1 and len(server.files) == 1


def test_a_failed_first_try_leaves_nothing(
    app: Application, addon: CalendarAddon, server: CalendarServer
) -> None:
    job = connect(app, password="wrong")
    assert (
        job.state == "failed"
        and job.error == "The server refused the name or the password. Enter them again."
    )
    assert addon.sync.all() == [] and not [name for name in app.secrets.names() if "calendar" in name]


def test_a_new_password_starts_the_updates_again(app: Application, addon: CalendarAddon, server: CalendarServer) -> None:  # fmt: skip
    connect(app, every=15)
    server.answers = lambda method, path, body: (401, b"", {})
    update(app)
    assert addon.sync.get(1).stopped and addon.sync.next_time() is None, "a server must not lock the account"
    addon.sync.change(1, {"password": "another-test-value"})
    assert not addon.sync.get(1).stopped and addon.sync._secret(1) == (
        f"https://{HOST}/",
        "another-test-value",
    )


def test_a_restored_connection_without_its_address_says_what_to_do(app: Application, addon: CalendarAddon, server: CalendarServer) -> None:  # fmt: skip
    """A backup without encryption contains no secrets."""
    connect(app, every=15)
    addon.context.set_secret("source/1", "")
    asked = len(server.log)
    job = update(app)
    assert job.state == "failed" and "Remove it and add it again." in job.error
    assert len(server.log) == asked and addon.sync.get(1).stopped and addon.sync.next_time() is None
    with pytest.raises(Problem, match="Remove the connection and add it again"):
        addon.sync.change(1, {"password": "another-test-value"})
    addon.sync.remove(1)
    assert addon.sync.all() == []


@pytest.mark.parametrize(("first", "other", "same"), [
    ("caldav.example.org", "p12-caldav.example.org", True), ("a.example.org", "a.example.org", True), ("example.org", "evil.org", False), ("example.org", "example.org", True),
    ("caldav.example.org", "example.org", False), ("caldav.example.org", "caldav.example.org.evil.net", False), ("a.example.org", "x.y.example.org", False),
    ("192.168.1.2", "192.168.1.3", False), ("nas", "other", False), ("10.168.1.2", "192.168.1.2", False),
])  # fmt: skip
def test_who_may_get_the_password(first: str, other: str, same: bool) -> None:
    assert related(first, other) is same


@pytest.mark.parametrize("where", ["https://evil.example.net/", "https://evil.org/", f"http://{HOST}/", f"https://{HOST}:8443/", f"https://{HOST}.evil.net/", "//evil.example.net/x", "https://x@evil.net/"])  # fmt: skip
def test_the_password_never_goes_to_somebody_else(
    app: Application, server: CalendarServer, where: str
) -> None:
    """Neither by a redirect nor by what a server says about where the calendars are."""
    server.answers = lambda method, path, body: (302, b"", {"Location": where})
    assert connect(app).state == "failed"
    server.answers = lambda method, path, body: many(one(path, f"<c:calendar-home-set><d:href>{where}</d:href></c:calendar-home-set>"))  # fmt: skip
    assert connect(app).state == "failed"
    assert {headers["Host"] for _, _, headers in server.log} == {HOST}


def test_a_large_service_keeps_calendars_on_another_computer(app: Application, addon: CalendarAddon, server: CalendarServer) -> None:  # fmt: skip
    server.answers = lambda method, path, body: many(one(path, "<c:calendar-home-set><d:href>https://p12.example.org:443/cal/me/</d:href></c:calendar-home-set>")) if path == "/cal/person/me/" else None  # fmt: skip
    connect(app)
    assert len(addon.book.calendars()) == 3 and server.log[-1][2]["Host"] == "p12.example.org"


# --- Addresses that Veil must never ask ---


@pytest.mark.parametrize("address", ["127.0.0.1", "::1", "169.254.169.254", "0.0.0.0", "10.0.0.5", AT_HOME, "100.64.0.1", "fd00:ec2::254", "fe80::1"])  # fmt: skip
def test_a_server_must_be_on_the_internet(app: Application, server: CalendarServer, address: str) -> None:
    server.usual = [address]
    for kind in ("dav", "ics"):
        assert connect(app, kind=kind).state == "failed"
    server.usual = [PUBLIC, address]  # One good address does not help.
    assert connect(app).state == "failed" and server.log == []


def test_a_box_at_home_needs_the_permission_of_the_owner(app: Application, addon: CalendarAddon, server: CalendarServer) -> None:  # fmt: skip
    server.usual = [AT_HOME]
    assert "Allow that" in connect(app).error
    assert connect(app, home=True, url=f"https://{HOST}:5006/").state == "succeeded"
    server.usual = ["127.0.0.1"]
    assert connect(app, home=True).state == "failed"


@pytest.mark.parametrize("address", ["127.0.0.1", "169.254.169.254", AT_HOME, "10.1.1.1"])
@pytest.mark.parametrize("home", [True, False])
def test_a_redirect_never_leads_into_the_network_at_home(app: Application, server: CalendarServer, address: str, home: bool) -> None:  # fmt: skip
    """Even the permission for one computer at home is none for the others."""
    server.usual = [AT_HOME] if home else [PUBLIC]
    server.addresses = {"inside.example.net": [address]}
    server.answers = lambda method, path, body: (302, b"", {"Location": "https://inside.example.net/x"})
    assert connect(app, kind="ics", url=FEED, home=home).state == "failed"
    assert [path for _, path, _ in server.log] == ["/feed.ics?key=not-so-secret-1"]


def test_veil_never_asks_itself(app: Application, server: CalendarServer) -> None:
    client = server.client()
    with pytest.raises(RemoteProblem, match="Veil itself"):
        Remote(client, f"https://{HOST}:8765/", home=False).ask("GET", f"https://{HOST}:8765/")


@pytest.mark.parametrize("url", ["", "http://example.org/x.ics", "ftp://example.org/x", "file:///etc/passwd", "https://", "https://me:pw@example.org/", "https://example.org:22/", "https://exa mple.org", "javascript:alert(1)", "https://[::1", "https://example.org/" + "x" * 3000, "https://example.org\\@evil.net/", "https://exam\nple.org"])  # fmt: skip
def test_wrong_addresses_are_refused_before_anything_is_asked(addon: CalendarAddon, server: CalendarServer, url: str) -> None:  # fmt: skip
    with pytest.raises(Problem):
        addon.sync.add({"kind": "ics", "url": url, "every": 0})
    assert server.log == [] and addon.sync.all() == []


def test_addresses_are_understood_as_people_write_them() -> None:
    assert clean_address(" webcal://example.org/a?b=c#d ") == "https://example.org/a?b=c"
    assert (
        clean_address("webcals://example.org/a") == clean_address("example.org/a") == "https://example.org/a"
    )


def test_every_request_checks_who_may_know_the_password(server: CalendarServer) -> None:
    """Also if a mistake in Veil itself led to another server."""
    remote = Remote(server.client(), f"https://{HOST}/", home=False, user="a", password="b")
    remote.ask("GET", "https://evil.example.net/x")
    remote.ask("GET", f"https://{HOST}/x")
    assert ["Authorization" in headers for _, _, headers in server.log] == [False, True]


def test_a_change_is_never_sent_to_another_address(server: CalendarServer) -> None:
    server.answers = lambda method, path, body: (307, b"", {"Location": "/somewhere/else.ics"})
    remote = Remote(server.client(), f"https://{HOST}/", home=False, user="a", password="b")
    for method, body in (("PUT", b"x"), ("DELETE", b"")):
        assert remote.ask(method, f"https://{HOST}{HOME}a.ics", body=body).status == 307
    assert {path for _, path, _ in server.log} == {f"{HOME}a.ics"}


def test_a_small_answer_cannot_become_a_huge_one(server: CalendarServer) -> None:
    server.answers = lambda method, path, body: (200, gzip.compress(bytes(3_000_000)), {"Content-Encoding": "gzip"})  # fmt: skip
    remote = Remote(server.client(), f"https://{HOST}/", home=False)
    with pytest.raises(RemoteProblem):
        remote.ask("GET", f"https://{HOST}/", limit=1_000_000)


def test_there_is_a_limit_for_connections(addon: CalendarAddon) -> None:
    for number in range(MAX_SOURCES):
        addon.sync.add({"kind": "ics", "url": f"https://{HOST}/{number}.ics"})
    with pytest.raises(Problem, match="up to 20 connections"):
        addon.sync.add({"kind": "ics", "url": FEED})


def test_too_many_redirects_end(app: Application, server: CalendarServer) -> None:
    server.answers = lambda method, path, body: (302, b"", {"Location": path + "x"})
    assert "from one address to the next" in connect(app, kind="ics", url=FEED).error
    assert len(server.log) == 6


# --- Hostile answers ---

LAUGHS = '<!DOCTYPE lolz [<!ENTITY a "ha"><!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;">' + "".join(f'<!ENTITY {chr(name + 1)} "{f"&{chr(name)};" * 10}">' for name in range(98, 110)) + "]>"  # fmt: skip


@pytest.mark.parametrize("answer", [
    many(one(HOME, "<d:displayname>&xxe;</d:displayname>"), before='<!DOCTYPE x [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>'),
    many(one(HOME, "<d:displayname>&xxe;</d:displayname>"), before='<!DOCTYPE x SYSTEM "https://evil.example.net/x.dtd">'),
    many(one(HOME, "<d:displayname>&n;</d:displayname>"), before=LAUGHS), (207, b"", {}), (207, b"<a>" * 500, {}), (207, b"\xff\xfe<", {}), (207, b"not xml", {}), (200, b"<html>Log in</html>", {}),
    (207, b"<a/>" + b" " * (21 * 1024 * 1024), {}), (500, b"secret details", {}), (207, b"<d/>", {"Content-Encoding": "gzip"}),
], ids=["file", "dtd", "laughs", "empty", "deep", "binary", "text", "page", "huge", "error", "gzip"])  # fmt: skip
def test_hostile_answers_of_a_server(app: Application, addon: CalendarAddon, server: CalendarServer, answer: Any) -> None:  # fmt: skip
    server.answers = lambda method, path, body: answer
    started = time.monotonic()
    job = connect(app)
    assert job.state == "failed" and "secret details" not in job.error and "root:" not in job.error
    assert time.monotonic() - started < 10 and len(addon.book.calendars()) == 1
    assert {headers["Host"] for _, _, headers in server.log} == {HOST}


@pytest.mark.parametrize("answer", [
    (200, b"<html>Log in</html>", {}), (200, b"BEGIN:VCALENDAR\n" + b"BEGIN:VEVENT\nUID:x\nDTSTART:20260101\nEND:VEVENT\n" * 100_001 + b"END:VCALENDAR", {}), (200, b"x" * (21 * 1024 * 1024), {}),
    (200, b"BEGIN:VCALENDAR", {}), (200, b"", {}), (503, b"", {}),
], ids=["page", "parts", "huge", "open", "empty", "busy"])  # fmt: skip
def test_hostile_files_change_nothing(app: Application, addon: CalendarAddon, server: CalendarServer, answer: Any) -> None:  # fmt: skip
    server.answers = lambda method, path, body: feed("Fine")
    connect(app, kind="ics", url=FEED)
    server.answers = lambda method, path, body: answer
    assert update(app).state == "failed" and titles(addon) == ["Fine"] and addon.sync.get(1).problem


def test_a_server_cannot_name_events_outside_of_its_calendar(app: Application, addon: CalendarAddon, server: CalendarServer) -> None:  # fmt: skip
    """What Veil changes or deletes is always inside of the calendar that it belongs to."""
    outside = ["https://evil.example.net/x.ics", "/cal/me/home/../work/x.ics", "/other/x.ics", WORK, "/cal/me/home/%2e%2e/x.ics", "/cal/me/home/x.ics?y", f"http://{HOST}{HOME}x.ics"]  # fmt: skip

    def answers(method: str, path: str, body: bytes) -> Any:
        if method == "REPORT" and b"calendar-query" in body and path == HOME:
            return many(*(one(href, '<d:getetag>"1"</d:getetag>') for href in outside))
        return None

    server.answers = answers
    assert connect(app).state == "succeeded"
    assert not [1 for method, _, _ in server.log if method in {"PUT", "DELETE"}]
    assert app.database.read("SELECT * FROM calendar_objects") == [] and titles(addon) == []


def test_calendars_of_somebody_else_are_left_out(server: CalendarServer) -> None:
    about = "<d:resourcetype><c:calendar/></d:resourcetype><d:displayname>X</d:displayname>"
    outside = ["https://evil.example.net/cal/", f"http://{HOST}/cal/", f"https://{HOST}:8443/cal/"]
    server.answers = lambda method, path, body: many(*(one(href, about) for href in (*outside, HOME)))
    client = dav.Dav(Remote(server.client(), f"https://{HOST}/", home=False, user="a", password="b"))
    assert [found.url for found in client.calendars()] == [f"https://{HOST}{HOME}"]


def test_only_events_inside_of_a_calendar_are_listed(server: CalendarServer) -> None:
    hrefs = ["https://evil.example.net/x.ics", f"{HOME}../work/x.ics", WORK, f"{HOME}%2e%2e/x.ics", f"{HOME}x.ics?y", f"{HOME}ok.ics"]  # fmt: skip
    server.answers = lambda method, path, body: many(*(one(href, '<d:getetag>"1"</d:getetag>') for href in hrefs))  # fmt: skip
    client = dav.Dav(Remote(server.client(), f"https://{HOST}/", home=False, user="a", password="b"))
    assert list(client.listing(f"https://{HOST}{HOME}")) == [f"https://{HOST}{HOME}ok.ics"]


def test_a_server_only_gives_what_was_asked(server: CalendarServer) -> None:
    server.answers = lambda method, path, body: many(one("/cal/me/work/secret.ics", f"<d:getetag>\"1\"</d:getetag><c:calendar-data>{event('x', 'X').decode()}</c:calendar-data>"))  # fmt: skip
    client = dav.Dav(Remote(server.client(), f"https://{HOST}/", home=False, user="a", password="b"))
    assert list(client.fetch(f"https://{HOST}{HOME}", [f"https://{HOST}{HOME}a.ics"])) == []


def test_a_calendar_that_is_too_large_is_refused(app: Application, server: CalendarServer, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    monkeypatch.setattr(dav, "MAX_EVENTS", 2)
    server.files = {f"{WORK}{number}.ics": event(str(number), "x") for number in range(4)}
    assert "too much for Veil" in connect(app).error


def test_colours_become_the_nearest_one() -> None:
    assert [sync.near(colour) for colour in ("#ff0000", "#1e90ff", "#777777", "", "#ffcc00", "#00a000")] == ["red", "blue", "gray", "blue", "yellow", "green"]  # fmt: skip


# --- When ---


def test_there_is_no_thread_unless_somebody_wants_updates(app: Application, addon: CalendarAddon, server: CalendarServer) -> None:  # fmt: skip
    def threads() -> list[str]:
        return [thread.name for thread in threading.enumerate() if thread.name == "calendar-updates"]

    server.answers = lambda method, path, body: feed("A")
    connect(app, kind="ics", url=FEED)
    assert threads() == []
    addon.sync.change(1, {"every": 60})
    addon.timer.look_again()
    assert len(threads()) == 1
    asked = len(server.log)
    app.database.write("UPDATE calendar_sources SET tried = 0")
    addon.timer.look_again()
    wait_for(lambda: len(server.log) == asked + 1 and addon.sync.get(1).tried > 0)
    addon.sync.change(1, {"every": 0})
    addon.timer.look_again()
    wait_for(lambda: threads() == [])
    with pytest.raises(Problem):
        addon.sync.change(1, {"every": 1})


def test_the_timer_sleeps_once_until_the_moment() -> None:
    slept: list[float] = []

    class Sleeper(PlainSleeper):
        def until(self, at: float) -> None:
            slept.append(at)
            now[0] = at

    now, left = [100.0], [500.0, 900.0]
    done: list[float] = []

    def due() -> None:
        done.append(now[0])
        left.pop(0)

    timer = Timer(lambda: left[0] if left else None, due, lambda: now[0], Sleeper)
    timer.look_again()
    wait_for(lambda: timer._thread is None)
    assert slept == done == [500.0, 900.0]
    timer.close()
    left.append(1.0)
    timer.look_again()
    assert timer._thread is None


def test_changes_are_sent_at_once(
    app: Application, addon: CalendarAddon, server: CalendarServer, serve: Serve
) -> None:
    connect(app)
    browser = serve(app)
    browser.login()
    browser.post("/api/addons/calendar/save", {"calendar": calendar(addon, "Work"), "title": "Now", "start": "2026-03-10T09:00", "finish": "2026-03-10T10:00"})  # fmt: skip
    wait_for(lambda: len(server.files) == 1 and addon.sync.waiting(1) == 0)
    server.usual = []  # Offline.
    browser.post("/api/addons/calendar/save", {"calendar": calendar(addon, "Work"), "title": "Later", "start": "2026-03-10T09:00", "finish": "2026-03-10T10:00"})  # fmt: skip
    wait_for(lambda: addon.sync.get(1).problem)
    (connection,) = browser.get("/api/addons/calendar/state").json["connections"]
    assert connection["waiting"] == 1 and not connection["stopped"] and "Later" in titles(addon)
