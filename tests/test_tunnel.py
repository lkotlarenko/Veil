# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The private way from outside. Tailscale is pretended, and the requests are real ones."""

from __future__ import annotations

import socket
import threading
from pathlib import Path
from typing import Any

import pytest

from tests.helpers import Browser, finish, wait_for
from tests.household import invite
from tests.tailscale import NAME, PHONE, FromOutside, Tailscale
from veil.app import Application
from veil.core import tailnet
from veil.core.errors import Problem
from veil.core.job import FAILED, SUCCEEDED, Job
from veil.security.forwarded import is_device
from veil.tunnel import Kept, Tunnel

AGREE = "https://login.tailscale.com/f/serve?node=nABC123"


@pytest.fixture
def scale(veil: Application) -> Tailscale:
    return Tailscale().put(veil)


def change(veil: Application, browser: Browser, what: str) -> Job:
    reply = browser.post("/api/tunnel", {"what": what})
    assert reply.status == 200, reply.body
    return finish(veil.jobs, reply.json["job"]["id"])


@pytest.fixture
def phone(veil: Application, browser: Browser, scale: Tailscale) -> FromOutside:
    assert change(veil, browser, "on").state == SUCCEEDED
    return FromOutside(browser.port)


# --- On and off ---


def test_one_press_turns_it_on_and_another_one_off(veil: Application, browser: Browser, scale: Tailscale) -> None:  # fmt: skip
    assert browser.get("/api/tunnel").json == {"ok": True, "state": "off", "on": False, "address": "", "name": NAME, "here": True}  # fmt: skip
    job = change(veil, browser, "on")
    assert job.state == SUCCEEDED and job.result == {"address": f"https://{NAME}/"}
    assert ["serve", "--bg", "--yes", "--https=443", f"http://127.0.0.1:{browser.port}"] in scale.asked
    now = browser.get("/api/tunnel").json
    assert (now["state"], now["on"], now["address"]) == ("on", True, f"https://{NAME}/")
    assert change(veil, browser, "off").result == {"left": False}
    assert scale.target() == "" and browser.get("/api/tunnel").json["state"] == "off"
    assert not any("funnel" in word or word == "reset" for words in scale.asked for word in words)


def test_what_others_pass_on_is_never_touched(veil: Application, browser: Browser, scale: Tailscale) -> None:
    scale.serves(443, "http://127.0.0.1:3000")
    scale.serves(8443, "http://127.0.0.1:4000", mount="/notes")
    assert change(veil, browser, "on").result == {"address": f"https://{NAME}:10000/"}
    assert FromOutside(browser.port, f"{NAME}:10000").get("/api/health").status == 200
    change(veil, browser, "off")
    assert (
        scale.target() == "http://127.0.0.1:3000"
        and scale.config["Web"][f"{NAME}:8443"]["Handlers"]["/notes"]
    )
    assert f"{NAME}:10000" not in scale.config["Web"]
    scale.serves(10000, "http://127.0.0.1:5000")
    before = str(scale.config)
    full = change(veil, browser, "on")
    assert full.state == FAILED and "every port" in full.error and str(scale.config) == before


def test_what_somebody_else_put_in_the_place_of_veil_stays(veil: Application, browser: Browser, scale: Tailscale) -> None:  # fmt: skip
    change(veil, browser, "on")
    scale.serves(443, "http://127.0.0.1:3000")
    assert browser.get("/api/tunnel").json["state"] == "lost"
    change(veil, browser, "off")
    assert scale.target() == "http://127.0.0.1:3000" and not veil.tunnel.is_open


@pytest.mark.parametrize(
    "state", ["NeedsLogin", "NeedsMachineAuth", "Stopped", "asleep", "gone", "old", "no name"]
)
def test_the_page_says_what_is_missing(
    veil: Application, browser: Browser, scale: Tailscale, state: str
) -> None:
    if state == "asleep":
        scale.awake = False
    elif state == "gone":
        scale.there = False
    elif state == "old":
        scale.version = "1.50.1"
    elif state == "no name":
        scale.name = "desk.example.org"
    else:
        scale.state = state
    wanted = {"NeedsLogin": "login", "NeedsMachineAuth": "waiting", "Stopped": "paused", "gone": "missing", "no name": "no_name"}  # fmt: skip
    assert browser.get("/api/tunnel").json["state"] == wanted.get(state, state)
    job = change(veil, browser, "on")
    assert job.state == FAILED and job.error and not veil.tunnel.is_open and scale.config == {}


def test_the_account_may_have_to_agree_first(veil: Application, browser: Browser, scale: Tailscale) -> None:
    scale.agree = AGREE
    assert change(veil, browser, "on").result == {"agree": AGREE}
    assert not veil.tunnel.is_open
    scale.agree = "https://login.tailscale.com.evil.example/f"
    assert change(veil, browser, "on").state == FAILED


def test_the_system_may_have_to_allow_it_first(
    veil: Application, browser: Browser, scale: Tailscale, monkeypatch: pytest.MonkeyPatch
) -> None:
    scale.denies = True
    assert change(veil, browser, "on").result == {"denied": True}
    monkeypatch.setattr("veil.core.tailnet.sys.platform", "linux")
    monkeypatch.setattr(tailnet, "find_binary", lambda name: Path("/usr/bin") / name)
    monkeypatch.setattr("veil.tunnel.getpass.getuser", lambda: "--operator=root;x")
    assert change(veil, browser, "allow").state == FAILED and scale.denies
    monkeypatch.setattr("veil.tunnel.getpass.getuser", lambda: "anna")
    assert change(veil, browser, "allow").state == SUCCEEDED and veil.tunnel.is_open
    assert next(words for words in scale.asked if "set" in words)[1:] == ["set", "--operator=anna"]


def test_it_is_never_open_to_the_internet(veil: Application, browser: Browser, scale: Tailscale) -> None:
    scale.config["AllowFunnel"] = {f"{NAME}:443": True}  # As if somebody had allowed that before.
    job = change(veil, browser, "on")
    assert job.state == SUCCEEDED, job.error
    assert job.result["address"] == f"https://{NAME}:8443/", "another port"
    scale.config["AllowFunnel"][f"{NAME}:8443"] = True
    assert browser.get("/api/tunnel").json["state"] == "public"
    assert browser.post("/api/tunnel/pairing").status == 400
    change(veil, browser, "off")
    scale.config = {}
    scale.listens = lambda: scale.config.update(AllowFunnel={f"{NAME}:443": True})
    assert change(veil, browser, "on").state == FAILED
    assert scale.target() == "" and not veil.tunnel.is_open


def test_nothing_else_is_ever_asked(scale: Tailscale) -> None:
    network = tailnet.Tailnet(lambda: Path("/usr/bin/tailscale"), scale._start)
    for port, target in ((22, "http://127.0.0.1:8765"), (443, "http://192.168.1.1:80"), (443, "--http=80"), (443, "http://127.0.0.1:80@evil"), (443, "/etc"), (443, "reset")):  # fmt: skip
        with pytest.raises(ValueError, match="never asks"):
            network.serve(port, target)
    for words in (("funnel", "443"), ("serve", "reset"), ("up",), ("set", "--advertise-exit-node")):
        with pytest.raises(ValueError, match="never asks"):
            network._ask(Path("/usr/bin/tailscale"), words)
    assert scale.asked == []


def test_it_follows_veil_to_another_port(veil: Application, browser: Browser, scale: Tailscale) -> None:
    change(veil, browser, "on")
    asked = len(scale.asked)
    veil.tunnel.follow()
    assert len(scale.asked) == asked, "nothing to do"
    scale.serves(443, "http://127.0.0.1:1")
    veil.tunnel._keep(Kept(NAME, 443, 1))
    veil.tunnel.follow()
    wait_for(lambda: all(job.finished for job in veil.jobs.all() if job.addon == "tunnel"))
    assert scale.target() == f"http://127.0.0.1:{browser.port}"


def test_another_computer_is_never_opened_by_itself(
    veil: Application, browser: Browser, scale: Tailscale
) -> None:
    """After a backup came back on a new computer, its owner decides again."""
    veil.tunnel._keep(Kept("old.tail1234.ts.net", 443, 1))
    veil.tunnel.follow()
    wait_for(lambda: all(job.finished for job in veil.jobs.all() if job.addon == "tunnel"))
    assert scale.config == {} and browser.get("/api/tunnel").json["state"] == "lost"


def test_it_is_remembered_and_removed_with_veil(
    veil: Application, browser: Browser, scale: Tailscale
) -> None:
    change(veil, browser, "on")
    assert Tunnel(veil, tailnet.Tailnet()).address == f"https://{NAME}/"
    veil.tunnel.leave()
    assert scale.target() == "" and Tunnel(veil, tailnet.Tailnet()).address == ""


def test_only_the_owner(veil: Application, browser: Browser, scale: Tailscale) -> None:
    anna = invite(veil, browser, "Anna").browser
    for path in ("/api/tunnel", "/api/tunnel/pairing"):
        assert anna.post(path, {"what": "on"}).status == 403
    assert anna.get("/api/tunnel").status == 403 and scale.asked == []


# --- Requests ---


def test_a_phone_outside_logs_in_like_everywhere(veil: Application, phone: FromOutside) -> None:
    assert phone.get("/api/session").json["authenticated"] is False, "no header logs anybody in"
    assert phone.get("/api/addons").status == 401
    assert phone.login("wrong").status == 401
    reply = phone.login()
    assert reply.status == 200
    cookie = reply.headers["Set-Cookie"]
    assert cookie.startswith("__Host-") and "; Secure" in cookie and "SameSite=Strict" in cookie
    assert phone.get("/api/addons").status == 200
    sessions = phone.get("/api/sessions").json["sessions"]
    assert next(item for item in sessions if item["current"])["address"] == PHONE
    assert phone.send("POST", "/api/logout", {}, {"X-Veil-CSRF": "x"}).status == 403


def test_outside_is_never_this_computer(veil: Application, phone: FromOutside, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    monkeypatch.setattr(veil, "_open_browser", lambda url: None)
    assert phone.get("/api/session").json["can_reset"] is False
    assert phone.post("/api/password/reset/link").status == 403
    local = {"Host": f"127.0.0.1:{phone.port}", "Origin": f"http://127.0.0.1:{phone.port}"}
    for more in ({}, {"X-Forwarded-For": None}, {"X-Forwarded-For": "127.0.0.1"}, {"X-Forwarded-Proto": None, "X-Forwarded-Host": None, "X-Forwarded-For": None}):  # fmt: skip
        reply = phone.send("POST", "/api/password/reset/link", {}, {**local, **more})
        assert (reply.status, reply.json["code"]) == (403, "wrong_host"), "a device can name any host"
    phone.login()
    assert phone.post("/api/tunnel", {"what": "allow"}).status == 403


@pytest.mark.parametrize(
    "headers",
    [
        {"Tailscale-Funnel-Request": "?1"},
        {"X-Forwarded-For": "203.0.113.7"},
        {"X-Forwarded-For": "127.0.0.1"},
        {"X-Forwarded-For": f"{PHONE}, 127.0.0.1"},
        {"X-Forwarded-For": None},
        {"X-Forwarded-Proto": "http"},
        {"Host": "other.tail1234.ts.net"},
        {"Host": f"{NAME}:8443"},
        {"Host": "localhost"},
    ],
)
def test_everything_else_that_is_passed_on_is_refused(phone: FromOutside, headers: dict[str, Any]) -> None:
    for path in ("/", "/api/health", "/api/session"):
        reply = phone.send("GET", path, None, headers)
        assert (reply.status, reply.json["code"]) == (403, "wrong_host")


def test_other_websites_cannot_use_the_name(phone: FromOutside) -> None:
    phone.login()
    for origin in ("https://evil.example", f"http://{NAME}", f"https://{NAME}:8443", "null", None):
        reply = phone.send("POST", "/api/logout", {}, {"Origin": origin})
        assert (reply.status, reply.json["code"]) == (403, "wrong_origin")


def test_the_name_alone_opens_nothing(phone: FromOutside, browser: Browser) -> None:
    assert browser.send("GET", "/api/health", None, {"Host": NAME}).status == 403


def test_after_turning_it_off_nobody_comes_in(veil: Application, browser: Browser, scale: Tailscale, phone: FromOutside) -> None:  # fmt: skip
    phone.login()
    assert phone.get("/api/addons").status == 200
    scale.awake = False  # Veil stops to answer, even if Tailscale cannot be asked.
    assert change(veil, browser, "off").result == {"left": True}
    assert phone.get("/api/addons").status == 403 and browser.get("/api/addons").status == 200


def test_a_code_works_once_and_only_from_a_private_address(veil: Application, browser: Browser, phone: FromOutside) -> None:  # fmt: skip
    offer = browser.post("/api/tunnel/pairing").json
    assert offer["address"] == f"https://{NAME}/" and offer["qr"]["path"]
    assert phone.post("/api/pair", {"code": offer["code"]}).status == 200
    assert phone.get("/api/addons").status == 200
    assert FromOutside(phone.port).post("/api/pair", {"code": offer["code"]}).status == 401


def test_guesses_from_outside_count_for_the_phone(phone: FromOutside, browser: Browser) -> None:
    for _ in range(12):
        last = phone.login("wrong")
    assert last.status == 429
    assert browser.login().status == 200, "this computer does not have to wait"


def test_addresses_of_devices() -> None:
    assert is_device("100.64.0.1") and is_device("fd7a:115c:a1e0::53")
    assert not any(
        map(is_device, ("100.128.0.1", "192.168.1.5", "127.0.0.1", "::1", "", "x", "100.64.0.1%eth0"))
    )


def test_without_a_password_nothing_opens(veil: Application, server: Browser, scale: Tailscale) -> None:
    with pytest.raises(Problem, match="password"):
        veil.tunnel.change("on")
    veil.tunnel._keep(Kept(NAME, 443, server.port))
    assert veil.tunnel.host == "" and FromOutside(server.port).get("/api/health").status == 403


def wait_quietly(event: threading.Event) -> None:
    event.wait(10)


def test_one_change_at_a_time(veil: Application, browser: Browser, scale: Tailscale) -> None:
    going = threading.Event()
    scale.listens = lambda: wait_quietly(going)
    first = browser.post("/api/tunnel", {"what": "on"}).json["job"]["id"]
    assert browser.post("/api/tunnel", {"what": "off"}).status == 409
    going.set()
    assert finish(veil.jobs, first).state == SUCCEEDED


@pytest.mark.parametrize("is_on", [True, False])
def test_strange_requests_are_refused(
    veil: Application, browser: Browser, scale: Tailscale, is_on: bool
) -> None:
    if is_on:
        change(veil, browser, "on")
    for host, senders in ((NAME, [PHONE, "127.0.0.1"]), ("", [PHONE]), (NAME, [])):
        lines = [
            f"Host: {host}",
            "X-Forwarded-Proto: https",
            *(f"X-Forwarded-For: {item}" for item in senders),
        ]
        with socket.create_connection(("127.0.0.1", browser.port), 10) as line:
            line.sendall(
                "\r\n".join(["GET /api/health HTTP/1.1", *lines, "Connection: close", "", ""]).encode()
            )
            assert line.makefile("rb").readline().split()[1] in {b"400", b"403"}, (host, senders)
