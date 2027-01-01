# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""One request and its answer, as the routes see them."""

from __future__ import annotations

import re
import urllib.parse
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from email.utils import formatdate
from typing import TYPE_CHECKING, Any, BinaryIO

import anyio
import anyio.to_thread
from starlette.responses import Response
from starlette.types import Receive, Scope, Send

from veil.core.errors import Problem
from veil.core.routes import MAX_BODY, FileReply, Receiver, RemoteReply, Reply, StreamReply
from veil.security.auth import Session
from veil.security.paths import open_regular

if TYPE_CHECKING:
    from veil.app import Application
    from veil.core.stands import Stand
    from veil.space import Space

CHUNK = 256 * 1024
ACCEPTED = "veil.accepted"  # The guard tells the server that a long upload is welcome.
MAX_STREAMS = 48
_RANGE = re.compile(r"bytes=(\d{0,18})-(\d{0,18})")
_streams = anyio.CapacityLimiter(MAX_STREAMS)

BrowserSession = Session[dict[str, Any]]


@dataclass
class Exchange:
    """A checked request. Public routes may run without a session.

    ``app`` is the space of whoever is logged in, and everything that a route can reach by it belongs to this person.
    ``host`` is the computer. It is only there for the owner, so that a route which forgot to say ``owner`` is closed too.
    """

    door: Application  # For the guard, and for routes that have to decide themselves who gets in.
    method: str
    path: str
    address: str
    secure: bool
    headers: Mapping[str, str]
    session_or_none: BrowserSession | None = None
    space: Space | None = None  # Chosen by the guard, only by the session.
    new_cookie: str = ""
    forget_cookie: bool = False
    data: dict[str, Any] = field(default_factory=dict)
    params: dict[str, str] = field(default_factory=dict)
    held: Space | None = None  # It stays open until the answer has ended.
    stand: Stand | None = None  # The addon that has to stay awake until the answer has ended.
    tunnel: bool = False  # It came through the private way from outside, see ``tunnel``.

    @property
    def session(self) -> BrowserSession:
        if self.session_or_none is None:
            raise Problem("Please log in.", status=401, code="login_required")
        return self.session_or_none

    @property
    def app(self) -> Space:
        if self.space is None:
            raise Problem("Please log in.", status=401, code="login_required")
        return self.space

    @property
    def host(self) -> Application:
        if not self.app.is_owner:
            raise owner_only()
        return self.door

    @property
    def byte_range(self) -> str:
        value = self.headers.get("range", "").strip()
        return value if _RANGE.fullmatch(value) else ""

    def text(self, name: str, limit: int = 500) -> str:
        value = self.data.get(name, "")
        return value[:limit] if isinstance(value, str) else ""

    def number(self, name: str, default: int = 0) -> int:
        value = self.data.get(name, default)
        return min(value, 10**9) if type(value) is int else default


def owner_only() -> Problem:
    return Problem("Only the owner of this Veil can do this.", status=403, code="owner_only")


@dataclass(frozen=True)
class Endpoint:
    """An address of the API. Handlers run in a thread."""

    method: str
    path: str
    handler: Callable[[Exchange], Reply | Response]
    public: bool = False
    owner: bool = False  # Whether this belongs to the computer. Members of the household get 403.
    max_body: int = MAX_BODY
    upload: Callable[[Exchange, int], Receiver] | None = None  # Instead of JSON, the body is a file.


class StreamInterruptedError(Exception):
    """The answer has started but cannot be finished. The connection must close."""


class BlockingStream(Response):
    """Sends data from a blocking source and stops as soon as the browser leaves."""

    def __init__(self, status: int, headers: dict[str, str], media_type: str, read: Callable[[int], bytes],
                 close: Callable[[], None], abort: Callable[[], None] = lambda: None) -> None:  # fmt: skip
        super().__init__(status_code=status, headers=headers, media_type=media_type)
        if "content-length" not in headers:
            del self.headers["content-length"]
        self._read = read
        self._close = close
        self._abort = abort

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        gone, problem = False, False

        async def watch(cancel: Callable[[], None]) -> None:
            nonlocal gone
            while (await receive())["type"] != "http.disconnect":
                pass
            gone = True
            self._abort()
            cancel()

        try:
            async with anyio.create_task_group() as group:
                group.start_soon(watch, group.cancel_scope.cancel)
                await send(
                    {"type": "http.response.start", "status": self.status_code, "headers": self.raw_headers}
                )
                try:
                    while chunk := await anyio.to_thread.run_sync(self._read, CHUNK, limiter=_streams):
                        await send({"type": "http.response.body", "body": chunk, "more_body": True})
                    await send({"type": "http.response.body", "body": b"", "more_body": False})
                except Exception:
                    # Closing early tells the browser that data is missing.
                    problem = True
                group.cancel_scope.cancel()
        finally:
            with anyio.CancelScope(shield=True):
                await anyio.to_thread.run_sync(self._close, limiter=_streams)
        if problem and not gone:
            raise StreamInterruptedError


def content_disposition(filename: str) -> str:
    """Name a download in ASCII for old clients and in UTF-8 for all others."""
    name = re.sub(r"[\x00-\x1f\x7f]", "", filename) or "download"
    fallback = re.sub(r'[^\x20-\x7e]|["\\]', "_", name).strip()
    encoded = urllib.parse.quote(name.encode("utf-8", "replace"), safe="!#$&+-.^_`|~")
    return f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{encoded}"


def requested_range(value: str, size: int) -> tuple[int, int] | None:
    """Return first and last byte, None for the whole file, or raise IndexError."""
    match = _RANGE.fullmatch(value)
    if match is None or not (match[1] or match[2]):
        return None  # Several ranges are allowed to be answered with the whole file.
    if match[1]:
        start, end = int(match[1]), int(match[2]) if match[2] else size - 1
    else:
        start, end = max(0, size - int(match[2])), size - 1
    if start >= size or end < start or (not match[1] and int(match[2]) == 0):
        raise IndexError
    return start, min(end, size - 1)


def _part(file: BinaryIO, length: int) -> Callable[[int], bytes]:
    remaining = length

    def read(size: int) -> bytes:
        nonlocal remaining
        chunk = file.read(min(size, remaining))
        if not chunk and remaining:
            raise OSError("The file became shorter.")
        remaining -= len(chunk)
        return chunk

    return read


_KEEP = "private, max-age=31536000, immutable"
# Several people may use one browser. What it keeps for one session is not an answer for another one.
_PERSONAL = {"vary": "Cookie"}


def file_response(reply: FileReply, byte_range: str) -> Response:
    try:
        file, info = open_regular(reply.path)
    except OSError:
        raise Problem("The file no longer exists.", status=404) from None
    size = info.st_size
    headers = {
        "accept-ranges": "bytes",
        "last-modified": formatdate(info.st_mtime, usegmt=True),
        "cache-control": _KEEP if reply.immutable else "private, no-store",
        **_PERSONAL,
    }
    try:
        wanted = requested_range(byte_range, size)
    except IndexError:
        file.close()
        return Response(status_code=416, headers={**headers, "content-range": f"bytes */{size}"})
    start, end = wanted or (0, size - 1)
    if wanted:
        headers["content-range"] = f"bytes {start}-{end}/{size}"
    if reply.download_name:
        headers["content-disposition"] = content_disposition(reply.download_name)
    headers["content-length"] = str(end - start + 1)
    file.seek(start)
    return BlockingStream(
        206 if wanted else 200, headers, reply.media_type, _part(file, end - start + 1), file.close
    )


def remote_response(reply: RemoteReply, byte_range: str) -> Response:
    """Pass on a file, or the part of it that was asked for, straight from a service."""
    headers = {"accept-ranges": "bytes", "cache-control": "private, no-store"}
    try:
        wanted = requested_range(byte_range, reply.size)
    except IndexError:
        return Response(status_code=416, headers={**headers, "content-range": f"bytes */{reply.size}"})
    start, end = wanted or (0, reply.size - 1)
    if wanted:
        headers["content-range"] = f"bytes {start}-{end}/{reply.size}"
    if reply.download_name:
        headers["content-disposition"] = content_disposition(reply.download_name)
    headers["content-length"] = str(end - start + 1)
    source = reply.open(start, end + 1)
    return BlockingStream(
        206 if wanted else 200, headers, reply.media_type, source.read, source.close, source.abort
    )


def stream_response(reply: StreamReply) -> Response:
    headers = {"cache-control": _KEEP if reply.immutable else "private, no-store", **_PERSONAL}
    if reply.length is not None:
        headers["content-length"] = str(reply.length)
    if reply.content_range:
        headers["content-range"] = reply.content_range
    if reply.ranges:
        headers["accept-ranges"] = "bytes"
    if reply.download_name:
        headers["content-disposition"] = content_disposition(reply.download_name)
    return BlockingStream(reply.status, headers, reply.media_type, reply.read, reply.close, reply.abort)
