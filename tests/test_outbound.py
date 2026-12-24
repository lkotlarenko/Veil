# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The SSRF protection. Every connection in these tests ends on loopback."""

from __future__ import annotations

import gzip
import shutil
import socket
import ssl
import subprocess
import threading
import time
import tracemalloc
import zlib
from collections.abc import Callable
from pathlib import Path

import pytest

from tests.helpers import PUBLIC_IP, Answer, FakeWeb
from veil.security import outbound
from veil.security.outbound import OutboundClient, OutboundError, OutboundResponse, is_public_address


def fetch(web: FakeWeb, url: str, *, max_bytes: int = 10_000, total: float = 5.0) -> OutboundResponse:
    return web.client().open(
        url, headers={}, allow=lambda target: True, max_bytes=max_bytes, total_timeout=total
    )


@pytest.mark.parametrize(
    "address",
    ["127.0.0.1", "10.0.0.1", "172.16.0.1", "192.168.1.1", "169.254.169.254", "100.64.0.1", "100.127.255.255",
     "0.0.0.0", "224.0.0.1", "240.0.0.1", "255.255.255.255", "192.0.0.8", "192.0.2.1", "192.88.99.1", "198.18.0.1",
     "::", "::1", "fe80::1", "fe80::1%eth0", "fc00::1", "fd00:ec2::254", "fec0::1", "ff02::1", "2001:db8::1",
     "::ffff:127.0.0.1", "::ffff:8.8.8.8", "::127.0.0.1", "64:ff9b::7f00:1", "64:ff9b:1::1", "2002:7f00:1::", "2001:0:1::1",
     "3fff::1", "localhost", ""],
)  # fmt: skip
def test_addresses_that_are_not_on_the_internet(address: str) -> None:
    assert not is_public_address(address)


@pytest.mark.parametrize(
    "address", [PUBLIC_IP, "1.1.1.1", "100.63.255.255", "100.128.0.1", "2606:4700:4700::1111"]
)
def test_addresses_on_the_internet(address: str) -> None:
    assert is_public_address(address)


@pytest.mark.parametrize(
    "answers", [["127.0.0.1"], ["100.64.1.1"], [PUBLIC_IP, "192.168.1.1"], ["::ffff:10.0.0.1"], []]
)
def test_names_with_a_private_address_are_refused(web: FakeWeb, answers: list[str]) -> None:
    web.addresses["bad.example"] = [answers]
    with pytest.raises(OutboundError):
        fetch(web, "https://bad.example/")
    assert web.connections == []


def test_a_changing_dns_answer_cannot_move_the_connection(web: FakeWeb) -> None:
    web.addresses["rebind.example"] = [[PUBLIC_IP], ["127.0.0.1"]]
    web.pages["rebind.example"] = Answer(body=b"ok")
    with fetch(web, "https://rebind.example/") as response:
        assert response.read() == b"ok"
    assert web.connections == [PUBLIC_IP], "the connection must use the address that was checked"
    with pytest.raises(OutboundError):
        fetch(web, "https://rebind.example/")
    assert web.connections == [PUBLIC_IP]


@pytest.mark.parametrize(
    "target",
    ["https://inside.example/", "http://good.example/", "https://good.example:8443/", "https://user:pw@good.example/",
     "file:///etc/passwd"],
)  # fmt: skip
def test_every_redirect_is_checked(web: FakeWeb, target: str) -> None:
    web.addresses["inside.example"] = [["127.0.0.1"]]
    web.pages["good.example"] = Answer(302, {"Location": target})
    with pytest.raises(OutboundError):
        fetch(web, "https://good.example/")
    assert len(web.requests) == 1


def test_redirects_ask_for_permission_and_have_a_limit(web: FakeWeb) -> None:
    web.pages["good.example/start"] = Answer(302, {"Location": "https://other.example/"})
    web.pages["other.example"] = Answer(body=b"no")
    with pytest.raises(OutboundError, match="not an allowed address"):
        web.client().open(
            "https://good.example/start", headers={}, allow=lambda url: "good.example" in url, max_bytes=10
        )
    web.pages["good.example"] = Answer(302, {"Location": "/again"})
    with pytest.raises(OutboundError, match="too often"):
        fetch(web, "https://good.example/")
    web.pages["good.example/again"] = Answer(body=b"arrived")
    with fetch(web, "https://good.example/") as response:
        assert response.url == "https://good.example/again"


@pytest.mark.parametrize("encoding", ["gzip", "deflate"])
def test_a_compression_bomb_is_stopped_early(web: FakeWeb, encoding: str) -> None:
    packer = zlib.compressobj(9, zlib.DEFLATED, 31 if encoding == "gzip" else 15)
    megabyte = bytes(1024 * 1024)
    bomb = b"".join(packer.compress(megabyte) for _ in range(300)) + packer.flush()
    web.pages["bomb.example"] = Answer(body=bomb, headers={"Content-Encoding": encoding})
    tracemalloc.start()
    try:
        with fetch(web, "https://bomb.example/", max_bytes=2 * 1024 * 1024) as response:
            tracemalloc.reset_peak()
            with pytest.raises(OutboundError, match="too large"):
                response.read_decoded(1024 * 1024)
        assert tracemalloc.get_traced_memory()[1] < 8 * 1024 * 1024
    finally:
        tracemalloc.stop()


def test_compressed_pages_are_unpacked_completely(web: FakeWeb) -> None:
    text = b"".join(b"%d," % number for number in range(200_000))
    web.pages["page.example"] = Answer(body=gzip.compress(text), headers={"Content-Encoding": "gzip"})
    with fetch(web, "https://page.example/", max_bytes=10**7) as response:
        assert response.read_decoded(10**7) == text
    web.pages["page.example"] = Answer(body=gzip.compress(text)[:-20], headers={"Content-Encoding": "gzip"})
    with fetch(web, "https://page.example/", max_bytes=10**7) as response, pytest.raises(OutboundError):
        response.read_decoded(10**7)


def test_size_limit_applies_without_a_stated_length(web: FakeWeb) -> None:
    def endless(write: Callable[[bytes], None]) -> None:
        for _ in range(1000):
            write(b"x" * 1000)

    web.pages["big.example"] = Answer(chunks=endless)
    with fetch(web, "https://big.example/") as response, pytest.raises(OutboundError, match="too large"):
        while response.read():
            pass


def test_a_short_answer_is_an_error(web: FakeWeb) -> None:
    web.pages["short.example"] = Answer(body=b"half", headers={"Content-Length": "8"})
    with fetch(web, "https://short.example/") as response, pytest.raises(OutboundError):
        while response.read():
            pass


def test_dripping_servers_hit_the_total_deadline(web: FakeWeb) -> None:
    def drip(write: Callable[[bytes], None]) -> None:
        for _ in range(100):
            write(b"x")
            time.sleep(0.05)

    web.pages["slow.example"] = Answer(chunks=drip)
    started = time.monotonic()
    with fetch(web, "https://slow.example/", total=0.5) as response, pytest.raises(OutboundError):
        while response.read():
            pass
    assert time.monotonic() - started < 3


def test_dripping_headers_hit_the_deadline() -> None:
    listener = socket.create_server(("127.0.0.1", 0))

    def drip() -> None:
        connection, _address = listener.accept()
        with connection:
            try:
                connection.sendall(b"HTTP/1.1 200 OK\r\nX: ")
                for _ in range(200):
                    connection.sendall(b"x")
                    time.sleep(0.05)
            except OSError:
                pass

    thread = threading.Thread(target=drip)
    thread.start()
    client = OutboundClient(
        lambda host: [PUBLIC_IP],
        lambda address, timeout, port: socket.create_connection(listener.getsockname(), timeout),
        lambda connection, host: connection,
    )
    started = time.monotonic()
    with pytest.raises(OutboundError):
        client.open(
            "https://slow.example/", headers={}, allow=lambda url: True, max_bytes=10, connect_deadline=0.5
        )
    assert time.monotonic() - started < 3
    thread.join(5)
    listener.close()


def test_errors_never_contain_credentials(web: FakeWeb) -> None:
    web.addresses["bad.example"] = [["127.0.0.1"]]
    with pytest.raises(OutboundError) as caught:
        fetch(web, "https://bad.example/index.php?api_key=topsecret")
    assert "topsecret" not in str(caught.value)


@pytest.fixture(scope="module")
def certificate(tmp_path_factory: pytest.TempPathFactory) -> Path:
    openssl = shutil.which("openssl")
    if openssl is None:
        pytest.skip("openssl is needed to make a certificate")
    path = tmp_path_factory.mktemp("tls") / "both.txt"
    made = subprocess.run(
        [openssl, "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes", "-days", "2",
         "-subj", "/CN=tls.example", "-addext", "subjectAltName=DNS:tls.example", "-keyout", str(path), "-out", str(path) + ".crt"],
        capture_output=True, check=False,
    )  # fmt: skip
    if made.returncode:
        pytest.skip("this openssl cannot make the certificate")
    path.write_text(path.read_text() + Path(f"{path}.crt").read_text())
    return path


@pytest.mark.parametrize(
    ("host", "trusted", "works"),
    [("tls.example", True, True), ("other.example", True, False), ("tls.example", False, False)],
)
def test_certificates_are_checked_against_the_name(
    certificate: Path, monkeypatch: pytest.MonkeyPatch, host: str, trusted: bool, works: bool
) -> None:
    names: list[str | None] = []
    server_context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    server_context.load_cert_chain(certificate)
    server_context.sni_callback = lambda connection, name, context: names.append(name)
    listener = socket.create_server(("127.0.0.1", 0))

    def serve() -> None:
        plain, _address = listener.accept()
        try:
            with server_context.wrap_socket(plain, server_side=True) as connection:
                connection.recv(10_000)
                connection.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok")
        except OSError:
            pass

    thread = threading.Thread(target=serve)
    thread.start()
    client = OutboundClient(
        lambda name: [PUBLIC_IP],
        lambda address, timeout, port: socket.create_connection(listener.getsockname(), timeout),
    )
    if trusted:
        monkeypatch.setenv("SSL_CERT_FILE", f"{certificate}.crt")
    try:
        if works:
            with client.open(
                f"https://{host}/", headers={}, allow=lambda url: True, max_bytes=10
            ) as response:
                assert response.read() == b"ok"
                assert response.read() == b""
        else:
            with pytest.raises(OutboundError, match="certificate"):
                client.open(f"https://{host}/", headers={}, allow=lambda url: True, max_bytes=10)
    finally:
        thread.join(5)
        listener.close()
    assert names == [host]


def test_a_waiting_read_can_be_stopped_on_every_system(web: FakeWeb, monkeypatch: pytest.MonkeyPatch) -> None:
    """Windows does not wake a waiting read when the connection is shut down."""
    monkeypatch.setattr(outbound, "_shut_down", lambda _connection: None)
    monkeypatch.setattr(outbound, "WAKE_INTERVAL", 0.05)
    release = threading.Event()

    def stall(write: Callable[[bytes], None]) -> None:
        write(b"start")
        release.wait(10)

    web.pages["good.example"] = Answer(chunks=stall)
    try:
        with fetch(web, "https://good.example/") as response:
            assert response.read() == b"start"
            threading.Timer(0.2, response.abort).start()
            started = time.monotonic()
            with pytest.raises(OutboundError):
                response.read()
            assert time.monotonic() - started < 2
    finally:
        release.set()


def test_stopping_never_looks_like_the_end_of_the_file(web: FakeWeb) -> None:
    """Without an announced length, the end of the connection is the end of the file. Not so if Veil ends it."""
    release = threading.Event()

    def stall(write: Callable[[bytes], None]) -> None:
        write(b"start")
        release.wait(10)

    web.pages["good.example"] = Answer(chunks=stall)
    try:
        with fetch(web, "https://good.example/") as response:
            assert response.read() == b"start"
            threading.Timer(0.2, response.abort).start()  # While the next read is waiting.
            with pytest.raises(OutboundError):
                response.read()
    finally:
        release.set()


# --- More than reading a page ---


def test_a_form_is_sent_and_a_redirect_after_it_is_only_read(web: FakeWeb) -> None:
    web.pages["a.example"] = lambda seen: (
        Answer(302, {"Location": "/done", "Set-Cookie": "id=1"})
        if seen.path == "/form"
        else Answer(body=b"ok")
    )
    cookies = []
    with web.client().open(
        "https://a.example/form", method="POST", body=b"x=1", headers={"Content-Type": "text/plain"},
        allow=lambda url: True, max_bytes=100,
        answered=lambda url, headers: cookies.append((url, headers.get("Set-Cookie"))),
    ) as response:  # fmt: skip
        assert response.read() == b"ok"
    assert [(seen.method, seen.path, seen.body) for seen in web.requests] == [
        ("POST", "/form", b"x=1"),
        ("GET", "/done", b""),
    ]
    assert cookies == [("https://a.example/form", "id=1"), ("https://a.example/done", None)]
    web.pages["a.example"] = lambda seen: Answer(307, {"Location": "/b"}) if seen.path == "/a" else Answer()
    web.client().open(
        "https://a.example/a", method="PUT", body=b"y", headers={}, allow=lambda url: True, max_bytes=9
    ).close()
    assert (web.requests[-1].method, web.requests[-1].body) == ("PUT", b"y")


def test_a_secret_stays_with_its_host(web: FakeWeb) -> None:
    web.pages["a.example"] = Answer(302, {"Location": "https://b.example/"})
    web.pages["b.example"] = Answer(body=b"ok")
    web.client().open(
        "https://a.example/", allow=lambda url: True, max_bytes=100,
        headers=lambda url: {"Authorization": "secret"} if url.startswith("https://a.example/") else {},
    ).close()  # fmt: skip
    assert [seen.headers.get("Authorization") for seen in web.requests] == ["secret", None]


def test_a_request_cannot_be_bent(web: FakeWeb) -> None:
    web.pages["a.example"] = Answer(body=b"ok")
    odd = {"Host": "b.example", "content-length": "0", "Transfer-Encoding": "chunked", "X-Fine": "1"}
    web.client().open("https://a.example/", headers=odd, allow=lambda url: True, max_bytes=9).close()
    (seen,) = web.requests
    assert seen.host == "a.example"
    assert seen.headers["X-Fine"] == "1"
    assert not {"Transfer-Encoding", "Content-Length"} & set(seen.headers)
    for headers in ({"X": "a\r\nHost: b"}, {"X\r\nY": "1"}, {"X": "\u2028"}):
        with pytest.raises(OutboundError):
            web.client().open("https://a.example/", headers=headers, allow=lambda url: True, max_bytes=9)
    for method, body in (
        ("CONNECT", b""),
        ("TRACE", b""),
        ("GET / HTTP/1.1\r\nX:", b""),
        ("POST", b"x" * 5 * 1024**2),
    ):
        with pytest.raises(OutboundError):
            web.client().open(
                "https://a.example/",
                method=method,
                body=body,
                headers={},
                allow=lambda url: True,
                max_bytes=9,
            )
    assert len(web.requests) == 1


def test_an_address_without_encryption_needs_permission_and_never_follows_an_encrypted_one(
    web: FakeWeb,
) -> None:
    ports: list[int] = []

    def connect(address: str, timeout: float, port: int) -> socket.socket:
        ports.append(port)
        return web.connect(address, timeout, port)

    client = OutboundClient(web.resolve, connect, lambda connection, host: connection)

    def load(url: str, plain: bool = True) -> int:
        with client.open(url, headers={}, allow=lambda target: True, max_bytes=100, plain=plain) as answer:
            return answer.status

    web.pages["old.example/file"] = Answer(200, {}, b"file")
    web.pages["old.example/up"] = Answer(302, {"Location": "https://old.example/file"})
    web.pages["old.example/same"] = Answer(302, {"Location": "/file"})
    web.pages["new.example/down"] = Answer(302, {"Location": "http://old.example/file"})
    web.pages["new.example/up-and-down"] = Answer(302, {"Location": "https://new.example/down"})
    assert load("http://old.example/file") == load("http://old.example:80/file") == 200
    assert ports == [80, 80]
    assert load("http://old.example/up") == load("http://old.example/same") == 200
    assert ports[2:] == [80, 443, 80, 80]
    count = len(ports)
    for url, plain in (
        ("http://old.example/file", False), ("http://old.example:443/file", True), ("http://old.example:8765/", True),
        ("https://old.example:80/file", True), ("ftp://old.example/file", True), ("file:///etc/passwd", True),
        ("http://a:b@old.example/file", True), ("http://127.0.0.1/", True), ("http://169.254.169.254/", True),
        ("http://192.168.1.1/", True), ("http://[::1]/", True), ("http://100.64.0.1/", True),
    ):  # fmt: skip
        with pytest.raises(OutboundError):
            load(url, plain)
    with pytest.raises(OutboundError), client.open("http://old.example/file", headers={}, allow=lambda target: True, max_bytes=100):  # fmt: skip
        pass  # Who does not ask for it never gets an unencrypted address.
    assert len(ports) == count
    for url in ("https://new.example/down", "http://new.example/up-and-down"):
        with pytest.raises(OutboundError):
            load(url)
    assert ports[count:] == [443, 80, 443]
