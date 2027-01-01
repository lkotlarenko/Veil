# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A small S3 and WebDAV server for the tests. Both keep their files in memory and only answer on this computer."""

from __future__ import annotations

import base64
import contextlib
import hashlib
import re
import socket
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler
from typing import Any
from urllib.parse import parse_qsl, unquote, urlsplit
from xml.sax.saxutils import escape

from tests.local_server import LocalServer
from veil.core.services.s3 import sign
from veil.security.outbound import OutboundClient
from veil.security.service_client import ServiceClient

AT_HOME = "192.168.7.20"
KEY, SECRET, BUCKET = "test-key", "test-secret-value", "box"  # Only for the server in this file.
USER, PASSWORD = "me", "test-password-value"


class Storage:
    """``files`` has whole paths without the bucket. ``trouble`` may answer a request instead of the server."""

    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}
        self.folders: set[str] = set()
        self.uploads: dict[str, dict[int, bytes]] = {}
        self.log: list[tuple[str, str]] = []
        self.heads: list[dict[str, str]] = []
        self.trouble: Callable[[str, str], int | None] = lambda method, path: None
        self.address = [AT_HOME]
        storage = self

        class Site(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def answer(self, status: int, body: bytes = b"", **headers: str) -> None:
                self.send_response(status)
                for name, value in {
                    "Content-Length": str(len(body)),
                    "Connection": "close",
                    **headers,
                }.items():
                    self.send_header(name.replace("_", "-"), value)
                self.end_headers()
                if self.command != "HEAD":
                    with contextlib.suppress(OSError):
                        self.wfile.write(body)

            def handle_any(self) -> None:
                self.close_connection = True
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                storage.log.append((self.command, self.path))
                storage.heads.append(dict(self.headers.items()))
                status = storage.trouble(self.command, self.path)
                if status is not None:
                    self.answer(
                        status, b"<Error><Code>Trouble</Code><Message>secret details</Message></Error>"
                    )
                elif self.path.startswith("/dav"):
                    self.dav(body)
                else:
                    self.s3(body)

            do_GET = do_HEAD = do_PUT = do_POST = do_DELETE = do_PROPFIND = do_MKCOL = do_MOVE = handle_any

            def send_file(self, data: bytes) -> None:
                wanted = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range") or "")
                if not wanted:
                    self.answer(200, data)
                    return
                first, last = int(wanted[1]), int(wanted[2] or len(data) - 1)
                self.answer(206, data[first : last + 1], Content_Range=f"bytes {first}-{last}/{len(data)}")

            # --- S3 ---

            def refuse(self, status: int, code: str) -> None:
                self.answer(
                    status, f"<Error><Code>{code}</Code><Message>secret details</Message></Error>".encode()
                )

            def s3(self, body: bytes) -> None:
                parts = urlsplit(self.path)
                query = dict(parse_qsl(parts.query, keep_blank_values=True))
                given = self.headers.get("Authorization") or ""
                if f"Credential={KEY}/" not in given:
                    return self.refuse(403, "InvalidAccessKeyId")
                stamp = datetime.strptime(self.headers["X-Amz-Date"], "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
                payload = self.headers["X-Amz-Content-Sha256"]
                _, right = sign(self.command, self.headers["Host"], parts.path, query, payload, key=KEY, secret=SECRET, region="us-east-1", now=stamp)  # fmt: skip
                if right["Authorization"] != given:
                    return self.refuse(403, "SignatureDoesNotMatch")
                if hashlib.sha256(body).hexdigest() != payload:
                    return self.refuse(400, "XAmzContentSHA256Mismatch")
                _, bucket, *rest = unquote(parts.path).split("/", 2)
                name = rest[0] if rest else ""
                if bucket != BUCKET:
                    return self.refuse(404, "NoSuchBucket")
                if not name:
                    return self.s3_list(query)
                if self.command == "PUT" and "uploadId" in query:
                    storage.uploads[query["uploadId"]][int(query["partNumber"])] = body
                    return self.answer(200, ETag=f'"{hashlib.md5(body, usedforsecurity=False).hexdigest()}"')
                if self.command == "PUT":
                    storage.files[name] = body
                    return self.answer(200, ETag='"tag"')
                if self.command == "POST" and "uploads" in query:
                    storage.uploads["up1"] = {}
                    return self.answer(200, b"<R><UploadId>up1</UploadId></R>")
                if self.command == "POST":
                    found = storage.uploads.pop(query["uploadId"])
                    storage.files[name] = b"".join(found[number] for number in sorted(found))
                    return self.answer(
                        200, b"<CompleteMultipartUploadResult></CompleteMultipartUploadResult>"
                    )
                if self.command == "DELETE":
                    if "uploadId" in query:
                        storage.uploads.pop(query["uploadId"], None)
                    else:
                        storage.files.pop(name, None)
                    return self.answer(204)
                if name not in storage.files:
                    return self.refuse(404, "NoSuchKey")
                return self.send_file(storage.files[name])

            def s3_list(self, query: dict[str, str]) -> None:
                prefix, most = (
                    query.get("prefix", ""),
                    min(int(query.get("max-keys", 1000)), 3),
                )  # Small pages.
                names = sorted(name for name in storage.files if name.startswith(prefix) and "/" not in name[len(prefix) :])  # fmt: skip
                names = [name for name in names if name > query.get("continuation-token", "")]
                shown = "".join(f"<Contents><Key>{escape(name)}</Key><Size>{len(storage.files[name])}</Size></Contents>" for name in names[:most])  # fmt: skip
                more = f"<IsTruncated>true</IsTruncated><NextContinuationToken>{escape(names[most - 1])}</NextContinuationToken>" if len(names) > most else ""  # fmt: skip
                self.answer(200, f"<ListBucketResult>{shown}{more}</ListBucketResult>".encode())

            # --- WebDAV ---

            def dav(self, body: bytes) -> None:
                login = "Basic " + base64.b64encode(f"{USER}:{PASSWORD}".encode()).decode()
                if self.headers.get("Authorization") != login:
                    return self.answer(401)
                name = unquote(urlsplit(self.path).path).removeprefix("/dav").strip("/")
                above = name.rpartition("/")[0]
                if self.command == "MKCOL":
                    known = name in storage.folders
                    storage.folders.add(name)
                    return self.answer(405 if known else 201)
                if self.command == "PUT":
                    if above and above not in storage.folders:
                        return self.answer(409)
                    storage.files[name] = body
                    return self.answer(201)
                if self.command == "MOVE":
                    goal = unquote(urlsplit(self.headers["Destination"]).path).removeprefix("/dav").strip("/")
                    storage.files[goal] = storage.files.pop(name)
                    return self.answer(201)
                if self.command == "DELETE":
                    return self.answer(204 if storage.files.pop(name, None) is not None else 404)
                if self.command == "PROPFIND":
                    return self.dav_look(name, self.headers.get("Depth") or "")
                if name not in storage.files:
                    return self.answer(404)
                return self.send_file(storage.files[name])

            def dav_look(self, name: str, depth: str) -> None:
                def one(path: str) -> str:
                    kind = "<D:resourcetype/>" + f"<D:getcontentlength>{len(storage.files[path])}</D:getcontentlength>" if path in storage.files else "<D:resourcetype><D:collection/></D:resourcetype>"  # fmt: skip
                    return f"<D:response><D:href>/dav/{escape(path)}</D:href><D:propstat><D:prop>{kind}</D:prop></D:propstat></D:response>"

                if name and name not in storage.files and name not in storage.folders:
                    return self.answer(404)
                shown = [name]
                if depth == "1":
                    shown += [path for path in (*storage.files, *storage.folders) if path != name and path.rpartition("/")[0] == name]  # fmt: skip
                self.answer(207, f'<?xml version="1.0"?><D:multistatus xmlns:D="DAV:">{"".join(map(one, shown))}</D:multistatus>'.encode())  # fmt: skip

            def log_message(self, format: str, *args: Any) -> None:
                pass

        self._server = LocalServer(("127.0.0.1", 0), Site)
        self._server.daemon_threads = True
        self._thread = threading.Thread(target=self._server.serve_forever, kwargs={"poll_interval": 0.01})
        self._thread.start()

    def connect(self, address: str, timeout: float, port: int = 443) -> socket.socket:
        return socket.create_connection(("127.0.0.1", self._server.server_address[1]), timeout)

    def outbound(self) -> OutboundClient:
        return OutboundClient(lambda host: self.address, self.connect, lambda connection, host: connection)

    def client(self) -> ServiceClient:
        return ServiceClient(self.outbound(), lambda address, port: False)

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(5)


S3 = {"url": "https://nas.local:9000", "bucket": BUCKET, "region": "", "key": KEY, "secret": SECRET, "folder": "", "home": True, "plain": False}  # fmt: skip
DAV = {"url": "https://nas.local:5006/dav", "user": USER, "password": PASSWORD, "folder": "", "home": True, "plain": False}  # fmt: skip
