# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Checks every request before a route sees it, and protects every answer."""

from __future__ import annotations

import json
import logging
import re
import secrets
import time
import urllib.parse
from collections.abc import Callable, Sequence
from functools import partial
from http.cookies import CookieError, SimpleCookie
from pathlib import Path
from typing import TYPE_CHECKING, Any, TypeVar

import anyio
import anyio.to_thread
from starlette.datastructures import Headers, MutableHeaders
from starlette.requests import ClientDisconnect, Request
from starlette.responses import Response
from starlette.routing import Match, Route
from starlette.types import Message, Receive, Scope, Send

from veil.core.described import Frame
from veil.core.errors import Problem
from veil.core.i18n import N, choose, language, languages, speaking, spoken
from veil.core.routes import FileReply, Receiver, RemoteReply, Reply, StreamReply
from veil.security.forwarded import device_of, was_passed_on
from veil.security.redact import redact
from veil.security.requests import is_loopback
from veil.web.endpoints import core_endpoints
from veil.web.exchange import (
    ACCEPTED,
    Endpoint,
    Exchange,
    StreamInterruptedError,
    file_response,
    owner_only,
    remote_response,
    stream_response,
)
from veil.web.pages import NOTHING_ALLOWED, frame_response, page_response, words_response
from veil.web.system import addon_endpoints

if TYPE_CHECKING:
    from veil.app import Application
    from veil.core.contract import Addon
    from veil.core.stands import Stand
    from veil.space import Space

log = logging.getLogger("veil")

T = TypeVar("T")

_ADDONS = "/api/addons/"
LANGUAGE_COOKIE = "veil_language"  # The page writes it. It says nothing about a person and opens nothing.
MAX_THREADS = 24
FILE = "application/octet-stream"
COOKIE_AGE = 7 * 24 * 3600
_HALF = re.compile(rb"\\u[dD][89a-fA-F]|\xed[\xa0-\xbf]")
DATA_POLICY = "default-src 'none'; frame-ancestors 'none'"
PROTECTION = {
    "content-security-policy": DATA_POLICY,
    "x-content-type-options": "nosniff",
    "x-frame-options": "DENY",
    "referrer-policy": "no-referrer",
    "cross-origin-opener-policy": "same-origin",
    "cross-origin-resource-policy": "same-origin",
    "permissions-policy": NOTHING_ALLOWED,
}


def json_response(payload: dict[str, Any], status: int = 200) -> Response:
    body = json.dumps(spoken(payload), ensure_ascii=False, separators=(",", ":")).encode("utf-8", "replace")
    return Response(body, status, {"cache-control": "no-store"}, media_type="application/json; charset=utf-8")


class _Routes:
    """Finds the endpoint of an address."""

    def __init__(self, endpoints: Sequence[Endpoint]) -> None:
        paths = [(endpoint.method, endpoint.path) for endpoint in endpoints]
        if len(set(paths)) != len(paths):
            raise ValueError("Two routes have the same address.")
        self._routes = [
            (Route(endpoint.path, lambda request: Response(), methods=[endpoint.method]), endpoint)
            for endpoint in endpoints
        ]

    def find(self, scope: Scope) -> tuple[Endpoint | None, dict[str, str]]:
        for route, endpoint in self._routes:
            match, found = route.matches(scope)
            if match is Match.FULL:
                return endpoint, found["path_params"]
        return None, {}


class _Table:
    """What there is in one space. An addon that somebody switched off has no page and no addresses there, whoever else uses it."""

    def __init__(self, space: Space) -> None:
        self._addons = space.addons
        addons = [stand.about for stand in (*space.addons.stands.values(), *space.addons.drafts.values())]
        self.pages = {addon.id: addon.ui() for addon in addons if addon.frame is None}
        self.frames = {addon.frame.token: addon.frame for addon in addons if addon.frame}

    def stand(self, path: str) -> Stand | None:
        """The addon to which an address belongs. Whether it has this address, only the addon itself knows."""
        if not path.startswith(_ADDONS):
            return None
        return self._addons.find(path[len(_ADDONS) :].partition("/")[0])


def _routes_of(stand: Stand, addon: Addon) -> _Routes:
    """The addresses of an addon. They are forgotten together with it."""
    if stand.derived is None:
        stand.derived = _Routes(addon_endpoints(addon))
    routes: _Routes = stand.derived
    return routes


class Guard:
    """The ASGI application. A route is closed to strangers unless it says otherwise."""

    def __init__(self, app: Application) -> None:
        self._app = app
        self._threads = anyio.CapacityLimiter(MAX_THREADS)
        self._cookie_port = 0
        self._routes = _Routes(core_endpoints())
        self._tables: dict[str, _Table] = {}

    def use(self, space: Space) -> None:
        """Answer in this space from now on. Its pages change when an addon is switched on or off."""
        self._tables = {**self._tables, space.profile.id: _Table(space)}

    def forget(self, space: Space) -> None:
        self._tables = {name: table for name, table in self._tables.items() if name != space.profile.id}

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return
        request = Request(scope, receive)
        wanted = request.cookies.get(LANGUAGE_COOKIE, "")
        with speaking(
            wanted if wanted in languages() else choose(request.headers.get("accept-language", ""))
        ):
            await self._serve(request, scope, receive, send)

    async def _serve(self, request: Request, scope: Scope, receive: Receive, send: Send) -> None:
        exchange = Exchange(
            door=self._app, method=scope["method"], path=scope["path"], address=str(scope["client"][0]),
            secure=scope["scheme"] == "https", headers=request.headers,
        )  # fmt: skip
        started = False
        begin = time.perf_counter()

        async def protected(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                self._protect(MutableHeaders(scope=message), exchange)
                # Without the query and the address of the device: both are private.
                log.debug(
                    "%s %s %s %.0f ms",
                    exchange.method, exchange.path, message["status"], (time.perf_counter() - begin) * 1000,
                )  # fmt: skip
            await send(message)

        try:
            try:
                self._find_sender(exchange, request.headers)
                response = await self._answer(request, exchange)
            except Exception as exc:
                response = self._explain(exc, exchange)
                await self._finish_reading(request)
            await response(scope, receive, protected)
        except (ClientDisconnect, StreamInterruptedError):
            raise
        except Exception:
            log.exception("An answer failed")
            if started:
                raise
            await json_response({"ok": False, "error": _UNEXPECTED}, 500)(scope, receive, protected)
        finally:
            if exchange.stand is not None:
                exchange.stand.leave()
            if exchange.held is not None:
                self._app.household.release(exchange.held)

    # --- Answers ---

    def _cookie_name(self, secure: bool) -> str:
        # Cookies ignore the port, so two Veils on one computer need two names. The prefix
        # makes the browser refuse a cookie that was not set over HTTPS by this address. The name
        # stays when Veil moves to another port, so nobody has to log in again.
        self._cookie_port = self._cookie_port or self._app.server.port
        return f"{'__Host-' if secure else ''}veil_session_{self._cookie_port}"

    def _protect(self, headers: MutableHeaders, exchange: Exchange) -> None:
        for name, value in PROTECTION.items():
            headers.setdefault(name, value)
        cookie, age = (exchange.new_cookie, COOKIE_AGE) if not exchange.forget_cookie else ("", 0)
        if cookie or exchange.forget_cookie:
            secure = "; Secure" if exchange.secure else ""
            headers.append(
                "set-cookie",
                f"{self._cookie_name(exchange.secure)}={cookie}; Path=/; Max-Age={age}; HttpOnly;"
                f" SameSite=Strict{secure}",
            )

    @staticmethod
    def _explain(exc: Exception, exchange: Exchange) -> Response:
        """Turn every error into an answer that contains no internals."""
        if isinstance(exc, Problem):
            payload: dict[str, Any] = {"ok": False, "error": redact(exc)}
            if exc.code:
                payload["code"] = exc.code
            response = json_response(payload, exc.status)
            if exc.retry_after:
                response.headers["retry-after"] = str(max(1, round(exc.retry_after + 0.5)))
            return response
        if exchange.space is not None and exchange.space.closed:
            # Somebody was switched off, or put a backup in place, while this was still going on.
            return json_response({"ok": False, "error": _CLOSED}, 503)
        if not isinstance(exc, ClientDisconnect):
            log.error("%s %s failed", exchange.method, exchange.path, exc_info=exc)
        return json_response({"ok": False, "error": _UNEXPECTED}, 500)

    @staticmethod
    async def _finish_reading(request: Request) -> None:
        """Read a small body before refusing it. Otherwise the browser may miss the answer."""
        length = request.headers.get("content-length", "")
        if length.isascii() and length.isdigit() and len(length) < 6:
            try:
                await request.body()
            except (ClientDisconnect, RuntimeError):
                pass

    # --- Checks ---

    def _find_sender(self, exchange: Exchange, headers: Headers) -> None:
        """A request that a program on this computer passes on is not from this computer. It counts as the device that
        sent it, for every check that follows."""
        if is_loopback(exchange.address) and was_passed_on(headers):
            exchange.address = device_of(headers, self._app.tunnel.host)
            exchange.secure = exchange.tunnel = True

    async def _answer(self, request: Request, exchange: Exchange) -> Response:
        app, headers, local = self._app, request.headers, str(request.scope["server"][0])
        hosts = headers.getlist("host")
        if exchange.tunnel:
            return await self._answer_path(request, exchange, hosts[0], moved=False)
        here = is_loopback(exchange.address) and is_loopback(local)
        # Someone who typed the address without https:// is only sent to the encrypted one.
        encrypted = exchange.secure or not here
        old = app.old_policy
        moved = len(hosts) == 1 and old is not None and old.allows_host(hosts[0], local, secure=encrypted)
        if not moved and (len(hosts) != 1 or not app.policy.allows_host(hosts[0], local, secure=encrypted)):
            raise Problem("This address does not belong to Veil.", status=403, code="wrong_host")
        if not here and not app.network.allowed:
            raise Problem("Network access is switched off.", status=403, code="network_off")
        if encrypted and not exchange.secure:
            if exchange.method != "GET":
                raise Problem("Open Veil with https://.", status=403, code="not_encrypted")
            query = request.scope["query_string"].decode("ascii", "replace")
            target = request.scope["raw_path"].decode("ascii", "replace") + (f"?{query}" if query else "")
            address = f"https://{hosts[0]}/{target.lstrip('/')}"
            return Response(status_code=307, headers={"location": address, "cache-control": "no-store"})
        return await self._answer_path(request, exchange, hosts[0], moved=moved)

    async def _answer_path(self, request: Request, exchange: Exchange, host: str, *, moved: bool) -> Response:
        if exchange.method not in {"GET", "POST"}:
            raise Problem("This is not supported.", status=501)
        if not exchange.path.startswith("/api/"):
            if exchange.method != "GET":
                raise Problem("Not found.", status=404)
            query = request.scope["query_string"].decode("ascii", "replace")
            if moved and exchange.path == "/":
                scheme, name = "https" if exchange.secure else "http", host.rpartition(":")[0]
                address = f"{scheme}://{name}:{self._app.server.port}/"
                return Response(status_code=307, headers={"location": address, "cache-control": "no-store"})
            if exchange.path.startswith("/guests/"):
                base = f"{'https' if exchange.secure else 'http'}://{host}"
                return await anyio.to_thread.run_sync(
                    frame_response, exchange.path, base, self._frames(), limiter=self._threads
                )
            if exchange.path.startswith("/words/"):
                return words_response(exchange.path.removeprefix("/words/"), query)
            return page_response(exchange.path, query, self._pages())
        return await self._answer_api(request, exchange)

    async def _enter(self, exchange: Exchange) -> _Table:
        """Find the space that belongs to the session. Nothing else in a request has a say in this."""
        household = self._app.household
        if session := exchange.session_or_none:
            try:
                space = household.hold(session.profile)
                if space is None:  # Nobody used it for a while, or it was closed for a moment.
                    space = await anyio.to_thread.run_sync(
                        household.enter_and_hold, session.profile, limiter=self._threads
                    )
                exchange.held = space
            except Problem:  # The page for logging in still has to work.
                exchange.session_or_none = None
            else:
                if table := self._tables.get(session.profile):
                    exchange.space = space
                    space.hear(language())
                    return table
                exchange.session_or_none = None
        return self._tables[household.owner.profile.id]  # Only its public addresses are open.

    def _pages(self) -> dict[str, Path]:
        """The files of the pages. They are parts of the program and the same for everybody."""
        return {name: folder for table in self._tables.values() for name, folder in table.pages.items()}

    def _frames(self) -> dict[str, Frame]:
        """The pages of addons by other people. Everybody has own secret addresses."""
        return {token: frame for table in self._tables.values() for token, frame in table.frames.items()}

    async def _answer_api(self, request: Request, exchange: Exchange) -> Response:
        headers = request.headers
        if exchange.method == "GET" and headers.get("sec-fetch-site", "none") not in {"same-origin", "none"}:
            raise _foreign()
        exchange.session_or_none, exchange.new_cookie = self._app.sessions.use(
            self._cookie(headers, exchange.secure)
        )
        table = await self._enter(exchange)
        endpoint, exchange.params = self._routes.find(request.scope)
        # An addon may still have to be loaded. That only happens after all checks, see below.
        stand = table.stand(exchange.path) if endpoint is None else None
        public = endpoint is not None and endpoint.public
        if exchange.method == "POST":
            if not self._app.policy.allows_origin(
                headers.get("origin"), headers.get("host"), secure=exchange.secure
            ):
                raise _foreign()
            # An address that takes a file, or may do so, is checked again below, for people who are logged in.
            may_upload = endpoint.upload is not None if endpoint else stand is not None
            if not may_upload:
                self._check_type(headers, endpoint)
        if not public:
            session = exchange.session  # Raises if nobody is logged in.
            if exchange.method == "POST":
                given = headers.get("x-veil-csrf", "").encode("utf-8", "replace")
                if not secrets.compare_digest(given, session.csrf.encode("ascii")):
                    raise Problem("Please reload the page.", status=403, code="csrf")
        if stand is not None:
            routes = await self._wake(stand, exchange)
            endpoint, exchange.params = routes.find(request.scope)
        if exchange.method == "POST":
            self._check_type(headers, endpoint)
        if endpoint is None:
            raise Problem("Not found.", status=404)
        if endpoint.owner and not exchange.app.is_owner:
            raise owner_only()
        if exchange.method == "POST" and endpoint.upload is None:
            exchange.data = await self._read_json(request, endpoint.max_body)
        else:
            exchange.data = self._read_query(request)
        if endpoint.upload is not None:
            return await self._receive(request, exchange, endpoint.upload)
        handler = endpoint.handler
        return await anyio.to_thread.run_sync(
            lambda: self._respond(handler(exchange), exchange), limiter=self._threads
        )

    async def _wake(self, stand: Stand, exchange: Exchange) -> _Routes:
        """Make sure that an addon is there, and that it stays until the answer has ended."""
        addon = stand.enter_now()
        if addon is None:  # Loading it takes a moment, in which others get their answers.
            addon = await anyio.to_thread.run_sync(stand.enter, limiter=self._threads)
        exchange.stand = stand
        return _routes_of(stand, addon)

    @staticmethod
    def _check_type(headers: Headers, endpoint: Endpoint | None) -> None:
        """Both types make a browser ask first before another website may send them."""
        uploading = endpoint is not None and endpoint.upload is not None
        if _content_type(headers) != (FILE if uploading else "application/json"):
            raise Problem("Veil could not read this request.", status=415)

    async def _receive(
        self, request: Request, exchange: Exchange, start: Callable[[Exchange, int], Receiver]
    ) -> Response:
        """Pass a file on piece by piece. It never lies in memory as a whole."""

        async def work(action: Callable[[], T]) -> T:
            return await anyio.to_thread.run_sync(action, limiter=self._threads)

        length = self._length(request, 13)
        receiver = await work(lambda: start(exchange, length))
        try:
            request.scope[ACCEPTED] = True  # From now on, only silence ends the connection.
            async for chunk in request.stream():
                await work(partial(receiver.write, chunk))
            return self._respond(await work(receiver.finish), exchange)
        finally:
            with anyio.CancelScope(shield=True):
                await work(receiver.close)

    @staticmethod
    def _length(request: Request, digits: int) -> int:
        length = request.headers.get("content-length", "")
        if "transfer-encoding" in request.headers or not length.isascii() or not length.isdigit():
            raise Problem("Veil could not read this request.", status=411)
        return int(length) if len(length) <= digits else 10**digits

    def _cookie(self, headers: Headers, secure: bool) -> str:
        try:
            cookie = SimpleCookie(headers.get("cookie", "")).get(self._cookie_name(secure))
        except CookieError:
            return ""
        return cookie.value if cookie else ""

    @classmethod
    async def _read_json(cls, request: Request, limit: int) -> dict[str, Any]:
        if cls._length(request, 12) > limit:
            raise Problem("This is too much at once. Choose fewer items.", status=413)
        try:
            body = await request.body() or b"{}"
            payload = json.loads(body)
            if _HALF.search(body):
                # Half a character, such as a part of an emoji, cannot be stored. It becomes the sign for an unknown one.
                text = json.dumps(payload, ensure_ascii=False)
                payload = json.loads(text.encode("utf-16", "surrogatepass").decode("utf-16", "replace"))
        except (ValueError, RecursionError):
            raise Problem("Veil could not read this request.") from None
        if not isinstance(payload, dict):
            raise Problem("Veil could not read this request.")
        return payload

    @staticmethod
    def _read_query(request: Request) -> dict[str, Any]:
        query = request.scope["query_string"].decode("ascii", "replace")
        try:
            values = urllib.parse.parse_qs(query, max_num_fields=20)
        except ValueError:
            raise Problem("Veil could not read this request.") from None
        return {key: value[0] for key, value in values.items()}

    @staticmethod
    def _respond(reply: Reply | Response, exchange: Exchange) -> Response:
        if isinstance(reply, Response):
            return reply
        if isinstance(reply, FileReply):
            return file_response(reply, exchange.byte_range)
        if isinstance(reply, StreamReply):
            return stream_response(reply)
        if isinstance(reply, RemoteReply):
            return remote_response(reply, exchange.byte_range)
        return json_response({"ok": True, **reply})


def _content_type(headers: Headers) -> str:
    return headers.get("content-type", "").split(";", 1)[0].strip().lower()


_CLOSED = N("Veil has just opened your data again. Please try once more.")
_UNEXPECTED = N("Something went wrong in Veil. Please try again.")


def _foreign() -> Problem:
    return Problem("The request came from another website.", status=403, code="wrong_origin")
