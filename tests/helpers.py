# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Example sources and fake pages. All hosts use the reserved .example domain."""

from __future__ import annotations

import contextlib
import http.client
import ipaddress
import json
import socket
import ssl
import struct
import sys
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager, nullcontext
from dataclasses import dataclass, field, replace
from email.message import Message
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest

from tests.local_server import LocalServer
from veil.addons.booru.client import SourceClient
from veil.addons.booru.definition import SourceDefinition
from veil.core.job import UNFINISHED, Job
from veil.core.jobs import JobEngine
from veil.security.outbound import OutboundClient

PASSWORD = "correct-horse-ümlaut"
PUBLIC_IP = "93.184.215.14"

SOURCES: dict[str, Any] = {
    "local": {"alias": "Local Files", "local_path": ""},
    # Listing pages are parsed from HTML.
    "gallery": {
        "alias": "Gallery",
        "source_url": "https://gallery.example/index.php?page=post&s=list&tags=all",
        "source_img_path": "https://img.gallery.example/gallery//images/",
    },
    # Post API without credentials (XML).
    "openapi": {
        "alias": "Open API",
        "source_url": "https://open.example/index.php?page=post&s=list&tags=all",
        "source_img_path": "https://open.example//images/",
        "api": "dapi",
    },
    # Post API with credentials (JSON). No "api" field: this is the 0.9.24 format.
    "keyed": {
        "alias": "Keyed API",
        "source_url": "https://keyed.example/index.php?page=post&s=list&tags=all",
        "source_img_path": "https://cdn.keyed.example//images/",
        "user_id": "1234567",
        "api_key": "test-key",
    },
}

GALLERY_THUMB = "https://thumbs.gallery.example/gallery/thumbnails//105/thumbnail_abc123.jpg?119121"
OPEN_THUMB = "//open.example/thumbnails/2601/thumbnail_def456.jpg?28593006"
KEYED_THUMB = "https://cdn.keyed.example/thumbnails/1351/thumbnail_aaa111.jpg?18725463"


def definition(source_id: str) -> SourceDefinition:
    return SourceDefinition.from_dict(source_id, SOURCES[source_id])


def make_client(source_id: str) -> SourceClient:
    client = SourceClient(definition(source_id), min_interval=0, credentials=lambda: ("1234567", "test-key"),
                          environment=True)  # fmt: skip
    client.min_interval = 0
    return client


def thumb_html(post_id: int, thumb: str, title: str = "tag_a tag_b score:0 rating:Safe") -> str:
    return (
        f'<span class="thumb"><a id="p{post_id}" href="index.php?page=post&amp;s=view&amp;id={post_id}">'
        f'<img src="{thumb}" title="{title}"></a></span>'
    )


def page_offset(url: str) -> int:
    return int(parse_qs(urlsplit(url).query).get("pid", ["0"])[0])


def open_api_page(url: str, total: int, first_id: int = 900000) -> bytes:
    """One XML page of 20 posts out of ``total``."""
    start = page_offset(url) * 20
    rows = [
        f'<post id="{first_id + n}" file_url="https://open.example//images/2601/{n:040x}.jpg"'
        f' preview_url="//open.example/thumbnails/2601/thumbnail_{n:040x}.jpg" tags="tag_{n}" />'
        for n in range(start, min(start + 20, total))
    ]
    return f'<posts count="{total}">{"".join(rows)}</posts>'.encode()


@dataclass
class Answer:
    status: int = 200
    headers: dict[str, str] = field(default_factory=dict)
    body: bytes = b""
    chunks: Callable[[Callable[[bytes], None]], None] | None = None


@dataclass
class Seen:
    host: str
    path: str
    headers: dict[str, str]
    method: str = "GET"
    body: bytes = b""


class FakeWeb:
    """All websites of the test internet, served by one loopback server.

    Names resolve to a public address, but every connection ends here. TLS is
    replaced by plain sockets. test_outbound.py checks real TLS separately.
    """

    def __init__(self) -> None:
        self.pages: dict[str, Answer | Callable[[Seen], Answer]] = {}
        self.addresses: dict[str, list[list[str]]] = {}
        self.requests: list[Seen] = []
        self.connections: list[str] = []
        web = self

        class Site(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                seen = Seen(self.headers["Host"], self.path, dict(self.headers.items()), self.command, body)
                web.requests.append(seen)
                page = web.pages.get(f"{seen.host}{seen.path}", web.pages.get(seen.host, Answer(404)))
                answer = page(seen) if callable(page) else page
                self.send_response(answer.status)
                for name, value in answer.headers.items():
                    self.send_header(name, value)
                if answer.chunks is None and "Content-Length" not in answer.headers:
                    self.send_header("Content-Length", str(len(answer.body)))
                self.end_headers()
                try:
                    if answer.chunks is None:
                        self.wfile.write(answer.body)
                    else:
                        answer.chunks(self._write)
                except OSError:
                    pass

            do_POST = do_HEAD = do_PUT = do_PATCH = do_DELETE = do_GET

            def _write(self, data: bytes) -> None:
                self.wfile.write(data)

            def log_message(self, format: str, *args: Any) -> None:
                pass

        self._server = LocalServer(("127.0.0.1", 0), Site)
        self._server.daemon_threads = True
        self._thread = threading.Thread(target=self._server.serve_forever, kwargs={"poll_interval": 0.01})
        self._thread.start()

    def resolve(self, host: str) -> list[str]:
        """Answer from ``addresses``. Several entries are given out one after another."""
        with contextlib.suppress(ValueError):
            return [str(ipaddress.ip_address(host))]
        answers = self.addresses.get(host, [[PUBLIC_IP]])
        return answers.pop(0) if len(answers) > 1 else answers[0]

    def connect(self, address: str, timeout: float, port: int = 443) -> socket.socket:
        self.connections.append(address)
        return socket.create_connection(("127.0.0.1", self._server.server_address[1]), timeout)

    def client(self) -> OutboundClient:
        return OutboundClient(self.resolve, self.connect, lambda connection, host: connection)

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(5)


@dataclass
class Reply:
    status: int
    headers: Message  # Finds names in any case, like a browser.
    body: bytes

    @property
    def json(self) -> dict[str, Any]:
        value = json.loads(self.body)
        assert isinstance(value, dict)
        return value


def _connect(connection: http.client.HTTPConnection) -> None:
    """Windows keeps the port of every closed connection for two minutes, and has 16000 of them. Nothing was sent by then, so waiting for a free one is safe."""
    deadline = time.monotonic() + 240
    while True:
        try:
            connection.connect()
            return
        except OSError as exc:
            if getattr(exc, "winerror", None) != 10048 or time.monotonic() > deadline:
                raise
            time.sleep(0.25)


class Browser:
    """Talks to Veil like its own page does: with Origin, cookie and CSRF token."""

    def __init__(self, port: int, tls: ssl.SSLContext | None = None, host: str = "127.0.0.1") -> None:
        self.port = port
        self.tls = tls
        self.host = host
        self.cookie = ""
        self.csrf = ""
        self._line: http.client.HTTPConnection | None = None

    @contextmanager
    def one_line(self) -> Iterator[None]:
        """Send everything inside through a single connection. For thousands of requests, see ``_connect``."""
        self._line = self._new_line()
        with closing(self._line):
            _connect(self._line)
            yield
        self._line = None

    def _new_line(self) -> http.client.HTTPConnection:
        if self.tls:
            return http.client.HTTPSConnection(self.host, self.port, timeout=30, context=self.tls)
        return http.client.HTTPConnection(self.host, self.port, timeout=30)

    def send(
        self, method: str, path: str, body: Any = None, headers: dict[str, str | None] | None = None
    ) -> Reply:
        sent: dict[str, str | None] = {"Cookie": self.cookie or None}
        if method == "POST":
            sent |= {
                "Origin": f"{'https' if self.tls else 'http'}://{self.host}:{self.port}",
                "Content-Type": "application/json",
                "X-Veil-CSRF": self.csrf or None,
            }
        sent |= headers or {}
        connection = self._line or self._new_line()
        # Closed also when Veil ends in the middle of a request.
        with nullcontext() if self._line else closing(connection):
            if not self._line:
                _connect(connection)
            connection.request(
                method,
                path,
                body if body is None or isinstance(body, bytes) else json.dumps(body),
                {name: value for name, value in sent.items() if value is not None},
            )
            response = connection.getresponse()
            reply = Reply(response.status, response.headers, response.read())
            if sys.platform == "win32" and connection.sock and not self._line:
                # Everything arrived, so the port may be used again at once instead of after two minutes.
                connection.sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("HH", 1, 0))
        if cookie := reply.headers.get("Set-Cookie"):
            self.cookie = cookie.split(";", 1)[0]
        return reply

    def get(self, path: str, **headers: str) -> Reply:
        return self.send(
            "GET", path, headers={name.replace("_", "-"): value for name, value in headers.items()}
        )

    def post(self, path: str, body: Any = None) -> Reply:
        return self.send("POST", path, {} if body is None else body)

    def login(self, password: str = PASSWORD) -> Reply:
        reply = self.post("/api/login", {"password": password})
        self.csrf = reply.json.get("csrf", "")
        return reply


PATIENCE = 45.0  # Seconds. The computers of GitHub are sometimes several times slower than usual.


def wait_for(ready: Callable[[], object], seconds: float = PATIENCE) -> None:
    deadline = time.monotonic() + seconds
    while not ready():
        assert time.monotonic() < deadline, "waited too long"
        time.sleep(0.005)


def delete(path: Path) -> None:
    """Delete a file that Veil has just sent. Windows refuses that until the server has closed it, too."""

    def gone() -> bool:
        try:
            path.unlink()
        except PermissionError:
            return False
        return True

    wait_for(gone)


def finish(engine: JobEngine, job_id: str, seconds: float = PATIENCE) -> Job:
    """Wait for the end of a job."""

    def current() -> Job:
        job = engine.get(job_id)
        assert job is not None
        return job

    # Some jobs are forgotten a second after their end, and a slow computer may look later than that.
    job = current()
    if job.handler.keep < PATIENCE and (job.addon, job.kind) in engine._handlers:
        job.handler = engine._handlers[job.addon, job.kind] = replace(job.handler, keep=PATIENCE)
    wait_for(lambda: current().state not in UNFINISHED and job_id not in engine._running, seconds)
    return current()


@contextlib.contextmanager
def living_in(zone: str) -> Iterator[None]:
    """Move this computer to another time zone. Without a name, it stays where it is."""
    if not zone:
        yield
        return
    if sys.platform == "win32":
        pytest.skip("Windows cannot change the zone of one program.")
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("TZ", zone)
        time.tzset()
        yield
    time.tzset()
