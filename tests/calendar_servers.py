# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A small calendar server for the tests. It keeps everything in memory and only answers on this computer."""

from __future__ import annotations

import base64
import contextlib
import hashlib
import re
import socket
import threading
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler
from typing import Any
from urllib.parse import unquote
from xml.sax.saxutils import escape

from tests.local_server import LocalServer
from veil.security.outbound import OutboundClient
from veil.security.service_client import ServiceClient

USER, PASSWORD = "me", "test-password-value"  # Only for the server in this file.
HOST = "dav.example.org"
AT_HOME = "192.168.7.20"
PUBLIC = "93.184.216.34"
EVENT = "BEGIN:VCALENDAR\nVERSION:2.0\nBEGIN:VEVENT\nUID:{uid}\nSUMMARY:{title}\nDTSTART:{start}\nDTEND:{start}\nEND:VEVENT\nEND:VCALENDAR\n"
Answer = tuple[int, bytes, dict[str, str]]


def event(uid: str, title: str, start: str = "20260310T090000") -> bytes:
    return EVENT.format(uid=uid, title=title, start=start).encode()


class CalendarServer:
    """``files`` has the path of each event. ``answers`` may answer a request instead of the server."""

    def __init__(self) -> None:
        self.calendars = {"/cal/me/home/": "Home & garden", "/cal/me/work/": "Work"}
        self.read_only: set[str] = set()
        self.files: dict[str, bytes] = {}
        self.log: list[tuple[str, str, dict[str, str]]] = []
        self.answers: Callable[[str, str, bytes], Answer | None] = lambda method, path, body: None
        self.addresses: dict[str, list[str]] = {}
        self.usual = [PUBLIC]
        self.hides_etag = False
        server = self

        class Site(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def answer(self, status: int, body: bytes = b"", headers: dict[str, str] | None = None) -> None:
                self.send_response(status)
                for name, value in {
                    "Content-Length": str(len(body)),
                    "Connection": "close",
                    **(headers or {}),
                }.items():
                    self.send_header(name, value)
                self.end_headers()
                with contextlib.suppress(OSError):
                    self.wfile.write(body)

            def handle_any(self) -> None:
                self.close_connection = True
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                path = unquote(self.path)
                server.log.append((self.command, path, dict(self.headers.items())))
                if (own := server.answers(self.command, path, body)) is not None:
                    return self.answer(*own)
                given = self.headers.get("Authorization") or ""
                if given != "Basic " + base64.b64encode(f"{USER}:{PASSWORD}".encode()).decode():
                    return self.answer(401)
                self.answer(*server.reply(self.command, path, body, dict(self.headers.items())))

            do_GET = do_PUT = do_DELETE = do_PROPFIND = do_REPORT = handle_any

            def log_message(self, format: str, *args: Any) -> None:
                pass

        self._server = LocalServer(("127.0.0.1", 0), Site)
        self._server.daemon_threads = True
        self._thread = threading.Thread(target=self._server.serve_forever, kwargs={"poll_interval": 0.01})
        self._thread.start()

    @staticmethod
    def etag(data: bytes) -> str:
        return f'"{hashlib.sha256(data).hexdigest()[:16]}"'

    def _inside(self, folder: str) -> list[str]:
        return [path for path in self.files if path.startswith(folder)]

    def reply(self, method: str, path: str, body: bytes, headers: dict[str, str]) -> Answer:
        if method == "PROPFIND":
            if path in {"/", "/.well-known/caldav"} or path == "/cal/":
                return many(
                    one(
                        path,
                        "<d:current-user-principal><d:href>/cal/person/me/</d:href></d:current-user-principal>",
                    )
                )
            if path == "/cal/person/me/":
                return many(one(path, "<c:calendar-home-set><d:href>/cal/me/</d:href></c:calendar-home-set>"))
            if path == "/cal/me/":
                shown = [one(path, "<d:resourcetype><d:collection/></d:resourcetype>")]
                return many(*shown, *(self._about(item) for item in self.calendars))
            if path in self.calendars:
                return many(self._about(path))
            return 404, b"", {}
        if method == "REPORT" and path in self.calendars:
            if b"calendar-multiget" in body:
                asked = [unquote(item) for item in re.findall(r"<d:href>([^<]*)</d:href>", body.decode())]
                return many(
                    *(
                        one(
                            item,
                            f"<d:getetag>{escape(self.etag(self.files[item]))}</d:getetag><c:calendar-data>{escape(self.files[item].decode())}</c:calendar-data>",
                        )
                        for item in asked
                        if item in self.files
                    )
                )
            return many(
                *(
                    one(item, f"<d:getetag>{escape(self.etag(self.files[item]))}</d:getetag>")
                    for item in self._inside(path)
                )
            )
        old = self.files.get(path)
        if method in {"PUT", "DELETE"}:
            if any(path.startswith(item) for item in self.read_only):
                return 403, b"", {}
            wanted = headers.get("If-Match")
            if (wanted and (old is None or wanted != self.etag(old))) or (
                headers.get("If-None-Match") == "*" and old is not None
            ):
                return 412, b"", {}
        if method == "PUT":
            self.files[path] = body
            return 201, b"", {} if self.hides_etag else {"ETag": self.etag(body)}
        if method == "DELETE":
            return (204 if self.files.pop(path, None) is not None else 404), b"", {}
        return 404, b"", {}

    def _about(self, path: str) -> str:
        state = self.etag(repr([(name, self.files[name]) for name in self._inside(path)]).encode())
        rights = "<d:read/>" if path in self.read_only else "<d:read/></d:privilege><d:privilege><d:write/>"
        return one(path, f"<d:resourcetype><d:collection/><c:calendar/></d:resourcetype><d:displayname>{escape(self.calendars[path])}</d:displayname>"
                         f"<a:calendar-color>#FF2D55FF</a:calendar-color><s:getctag>{escape(state)}</s:getctag>"
                         f"<d:current-user-privilege-set><d:privilege>{rights}</d:privilege></d:current-user-privilege-set>")  # fmt: skip

    def connect(self, address: str, timeout: float, port: int = 443) -> socket.socket:
        return socket.create_connection(("127.0.0.1", self._server.server_address[1]), timeout)

    def outbound(self) -> OutboundClient:
        return OutboundClient(
            lambda host: self.addresses.get(host, self.usual),
            self.connect,
            lambda connection, host: connection,
        )

    def client(self) -> ServiceClient:
        return ServiceClient(self.outbound(), lambda address, port: address == PUBLIC and port == 8765)

    def asked(self, method: str) -> list[str]:
        return [path for command, path, _ in self.log if command == method]

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(5)


def one(path: str, properties: str) -> str:
    return f"<d:response><d:href>{escape(path)}</d:href><d:propstat><d:prop>{properties}</d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response>"


def many(*responses: str, before: str = "") -> Answer:
    spaces = 'xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav" xmlns:s="http://calendarserver.org/ns/" xmlns:a="http://apple.com/ns/ical/"'
    return (
        207,
        f'<?xml version="1.0"?>{before}<d:multistatus {spaces}>{"".join(responses)}</d:multistatus>'.encode(),
        {},
    )
