# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""HTTPS, the network switch, first setup and live events, over real connections."""

from __future__ import annotations

import gc
import http.client
import selectors
import socket
import ssl
import time

import pytest

from tests.conftest import Serve
from tests.helpers import PASSWORD, Browser, wait_for
from veil.app import Application
from veil.core.folders import Folders
from veil.web import system


def trusting(veil: Application, port: int, host: str = "127.0.0.1") -> Browser:
    pem = veil.tls.authority_pem().decode()
    return Browser(port, ssl.create_default_context(cadata=pem), host)


def test_http_and_https_share_one_port(veil: Application, browser: Browser) -> None:
    secure = trusting(veil, browser.port)
    secure.login()
    reply = secure.get("/api/addons")
    assert reply.status == 200
    cookies = secure.post("/api/login", {"password": PASSWORD}).headers["Set-Cookie"]
    assert "Secure" in cookies and "HttpOnly" in cookies and "SameSite=Strict" in cookies
    assert browser.get("/api/addons").status == 200


def test_only_the_public_certificate_can_be_downloaded(veil: Application, browser: Browser) -> None:
    reply = browser.get("/api/certificate")
    assert reply.body == veil.tls.authority_pem()
    assert b"PRIVATE" not in reply.body
    assert Browser(browser.port).get("/api/certificate").status == 401
    status = browser.get("/api/certificate/status")
    assert b"PRIVATE" not in status.body


def test_a_page_on_http_cannot_change_things_over_https(veil: Application, browser: Browser) -> None:
    secure = trusting(veil, browser.port)
    secure.login()
    for origin in (f"http://127.0.0.1:{browser.port}", "https://evil.example", "null"):
        assert secure.send("POST", "/api/logout", {}, {"Origin": origin}).status == 403


def test_the_name_of_the_computer_needs_https(veil: Application, browser: Browser) -> None:
    """Otherwise another website could take over the name (DNS rebinding)."""
    (name, *_rest) = [*veil.tls._names(), "veilbox"]
    host: dict[str, str | None] = {"Host": f"{name}:{browser.port}"}
    assert browser.send("GET", "/api/health", None, host).status == 403


def test_the_network_switch_opens_and_closes_the_port(veil: Application, browser: Browser) -> None:
    assert not browser.get("/api/network").json["enabled"]
    assert veil.server.host == "127.0.0.1"
    reply = browser.post("/api/network", {"enabled": True})
    assert reply.status == 200 and reply.json["enabled"]
    assert veil.server.host == "0.0.0.0"
    assert browser.get("/api/network").json["address"].startswith("https://")
    assert browser.post("/api/network", {"enabled": False}).status == 200
    assert veil.server.host == "127.0.0.1"
    assert browser.get("/api/health").status == 200


def test_without_a_password_the_network_stays_closed(veil: Application, server: Browser) -> None:
    with pytest.raises(ValueError, match="password"):
        veil.network.switch(True)
    veil.settings.set("network", True)
    assert not veil.network.allowed


def test_the_setup_page_opens_with_a_one_time_code(folders: Folders, serve: Serve) -> None:
    opened: list[str] = []
    app = Application(folders, open_browser=opened.append)
    browser = serve(app)
    try:
        assert browser.get("/api/session").json["setup_in_browser"]
        assert browser.post("/api/setup/link", {}).status == 200
        assert browser.post("/api/setup/link", {}).status == 429, "a website must not open many tabs"
        address, _, code = opened[-1].partition("#setup=")
        assert address == f"http://127.0.0.1:{browser.port}/"
        assert code not in str(browser.get("/api/session").json)
        assert browser.post("/api/setup", {"code": "WRONG-CODE1", "password": PASSWORD}).status == 401
        assert browser.post("/api/setup", {"code": code, "password": PASSWORD}).status == 200
        assert app.owner.verify(PASSWORD)
        assert browser.post("/api/setup", {"code": code, "password": "another password"}).status >= 400
        assert app.owner.verify(PASSWORD)
    finally:
        app.close()


class Events:
    """A page that listens to live events."""

    def __init__(self, browser: Browser, last_id: str = "", *, path: str = "/api/events") -> None:
        self.connection = http.client.HTTPConnection("127.0.0.1", browser.port, timeout=10)
        headers = {"Cookie": browser.cookie}
        if last_id:
            headers["Last-Event-ID"] = last_id
        self.connection.request("GET", path, headers=headers)
        self.response = self.connection.getresponse()

    def until(self, text: str) -> str:
        seen = ""
        while text not in seen:
            line = self.response.readline().decode()
            assert line, f"the stream ended before {text!r}: {seen}"
            seen += line
        return seen

    def close(self) -> None:
        self.response.close()
        self.connection.close()


def test_live_events_continue_after_a_reconnect(veil: Application, browser: Browser) -> None:
    page = Events(browser)
    assert page.response.headers["Content-Type"].startswith("text/event-stream")
    wait_for(lambda: veil.events._subscriptions)
    veil.events.publish("job", {"n": "one"})
    page.until('"one"')
    seen = veil.events.last_id
    page.close()
    wait_for(lambda: veil.own.event_streams == 0)
    veil.events.publish("job", {"n": "two"})
    page = Events(browser, seen)
    text = page.until('"two"')
    assert '"one"' not in text
    page.close()


def test_a_page_goes_on_from_its_first_answer(veil: Application, browser: Browser) -> None:
    known = browser.get("/api/addons").json["last_event"]
    veil.events.publish("job", {"n": "between"})
    page = Events(browser, path=f"/api/events?after={known}")
    assert '"complete":true' in page.until('"between"')
    page.close()


def test_logging_out_ends_the_live_events(veil: Application, browser: Browser) -> None:
    page = Events(browser)
    wait_for(lambda: veil.events._subscriptions)
    browser.post("/api/logout-all", {})
    started = time.monotonic()
    while page.response.readline():
        pass
    assert time.monotonic() - started < 5
    page.close()


def test_the_number_of_event_streams_is_limited(
    veil: Application, browser: Browser, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(system, "MAX_EVENT_STREAMS", 1)
    page = Events(browser)
    wait_for(lambda: veil.own.event_streams == 1)
    assert browser.get("/api/events").status in {429, 503}
    page.close()


def test_stopping_is_quick_with_open_pages(veil: Application, browser: Browser) -> None:
    page = Events(browser)
    with socket.create_connection(("127.0.0.1", browser.port)):
        wait_for(lambda: veil.events._subscriptions)
        started = time.monotonic()
        veil.server.stop()
        while page.response.readline():
            pass
        assert time.monotonic() - started < 6
    page.close()


def test_connections_that_arrive_while_stopping_are_closed(veil: Application, serve: Serve) -> None:
    """The warning about unclosed sockets makes this test fail."""
    browser = serve(veil)
    clients = [socket.create_connection(("127.0.0.1", browser.port)) for _ in range(20)]
    veil.server.stop()
    for client in clients:
        client.settimeout(5)
        try:
            assert client.recv(1) == b""
        except ConnectionError:
            pass
        client.close()
    wait_for(lambda: not veil.server._open)
    gc.collect()


def test_the_loop_never_watches_a_closed_socket(
    veil: Application, browser: Browser, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Windows stops the whole server in this case. Linux says nothing."""
    closed: list[int] = []
    real_select = selectors.DefaultSelector.select

    def select(self: selectors.BaseSelector, timeout: float | None = None) -> object:
        closed.extend(
            key.fd
            for key in self.get_map().values()
            if isinstance(key.fileobj, socket.socket) and key.fileobj.fileno() < 0
        )
        return real_select(self, timeout)  # type: ignore[arg-type]

    monkeypatch.setattr(selectors.DefaultSelector, "select", select)
    assert browser.post("/api/network", {"enabled": True}).status == 200
    assert browser.post("/api/network", {"enabled": False}).status == 200
    veil.server.stop()
    wait_for(lambda: veil.server._listener.fileno() < 0)
    assert closed == []
