# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Another device logs in with a code instead of the password."""

from __future__ import annotations

import pytest

from tests.helpers import PASSWORD, Browser
from veil.app import Application
from veil.security import pairing
from veil.security.pairing import LIFETIME, MAX_WRONG, PairingStore
from veil.web import account, qr


class Clock:
    now = 0.0

    def __call__(self) -> float:
        return self.now


def test_token_and_code_work_once_together() -> None:
    store = PairingStore()
    first = store.create("anna")
    assert store.redeem(first.token) == "anna"
    assert not store.redeem(first.token) and not store.redeem(first.code)
    second = store.create("anna")
    assert store.redeem(f" {second.code[:3]} {second.code[3:]} "), "spaces help reading and do no harm"
    assert not store.redeem(second.token)


def test_codes_end_after_two_minutes_and_when_replaced_or_cancelled() -> None:
    clock = Clock()
    store = PairingStore(clock)
    old = store.create("anna")
    new = store.create("anna")
    assert not store.redeem(old.token)
    clock.now = LIFETIME
    assert not store.redeem(new.token)
    last = store.create("anna")
    store.cancel()
    assert not store.redeem(last.code)
    assert not store.redeem("")


def test_guessing_ends_the_pairing() -> None:
    store = PairingStore()
    pair = store.create("anna")
    wrong = f"{(int(pair.code) + 1) % 10**6:06}"
    assert not any(store.redeem(wrong) for _ in range(MAX_WRONG))
    assert not store.redeem(pair.code) and not store.redeem(pair.token)


def test_secrets_of_a_pairing_are_not_kept_readable() -> None:
    store = PairingStore()
    pair = store.create("anna")
    assert pair.token not in repr(vars(store)) and pair.code not in repr(vars(store))


@pytest.fixture
def allowed(veil: Application, monkeypatch: pytest.MonkeyPatch) -> None:
    """Network access without opening a real port to the network."""
    public = {"enabled": True, "can_change": True, "address": "https://192.168.1.5:8765/"}
    monkeypatch.setattr(type(veil.network), "allowed", property(lambda self: True))
    monkeypatch.setattr(veil.network, "public", lambda: public)
    monkeypatch.setattr(veil.network, "links", lambda: ["https://192.168.1.5:8765/"])


@pytest.mark.usefixtures("allowed")
def test_a_phone_logs_in_with_the_code(veil: Application, browser: Browser) -> None:
    offer = browser.post("/api/pairing").json
    phone = Browser(browser.port)
    assert phone.post("/api/pair", {"code": "000000" if offer["code"] != "000000" else "1"}).status == 401
    reply = phone.post("/api/pair", {"code": offer["code"]})
    assert reply.status == 200
    assert "HttpOnly" in reply.headers["Set-Cookie"] and PASSWORD not in str(reply.body)
    phone.csrf = reply.json["csrf"]
    assert phone.get("/api/addons").status == 200
    assert Browser(browser.port).post("/api/pair", {"code": offer["code"]}).status == 401
    assert any(event.kind == "paired" for event in veil.events._recent)


@pytest.mark.usefixtures("allowed")
def test_the_qr_code_holds_the_link(browser: Browser, monkeypatch: pytest.MonkeyPatch) -> None:
    links: list[str] = []
    real = qr.qr_code
    monkeypatch.setattr(qr, "qr_code", lambda text: links.append(text) or real(text))  # type: ignore[func-returns-value]
    offer = browser.post("/api/pairing").json
    address, _, token = links[0].partition("#pair=")
    assert address == "https://192.168.1.5:8765/"
    assert offer["qr"]["size"] >= 21 and offer["qr"]["path"].startswith("M0 0h7")
    assert token not in str({**offer, "qr": ""}), "the page only needs the picture and the short code"
    assert Browser(browser.port).post("/api/pair", {"code": token}).status == 200


def test_pairing_needs_a_logged_in_owner_and_an_open_network(veil: Application, browser: Browser) -> None:
    stranger = Browser(browser.port)
    assert stranger.post("/api/pairing").status == 401
    assert browser.post("/api/pairing").status == 400
    assert stranger.post("/api/pair", {"code": "123456"}).status == 401


def test_without_a_password_nobody_can_pair(veil: Application, server: Browser) -> None:
    pair = veil.pairing.create("anna")
    assert server.post("/api/pair", {"code": pair.token}).status == 401


@pytest.mark.usefixtures("allowed")
def test_guesses_are_slowed_down(browser: Browser, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pairing, "MAX_WRONG", 1000)
    phone = Browser(browser.port)
    browser.post("/api/pairing")
    statuses = [phone.post("/api/pair", {"code": f"x{n}"}).status for n in range(12)]
    assert 429 in statuses


@pytest.mark.usefixtures("allowed")
def test_other_websites_cannot_pair(browser: Browser) -> None:
    code = browser.post("/api/pairing").json["code"]
    reply = Browser(browser.port).send(
        "POST", "/api/pair", {"code": code}, {"Origin": "https://evil.example"}
    )
    assert reply.status == 403


# --- Changing and resetting the password ---


def test_the_password_can_be_changed_and_ends_other_sessions(veil: Application, browser: Browser) -> None:
    phone = Browser(browser.port)
    phone.login()
    new = "a brand new password"
    assert phone.post("/api/password", {"current": "wrong password", "password": new}).status == 403
    assert phone.post("/api/password", {"current": PASSWORD, "password": "short"}).status == 400
    assert veil.owner.verify(PASSWORD)
    reply = phone.post("/api/password", {"current": PASSWORD, "password": new})
    assert reply.status == 200 and veil.owner.verify(new)
    assert browser.get("/api/addons").status == 401
    assert Browser(browser.port).post("/api/password", {"current": new, "password": PASSWORD}).status == 401


def test_a_reset_needs_the_code_that_opens_on_this_computer(veil: Application, browser: Browser) -> None:
    stranger, new = Browser(browser.port), "a brand new password"
    assert stranger.post("/api/password/reset/link").status == 400, "there is no browser to open"
    opened: list[str] = []
    veil._open_browser = opened.append
    veil.setup_code._announce = veil._show_setup_page
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("veil.web.account.is_loopback", lambda address: False)
        assert stranger.post("/api/password/reset/link").status == 403, "another device in the network"
        assert not opened
    reply = stranger.post("/api/password/reset/link")
    assert reply.status == 200
    code = opened[0].partition("#reset=")[2]
    assert code and code.encode() not in reply.body
    assert stranger.post("/api/password/reset/link").status == 429, "a website must not open many tabs"
    assert stranger.post("/api/password/reset", {"code": "WRONG", "password": new}).status == 401
    assert veil.owner.verify(PASSWORD)
    assert stranger.post("/api/setup", {"code": code, "password": new}).status == 409
    assert stranger.post("/api/password/reset", {"code": code, "password": new}).status == 200
    assert veil.owner.verify(new)
    assert browser.get("/api/addons").status == 401
    again = Browser(browser.port).post("/api/password/reset", {"code": code, "password": PASSWORD})
    assert again.status == 401 and veil.owner.verify(new)


def test_other_devices_cannot_open_the_reset_page(
    veil: Application, browser: Browser, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[str] = []
    veil._open_browser = opened.append
    monkeypatch.setattr(account, "is_loopback", lambda address: False)
    assert Browser(browser.port).get("/api/session").json["can_reset"] is False
    assert Browser(browser.port).post("/api/password/reset/link").status == 403
    assert opened == []
