# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The checks before every answer, asked directly: also as a device in the network, which tests cannot be."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any, NamedTuple

import anyio
import pytest

from tests.helpers import PASSWORD, Browser
from veil.app import Application
from veil.network import Network
from veil.web.exchange import Endpoint, Exchange
from veil.web.guard import Guard

HERE, DEVICE, VEIL = "127.0.0.1", "192.168.7.20", "192.168.7.5"


class Said(NamedTuple):
    status: int
    headers: dict[str, str]
    body: bytes

    @property
    def code(self) -> str:
        return str(json.loads(self.body).get("code", ""))


def ask(guard: Guard, port: int, method: str = "GET", path: str = "/api/session", *, headers: Mapping[str, str] | None = None,
        more: tuple[tuple[str, str], ...] = (), body: bytes = b"", address: str = DEVICE, secure: bool = True) -> Said:  # fmt: skip
    """Ask like the web server does, with any address for the other side."""
    own = HERE if address == HERE else VEIL
    fields = {"host": f"{own}:{port}", **(headers or {})}
    scope = {
        "type": "http", "method": method, "path": path.partition("?")[0], "raw_path": path.partition("?")[0].encode(),
        "query_string": path.partition("?")[2].encode(), "scheme": "https" if secure else "http",
        "client": (address, 5000), "server": (own, port), "http_version": "1.1", "root_path": "",
        "headers": [(name.encode(), value.encode()) for name, value in (*fields.items(), *more)],
    }  # fmt: skip
    sent: list[Any] = []

    async def receive() -> dict[str, Any]:
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(message: Any) -> None:
        sent.append(message)

    anyio.run(guard, scope, receive, send)
    found = {name.decode().lower(): value.decode() for name, value in sent[0]["headers"]}
    return Said(sent[0]["status"], found, b"".join(part.get("body", b"") for part in sent[1:]))


@pytest.fixture
def guard(veil: Application, browser: Browser) -> Guard:
    guard = Guard(veil)
    guard.use(veil.own)
    return guard


@pytest.fixture
def open_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """As if the owner allowed other devices, without opening a port to them."""
    monkeypatch.setattr(Network, "allowed", property(lambda self: True))


def test_devices_are_refused_while_the_network_is_off(guard: Guard, browser: Browser) -> None:
    answer = ask(guard, browser.port)
    assert (answer.status, answer.code) == (403, "network_off")
    assert ask(guard, browser.port, address=HERE, secure=False).status == 200


@pytest.mark.usefixtures("open_network")
def test_devices_are_only_answered_over_https(guard: Guard, browser: Browser) -> None:
    assert ask(guard, browser.port).status == 200
    typed = ask(guard, browser.port, path="//evil.example/x?a=1", secure=False)
    assert typed.status == 307
    assert typed.headers["location"] == f"https://{VEIL}:{browser.port}/evil.example/x?a=1"
    refused = ask(guard, browser.port, "POST", "/api/login", secure=False, body=b"{}")
    assert (refused.status, refused.code) == (403, "not_encrypted")


@pytest.mark.usefixtures("open_network")
def test_the_cookie_of_a_device_belongs_to_this_address_over_https(guard: Guard, browser: Browser) -> None:
    body = json.dumps({"password": PASSWORD}).encode()
    headers = {"origin": f"https://{VEIL}:{browser.port}", "content-type": "application/json", "content-length": str(len(body))}  # fmt: skip
    cookie = ask(guard, browser.port, "POST", "/api/login", headers=headers, body=body).headers["set-cookie"]
    assert cookie.startswith("__Host-veil_session_")
    assert {"Secure", "HttpOnly", "SameSite=Strict", "Path=/"} <= {part.strip() for part in cookie.split(";")}


def test_two_names_for_the_server_are_refused(guard: Guard, browser: Browser) -> None:
    name = f"{HERE}:{browser.port}"
    answer = ask(guard, browser.port, address=HERE, secure=False, more=(("host", name),))
    assert (answer.status, answer.code) == (403, "wrong_host")


def test_a_body_without_a_clear_end_is_refused(guard: Guard, browser: Browser) -> None:
    origin = {"origin": f"http://{HERE}:{browser.port}", "content-type": "application/json"}
    for length in ({}, {"content-length": "2", "transfer-encoding": "chunked"}, {"content-length": "-1"}, {"content-length": "٢"}):  # fmt: skip
        answer = ask(guard, browser.port, "POST", "/api/login", headers={**origin, **length}, body=b"{}", address=HERE, secure=False)  # fmt: skip
        assert answer.status == 411, length


def test_a_fault_never_tells_what_is_inside(
    veil: Application, browser: Browser, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(exchange: Exchange) -> dict[str, Any]:
        raise RuntimeError("/somewhere/private and the key 12345")

    monkeypatch.setattr(
        "veil.web.guard.core_endpoints", lambda: [Endpoint("GET", "/api/broken", broken, public=True)]
    )
    guard = Guard(veil)
    guard.use(veil.own)
    answer = ask(guard, browser.port, path="/api/broken", address=HERE, secure=False)
    assert answer.status == 500
    assert (
        b"private" not in answer.body and b"12345" not in answer.body and b"RuntimeError" not in answer.body
    )
