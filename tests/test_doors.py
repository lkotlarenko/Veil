# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Every way into Veil keeps the same promises: a fresh session, a hard cookie and nothing that can be guessed."""

from __future__ import annotations

import re

import pytest

from tests.helpers import PASSWORD, Browser
from veil.app import Application
from veil.web.endpoints import all_endpoints

NEW = "seven green kettles"


def _token(browser: Browser) -> str:
    return browser.cookie.partition("=")[2]


def test_every_open_address_refuses_other_websites_and_forms(veil: Application, browser: Browser) -> None:
    stranger = Browser(browser.port)
    open_ones = [item.path for item in all_endpoints(veil.own) if item.public and item.method == "POST"]
    assert len(open_ones) >= 7
    for path in open_ones:
        for origin in (None, "null", "http://evil.example", f"http://127.0.0.1:{browser.port}.evil.example"):
            assert stranger.send("POST", path, {}, {"Origin": origin}).status == 403, (path, origin)
        for kind in (None, "text/plain", "application/x-www-form-urlencoded", "multipart/form-data"):
            assert stranger.send("POST", path, {}, {"Content-Type": kind}).status == 415, (path, kind)


def test_logging_in_never_keeps_a_session_that_was_there_before(browser: Browser) -> None:
    cookie, csrf = browser.cookie, browser.csrf
    browser.login()
    assert browser.cookie != cookie and browser.csrf != csrf
    planted = Browser(browser.port)
    planted.cookie, planted.csrf = cookie, csrf
    assert planted.get("/api/addons").status == 401, "the session from before the login has ended"


def test_a_made_up_cookie_is_never_taken_over(browser: Browser) -> None:
    victim = Browser(browser.port)
    name = browser.cookie.partition("=")[0]
    victim.cookie = f"{name}={'A' * 43}"
    victim.login()
    assert _token(victim) != "A" * 43


def test_a_new_password_logs_all_other_devices_out(browser: Browser) -> None:
    phone, cookie = Browser(browser.port), browser.cookie
    phone.login()
    reply = browser.post("/api/password", {"current": PASSWORD, "password": NEW})
    assert reply.status == 200
    assert phone.get("/api/addons").status == 401
    assert browser.cookie != cookie
    assert browser.get("/api/addons").status == 200


def test_the_token_of_one_device_is_worth_nothing_on_another(browser: Browser) -> None:
    phone = Browser(browser.port)
    phone.login()
    phone.csrf = browser.csrf
    assert phone.post("/api/logout").status == 403
    assert phone.get("/api/addons").status == 200


def test_nothing_that_opens_a_door_can_be_guessed(veil: Application, browser: Browser) -> None:
    """256 bits for sessions and their tokens, 192 for what is in a QR code, and never the same one twice."""
    seen: set[str] = set()
    for _ in range(4):
        browser.login()
        assert re.fullmatch(r"[A-Za-z0-9_-]{43}", _token(browser))
        assert re.fullmatch(r"[A-Za-z0-9_-]{43}", browser.csrf)
        pairing = veil.pairing.create("anna")
        assert re.fullmatch(r"[A-Za-z0-9_-]{32}", pairing.token)
        assert re.fullmatch(r"\d{6}", pairing.code)
        seen |= {_token(browser), browser.csrf, pairing.token}
    assert len(seen) == 12


@pytest.mark.parametrize("path", ["/api/login", "/api/logout"])
def test_the_cookie_is_out_of_reach_for_pages(browser: Browser, path: str) -> None:
    reply = browser.post(path, {"password": PASSWORD})
    cookie = reply.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=Strict" in cookie and "Path=/" in cookie
    assert "domain" not in cookie.lower()
