# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The only way out for other programs leads to the public internet and nowhere else."""

from __future__ import annotations

import base64
import socket
from collections.abc import Iterator

import pytest

from tests.helpers import PUBLIC_IP, Answer, FakeWeb
from veil.security.outbound import OutboundError, page_address
from veil.security.proxy import PublicProxy


@pytest.fixture
def proxy(web: FakeWeb) -> Iterator[PublicProxy]:
    web.pages["site.example/film"] = Answer(200, body=b"film")
    with PublicProxy(web.client(), max_bytes=100_000) as proxy:
        yield proxy


def talk(proxy: PublicProxy, first: str, *headers: str, login: bool = True, then: bytes = b"") -> bytes:
    """Send a request and return everything that comes back."""
    password = base64.b64encode(proxy.url[7:].rpartition("@")[0].encode()).decode()
    lines = [first, *headers, *([f"Proxy-Authorization: Basic {password}"] if login else [])]
    with socket.create_connection(("127.0.0.1", proxy.port), 5) as connection:
        connection.sendall("\r\n".join([*lines, "", ""]).encode())
        data = b""
        try:
            while chunk := connection.recv(65536):
                data += chunk
                if then and b"200 Connection established\r\n\r\n" in data:
                    connection.sendall(then)
                    then = b""
        except ConnectionError:
            pass
        return data


def test_public_sites_can_be_reached(proxy: PublicProxy, web: FakeWeb) -> None:
    answer = talk(proxy, "GET http://site.example/film HTTP/1.1", "Host: other.example", "X-Test: 1")
    assert answer.startswith(b"HTTP/1.0 200") and answer.endswith(b"film")
    seen = web.requests[-1]
    assert seen.host == "site.example" and seen.headers["X-Test"] == "1"
    assert not any("proxy" in name.lower() for name in seen.headers)
    request = b"GET /film HTTP/1.1\r\nHost: site.example\r\nConnection: close\r\n\r\n"
    assert talk(proxy, "CONNECT site.example:443 HTTP/1.1", then=request).endswith(b"film")


@pytest.mark.parametrize(
    "target",
    ["127.0.0.1:443", "localhost:443", "[::1]:443", "10.0.0.1:443", "192.168.1.1:80", "169.254.169.254:80",
     "100.64.0.1:443", "0.0.0.0:80", "[::ffff:127.0.0.1]:443", "[fe80::1%25eth0]:443", "2130706433:80", "0x7f.1:80",
     "private.example:443", "mixed.example:443", "site.example:22", "site.example:8080", "site.example:0",
     "user@site.example:443", "site.example:443/x", "site.example", "", ":443", "a b:443"],
)  # fmt: skip
def test_everything_else_is_refused(proxy: PublicProxy, web: FakeWeb, target: str) -> None:
    web.addresses["private.example"] = [["192.168.0.10"]]
    web.addresses["mixed.example"] = [[PUBLIC_IP, "127.0.0.1"]]
    for name in ("127.0.0.1", "localhost", "2130706433", "0x7f.1"):
        web.addresses[name] = [["127.0.0.1"]]
    for name in (
        "::1",
        "10.0.0.1",
        "192.168.1.1",
        "169.254.169.254",
        "100.64.0.1",
        "0.0.0.0",
        "::ffff:127.0.0.1",
    ):
        web.addresses[name] = [[name]]
    refused = target != "site.example"  # Without a number this is the usual one.
    for first in (f"CONNECT {target} HTTP/1.1", f"GET http://{target}/film HTTP/1.1"):
        if not refused or (target.endswith("/x") and first.startswith("GET")):
            continue
        assert b" 200 " not in talk(proxy, first).partition(b"\r\n")[0], first
        assert web.connections == [] and web.requests == []


def test_an_address_that_changes_after_the_check_is_not_followed(proxy: PublicProxy, web: FakeWeb) -> None:
    web.addresses["site.example"] = [[PUBLIC_IP], ["127.0.0.1"]]
    assert talk(proxy, "GET http://site.example/film HTTP/1.1").endswith(b"film")
    assert web.connections == [PUBLIC_IP]  # The checked address itself, not the name.
    assert b" 403 " in talk(proxy, "GET http://site.example/film HTTP/1.1") and len(web.connections) == 1


@pytest.mark.parametrize(
    "first",
    ["GET file:///etc/passwd HTTP/1.1", "GET ftp://site.example/ HTTP/1.1", "GET /film HTTP/1.1", "TRACE http://site.example/ HTTP/1.1",
     "GET http://site.example/film", "nonsense", "GET https://site.example/film HTTP/1.1"],
)  # fmt: skip
def test_unusual_requests_are_refused(proxy: PublicProxy, web: FakeWeb, first: str) -> None:
    assert talk(proxy, first).startswith((b"HTTP/1.1 40",)) and web.connections == []


def test_other_programs_cannot_use_it(proxy: PublicProxy, web: FakeWeb) -> None:
    for header in ("X: 1", "Proxy-Authorization: Basic dmVpbDp3cm9uZw=="):
        assert b" 407 " in talk(proxy, "GET http://site.example/film HTTP/1.1", header, login=False)
    assert web.connections == []


def test_endless_answers_end(web: FakeWeb) -> None:
    def endless(write: object) -> None:
        for _ in range(10_000):
            write(b"x" * 10_000)  # type: ignore[operator]

    web.pages["site.example"] = Answer(200, chunks=endless)
    counted: list[int] = []
    with PublicProxy(web.client(), max_bytes=100_000, spend=counted.append) as proxy:
        assert len(talk(proxy, "GET http://site.example/ HTTP/1.1")) <= 100_000
        assert proxy.too_large and 0 < sum(counted) <= 100_000


def test_closing_ends_open_connections(web: FakeWeb) -> None:
    proxy = PublicProxy(web.client(), max_bytes=1000)
    with socket.create_connection(("127.0.0.1", proxy.port), 5) as waiting:
        waiting.sendall(b"GET http://")
        proxy.close()
        try:
            assert waiting.recv(100) in {
                b"",
                b"HTTP/1.1 400 Bad Request\r\nContent-Length: 0\r\nConnection: close\r\n\r\n",
            }
        except ConnectionError:
            pass


@pytest.mark.parametrize("url", ["http://a.example\r\nX: 1/", "http://a.example/ x", "http://a\\b.example/", "http:///x",
                                 "http://a.example:99999/", "http://[::1", "http://" + "a" * 300 + ".example/"])  # fmt: skip
def test_strange_addresses_are_refused(url: str) -> None:
    with pytest.raises(OutboundError):
        page_address(url)


def test_endless_and_too_many_requests_are_refused(
    proxy: PublicProxy, monkeypatch: pytest.MonkeyPatch
) -> None:
    for _ in range(20):  # The reason always arrives, although nobody reads the rest of the request.
        assert b"400 Bad Request" in talk(
            proxy, "GET http://site.example/film HTTP/1.1", f"X-Long: {'x' * 200_000}"
        )
    monkeypatch.setattr("veil.security.proxy.MAX_REQUESTS", 1)
    answers = [talk(proxy, "GET http://site.example/film HTTP/1.1") for _ in range(2)]
    assert b" 200 " in answers[0][:20] and b"429 Too Many Requests" in answers[1]


def test_a_window_needs_no_password_and_still_leads_nowhere_else(web: FakeWeb) -> None:
    web.pages["site.example/film"] = Answer(200, body=b"film")
    web.addresses["private.example"] = [["192.168.0.10"]]
    with PublicProxy(web.client(), max_bytes=100_000, login=False) as proxy:
        assert talk(proxy, "GET http://site.example/film HTTP/1.1", "User-Agent: Browser/1", login=False).endswith(b"film")  # fmt: skip
        assert proxy.agent == "Browser/1"
        for target in ("127.0.0.1:443", "private.example:443"):
            assert b" 403 " in talk(proxy, f"CONNECT {target} HTTP/1.1", login=False).partition(b"\r\n")[0]
        assert b" 405 " in talk(proxy, "GET /film HTTP/1.1", login=False), (
            "a website cannot use it as a server"
        )
