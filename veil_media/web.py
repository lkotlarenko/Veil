# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The HTTP server: request checks, routes and streaming."""

from __future__ import annotations

import io
import json
import logging
import re
import secrets
import socket
import sys
import threading
import time
import urllib.parse
from collections import Counter
from collections.abc import Callable
from email.utils import formatdate
from http import HTTPStatus
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import IO, Any, ClassVar

from veil_media import __version__
from veil_media.application import Application
from veil_media.batch_download import BatchJob
from veil_media.local_media import resolve_relative
from veil_media.media_types import safe_media_type, type_for_name
from veil_media.search import SearchState
from veil_media.security.auth import Session, check_new_password
from veil_media.security.outbound import OutboundError
from veil_media.security.paths import is_safe_relative, open_regular, resolve_inside
from veil_media.security.redact import redact
from veil_media.security.requests import RequestPolicy, is_loopback
from veil_media.source import SourceError, normalize_search_tags

log = logging.getLogger("veil")

STATIC = Path(__file__).resolve().parents[1] / "static"
STATIC_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".webmanifest": "application/manifest+json",
}
MAX_BODY = 64 * 1024
MAX_LIST_BODY = 4 * 1024 * 1024  # 1000 saved items with their tags.
READ_DEADLINE = 20.0
WRITE_TIMEOUT = 60.0
CHUNK = 256 * 1024
MAX_CONNECTIONS = 128
MAX_CONNECTIONS_PER_ADDRESS = 32

PAGE_POLICY = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' blob: data:; "
    "media-src 'self' blob:; connect-src 'self' blob:; manifest-src 'self'; base-uri 'none'; "
    "form-action 'self'; frame-ancestors 'none'; object-src 'none'"
)
DATA_POLICY = "default-src 'none'; frame-ancestors 'none'"
_RANGE = re.compile(r"bytes=(\d{0,18})-(\d{0,18})")


class RequestError(Exception):
    """Ends a request with a message for the user."""

    def __init__(self, status: HTTPStatus, message: str, code: str = "", retry_after: float = 0) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.retry_after = retry_after


class _RequestReader(io.RawIOBase):
    """Reads a request that has to arrive completely before a deadline.

    A plain socket timeout starts again with every byte, so a client could hold
    a connection for hours by sending very slowly.
    """

    def __init__(self, connection: socket.socket, seconds: float) -> None:
        self._connection = connection
        self._deadline = time.monotonic() + seconds

    def readable(self) -> bool:
        return True

    def readinto(self, buffer: Any) -> int:
        remaining = self._deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("The request took too long.")
        self._connection.settimeout(remaining)
        return self._connection.recv_into(buffer)


class _ResponseWriter(io.BufferedIOBase):
    """Writes to a client that has to accept every chunk within a time limit."""

    def __init__(self, connection: socket.socket) -> None:
        self._connection = connection

    def writable(self) -> bool:
        return True

    def write(self, data: Any) -> int:
        self._connection.settimeout(WRITE_TIMEOUT)
        self._connection.sendall(data)
        return len(data)


class VeilServer(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 32

    def __init__(
        self, address: tuple[str, int], app: Application, host_names: list[str] | None = None
    ) -> None:
        self.app = app
        if ":" in address[0]:
            self.address_family = socket.AF_INET6
        self._connections: Counter[str] = Counter()
        self._connections_lock = threading.Lock()
        super().__init__(address, Handler)
        self.policy = RequestPolicy.build(self.server_address[1], host_names or [])

    def server_bind(self) -> None:
        # The standard class looks up the host name here, which can take seconds.
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 0 if sys.platform == "win32" else 1)
        self.socket.bind(self.server_address)
        self.server_address = self.socket.getsockname()
        self.server_name, self.server_port = str(self.server_address[0]), self.server_address[1]

    def process_request(self, request: Any, client_address: Any) -> None:
        address = str(client_address[0])
        with self._connections_lock:
            full = self._connections.total() >= MAX_CONNECTIONS or (
                self._connections[address] >= MAX_CONNECTIONS_PER_ADDRESS and not is_loopback(address)
            )
            if not full:
                self._connections[address] += 1
        if full:
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._release(address)
            raise

    def process_request_thread(self, request: Any, client_address: Any) -> None:
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._release(str(client_address[0]))

    def _release(self, address: str) -> None:
        with self._connections_lock:
            self._connections[address] -= 1
            if self._connections[address] <= 0:
                del self._connections[address]

    def handle_error(self, request: Any, client_address: Any) -> None:
        if not isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            log.exception("A request failed")


class Handler(BaseHTTPRequestHandler):
    server: VeilServer
    server_version = "Veil"
    sys_version = ""

    _session: Session[SearchState] | None = None
    _new_cookie = ""

    # --- Connection ---

    def setup(self) -> None:
        self.connection = self.request
        self.rfile = io.BufferedReader(_RequestReader(self.connection, READ_DEADLINE))
        self.wfile = _ResponseWriter(self.connection)

    def log_message(self, format: str, *args: Any) -> None:
        log.debug("%s %s", self.client_address[0], format % args)

    # --- Responses ---

    def _start(
        self, status: int, content_type: str, length: int | None, *, policy: str = DATA_POLICY
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        if length is not None:
            self.send_header("Content-Length", str(length))
        self.send_header("Content-Security-Policy", policy)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header(
            "Permissions-Policy", "camera=(), microphone=(), geolocation=(), usb=(), fullscreen=(self)"
        )
        if self._new_cookie:
            self._send_cookie(self._new_cookie, 7 * 24 * 3600)

    def _send_cookie(self, value: str, seconds: int) -> None:
        self.send_header(
            "Set-Cookie",
            f"{self._cookie_name}={value}; Path=/; Max-Age={seconds}; HttpOnly; SameSite=Strict",
        )

    def send_json(
        self, payload: dict[str, Any], status: int = 200, *, retry_after: float = 0, forget: bool = False
    ) -> None:
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8", "replace")
        self._start(status, "application/json; charset=utf-8", len(body))
        self.send_header("Cache-Control", "no-store")
        if retry_after:
            self.send_header("Retry-After", str(max(1, round(retry_after + 0.5))))
        if forget:
            self._send_cookie("", 0)
        self.end_headers()
        self.wfile.write(body)

    def send_error(self, code: int, message: str | None = None, explain: str | None = None) -> None:
        """Also used by the standard library for requests it cannot read."""
        self.close_connection = True
        text = message or HTTPStatus(code).phrase
        if getattr(self, "request_version", "HTTP/0.9") == "HTTP/0.9":
            self.request_version = "HTTP/1.0"
        self.send_json({"ok": False, "error": text}, code)

    # --- Request checks ---

    @property
    def _cookie_name(self) -> str:
        # Cookies ignore the port, so two Veils on one computer need two names.
        return f"veil_session_{self.server.policy.port}"

    @property
    def app(self) -> Application:
        return self.server.app

    @property
    def session(self) -> Session[SearchState]:
        if self._session is None:
            raise RequestError(HTTPStatus.UNAUTHORIZED, "Please log in.", "login_required")
        return self._session

    @property
    def state(self) -> SearchState:
        return self.session.data

    def _check_host(self) -> None:
        hosts = self.headers.get_all("Host") or []
        if len(hosts) != 1 or not self.server.policy.allows_host(hosts[0], self.connection.getsockname()[0]):
            raise RequestError(HTTPStatus.FORBIDDEN, "This address does not belong to Veil.", "wrong_host")

    def _cookie(self) -> str:
        try:
            cookie = SimpleCookie(self.headers.get("Cookie", "")).get(self._cookie_name)
        except CookieError:
            return ""
        return cookie.value if cookie else ""

    def _load_session(self) -> None:
        self._session, self._new_cookie = self.app.sessions.use(self._cookie())

    def _check_change(self, needs_session: bool) -> None:
        """Only Veil's own page may change something."""
        if not self.server.policy.allows_origin(self.headers.get("Origin"), self.headers.get("Host")):
            raise RequestError(HTTPStatus.FORBIDDEN, "The request came from another website.", "wrong_origin")
        if (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower() != "application/json":
            raise RequestError(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "Send JSON.")
        if needs_session:
            given = (self.headers.get("X-Veil-CSRF") or "").encode("utf-8", "replace")
            if not secrets.compare_digest(given, self.session.csrf.encode("ascii")):
                raise RequestError(HTTPStatus.FORBIDDEN, "Please reload the page.", "csrf")

    def _read_json(self, limit: int) -> dict[str, Any]:
        length = self.headers.get("Content-Length") or ""
        if self.headers.get("Transfer-Encoding") or not length.isascii() or not length.isdigit():
            raise RequestError(HTTPStatus.LENGTH_REQUIRED, "The request has no valid length.")
        if len(length) > 12 or int(length) > limit:
            raise RequestError(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "The request is too large.")
        try:
            payload = json.loads(self.rfile.read(int(length)) or b"{}")
        except (ValueError, RecursionError):
            raise RequestError(HTTPStatus.BAD_REQUEST, "Invalid JSON.") from None
        if not isinstance(payload, dict):
            raise RequestError(HTTPStatus.BAD_REQUEST, "Invalid request body.")
        return payload

    def _run(self, action: Callable[[], None]) -> None:
        """Turn every error into an answer that contains no internals."""
        try:
            action()
        except RequestError as exc:
            payload: dict[str, Any] = {"ok": False, "error": str(exc)}
            if exc.code:
                payload["code"] = exc.code
            self.send_json(payload, exc.status, retry_after=exc.retry_after)
        except SourceError as exc:
            self.send_json({"ok": False, "error": redact(exc)}, HTTPStatus.BAD_GATEWAY)
        except ValueError as exc:
            self.send_json({"ok": False, "error": redact(exc)}, HTTPStatus.BAD_REQUEST)
        except (ConnectionError, TimeoutError):
            raise
        except Exception:
            log.exception("%s failed", self.command)
            self.send_json({"ok": False, "error": "Internal server error."}, HTTPStatus.INTERNAL_SERVER_ERROR)

    # --- Dispatch ---

    def do_GET(self) -> None:
        self._run(self._get)

    def do_POST(self) -> None:
        self._run(self._post)

    def _get(self) -> None:
        self._check_host()
        parts = urllib.parse.urlsplit(self.path)
        if not parts.path.startswith("/api/"):
            self._serve_static(parts.path, parts.query)
            return
        if self.headers.get("Sec-Fetch-Site", "none") not in {"same-origin", "none"}:
            raise RequestError(HTTPStatus.FORBIDDEN, "The request came from another website.", "wrong_origin")
        if parts.path == "/api/health":
            self.send_json({"ok": True})
            return
        self._load_session()
        query = {
            key: values[0] for key, values in urllib.parse.parse_qs(parts.query, max_num_fields=20).items()
        }
        if parts.path == "/api/session":
            self._get_session()
            return
        session = self.session
        for prefix, download in (("/api/local/media/", False), ("/api/local/download/", True)):
            if parts.path.startswith(prefix):
                self._serve_local(session.data.local_file(parts.path[len(prefix) :]), download)
                return
        route = self.GET_ROUTES.get(parts.path)
        if route is None:
            raise RequestError(HTTPStatus.NOT_FOUND, "Not found.")
        route(self, query)

    def _post(self) -> None:
        self._check_host()
        path = urllib.parse.urlsplit(self.path).path
        public = self.PUBLIC_POST_ROUTES.get(path)
        self._load_session()
        try:
            self._check_change(needs_session=public is None)
        except RequestError:
            # Read a small body first. Otherwise the browser may miss the answer.
            length = self.headers.get("Content-Length") or ""
            if length.isdigit() and len(length) < 6 and int(length) <= MAX_BODY:
                self.rfile.read(int(length))
            raise
        route = public or self.POST_ROUTES.get(path)
        if route is None:
            raise RequestError(HTTPStatus.NOT_FOUND, "Not found.")
        route(self, self._read_json(MAX_LIST_BODY if path in self.LIST_ROUTES else MAX_BODY))

    # --- Login ---

    def _get_session(self) -> None:
        if not self.app.owner.is_set:
            self.app.setup_code.ensure()
        self.send_json(
            {
                "ok": True,
                "authenticated": self._session is not None,
                "setup_required": not self.app.owner.is_set,
                "csrf": self._session.csrf if self._session else "",
            }
        )

    def _count_attempt(self) -> None:
        wait = self.app.limiter.begin(self.client_address[0])
        if wait > 0:
            raise RequestError(
                HTTPStatus.TOO_MANY_REQUESTS,
                f"Too many attempts. Try again in {round(wait + 0.5)} seconds.",
                "too_many_attempts",
                wait,
            )

    def _open_session(self) -> None:
        self.app.limiter.succeed(self.client_address[0])
        if self._session is not None:
            self.app.sessions.end(self._session.id)
        device = re.sub(r"[^\x20-\x7e]", "", self.headers.get("User-Agent", ""))[:200]
        self._new_cookie, self._session = self.app.sessions.create(self.client_address[0], device)
        self.send_json({"ok": True, "authenticated": True, "csrf": self._session.csrf})

    def _post_setup(self, data: dict[str, Any]) -> None:
        if self.app.owner.is_set:
            raise RequestError(HTTPStatus.CONFLICT, "Veil already has a password.", "already_set_up")
        password = str(data.get("password", ""))
        check_new_password(password)
        self._count_attempt()
        if not self.app.setup_code.redeem(str(data.get("code", ""))):
            raise RequestError(HTTPStatus.UNAUTHORIZED, "The code is wrong or too old.", "wrong_code")
        self.app.owner.set(password)
        self._open_session()

    def _post_login(self, data: dict[str, Any]) -> None:
        self._count_attempt()
        if not self.app.owner.verify(str(data.get("password", ""))):
            raise RequestError(HTTPStatus.UNAUTHORIZED, "Wrong password.", "wrong_password")
        self._open_session()

    def _post_logout(self, data: dict[str, Any]) -> None:
        self.app.sessions.end(self.session.id)
        self._new_cookie = ""
        self.send_json({"ok": True}, forget=True)

    def _post_logout_all(self, data: dict[str, Any]) -> None:
        self.app.sessions.end_all()
        self._new_cookie = ""
        self.send_json({"ok": True}, forget=True)

    def _get_sessions(self, query: dict[str, str]) -> None:
        self.send_json(
            {
                "ok": True,
                "sessions": [
                    {
                        "id": item.id,
                        "address": item.address,
                        "device": item.device,
                        "started_at": int(item.started_at),
                        "current": item.id == self.session.id,
                    }
                    for item in self.app.sessions.all()
                ],
            }
        )

    def _post_end_session(self, data: dict[str, Any]) -> None:
        if not self.app.sessions.end(str(data.get("id", ""))):
            raise RequestError(HTTPStatus.NOT_FOUND, "That device is already logged out.")
        self.send_json({"ok": True})

    # --- Sources ---

    def _get_bootstrap(self, query: dict[str, str]) -> None:
        self.send_json(
            {
                "ok": True,
                "version": __version__,
                "sources": self.app.registry.public_sources(),
                "local": {
                    "id": "local",
                    "name": self.app.config.local_alias,
                    "enabled": self.app.config.local_root() is not None,
                },
            }
        )

    def _post_add_sources(self, data: dict[str, Any]) -> None:
        raw = data.get("urls", "")
        lines = raw.replace(";", "\n").splitlines() if isinstance(raw, str) else raw
        if not isinstance(lines, list):
            raise ValueError("urls must be text or a list")
        urls = list(dict.fromkeys(str(line).strip()[:2000] for line in lines if str(line).strip()))
        self.send_json(
            self.app.source_jobs.snapshot(self.app.source_jobs.start(self.session.id, urls), self.session.id)
            or {}
        )

    def _get_add_status(self, query: dict[str, str]) -> None:
        snapshot = self.app.source_jobs.snapshot(query.get("id", ""), self.session.id)
        if snapshot is None:
            raise RequestError(HTTPStatus.NOT_FOUND, "Source-add job not found.")
        self.send_json(snapshot)

    def _post_remove_source(self, data: dict[str, Any]) -> None:
        source_id = str(data.get("id", "")).strip().lower()
        self.app.remove_source(source_id)
        self.send_json({"ok": True, "removed": source_id, "sources": self.app.registry.public_sources()})

    # --- Search ---

    def _send_state(self, snapshot: dict[str, Any], **extra: Any) -> None:
        self.send_json({"ok": True, **self._decorate(snapshot), **extra})

    @staticmethod
    def _decorate(snapshot: dict[str, Any]) -> dict[str, Any]:
        """Replace the internal names of local files by addresses."""
        items = []
        for item in snapshot["items"]:
            out = dict(item)
            if token := out.pop("_local_token", ""):
                out["url"] = f"/api/local/media/{token}"
                out["download_url"] = f"/api/local/download/{token}"
            items.append(out)
        position = snapshot["position"]
        return {
            **snapshot,
            "items": items,
            "current": items[position] if 0 <= position < len(items) else None,
        }

    def _post_search(self, data: dict[str, Any]) -> None:
        source_id = str(data.get("source", "")).strip().lower()
        if source_id == "local":
            if self.app.config.local_root() is None:
                raise ValueError("Local Files is not configured. Set local_path in sources.json.")
            self._send_state(self.state.start_local([], str(data.get("local_query", ""))[:500]))
            return
        snapshot = self.state.start_search(
            source_id,
            normalize_search_tags(str(data.get("tags", ""))),
            normalize_search_tags(str(data.get("avoid_tags", ""))),
            bool(data.get("random_mode", False)),
        )
        if not snapshot["items"] and snapshot["error"]:
            raise SourceError(snapshot["error"])
        self._send_state(snapshot)

    def _get_state(self, query: dict[str, str]) -> None:
        try:
            position = max(-1, min(int(query.get("position", "-1")), 10**9))
        except ValueError:
            position = -1
        self.state.maybe_fill(position)
        self._send_state(self.state.snapshot(position))

    def _post_avoid(self, data: dict[str, Any]) -> None:
        tags = data.get("tags") or []
        if not isinstance(tags, list):
            raise ValueError("tags must be a list")
        self.state.update_avoid(normalize_search_tags(",".join(map(str, tags))))
        self.send_json(
            {
                "ok": True,
                "avoid_tags": sorted(self.state.avoid_tags),
                "state": self._decorate(self.state.snapshot(-1)),
            }
        )

    def _post_local_query(self, data: dict[str, Any]) -> None:
        self._send_state(self.state.set_local_query(str(data.get("query", ""))[:500]))

    def _post_local_random(self, data: dict[str, Any]) -> None:
        self._send_state(self.state.random_local())

    def _post_resolve_saved(self, data: dict[str, Any]) -> None:
        """Turn saved file names back into addresses for this session."""
        paths = data.get("paths", [])
        if not isinstance(paths, list) or len(paths) > 1000:
            raise ValueError("paths must be a list of at most 1000 relative paths")
        if not self.state.local_mode:
            raise ValueError("Local mode is not active.")
        items = []
        for relative in paths:
            path = resolve_relative(self.state.local_root, relative) if is_safe_relative(relative) else None
            if path is None:
                continue
            token = self.state.local_token(relative)
            items.append(
                {
                    "id": f"local-saved-{token}",
                    "name": path.name,
                    "relative": relative,
                    "source": "local",
                    "mime": type_for_name(path.name),
                    "url": f"/api/local/media/{token}",
                    "download_url": f"/api/local/download/{token}",
                }
            )
        self.send_json({"ok": True, "items": items})

    # --- Batch downloads ---

    def _batch(self, job_id: object) -> BatchJob:
        job = self.app.batches.get(str(job_id), self.session.id)
        if job is None:
            raise RequestError(HTTPStatus.NOT_FOUND, "Batch job not found.")
        return job

    def _post_create_batch(self, data: dict[str, Any]) -> None:
        mode = str(data.get("mode", "")).strip().lower()
        root = self.app.config.local_root() if mode == "local" else None
        job = self.app.batches.create(self.session.id, mode, data.get("records"), root)
        self.send_json({"ok": True, **job.snapshot()})

    def _post_cancel_batch(self, data: dict[str, Any]) -> None:
        self.app.batches.cancel(self._batch(data.get("job", "")))
        self.send_json({"ok": True})

    def _get_batch_status(self, query: dict[str, str]) -> None:
        self.send_json({"ok": True, **self._batch(query.get("job", "")).snapshot()})

    def _get_batch_download(self, query: dict[str, str]) -> None:
        job = self._batch(query.get("job", ""))
        if job.phase != "complete":
            raise RequestError(HTTPStatus.NOT_FOUND, "Batch is not ready.")
        self._send_file(job.archive, "application/zip", job.filename)

    # --- Files ---

    def _serve_static(self, path: str, query: str) -> None:
        relative = "index.html" if path in {"", "/"} else path.removeprefix("/static/").removeprefix("/")
        file = resolve_inside(STATIC, relative)
        content_type = STATIC_TYPES.get(file.suffix) if file else None
        if file is None or content_type is None:
            raise RequestError(HTTPStatus.NOT_FOUND, "Not found.")
        body = file.read_bytes()
        is_page = file.suffix == ".html"
        if is_page:
            body = body.replace(b"__VEIL_VERSION__", __version__.encode("ascii"))
        self._start(200, content_type, len(body), policy=PAGE_POLICY if is_page else DATA_POLICY)
        versioned = f"v={__version__}" in query.split("&") and not is_page
        self.send_header("Cache-Control", "public, max-age=31536000, immutable" if versioned else "no-cache")
        self.end_headers()
        self.wfile.write(body)

    @staticmethod
    def _content_disposition(filename: str) -> str:
        """Name a download in ASCII for old clients and in UTF-8 for all others."""
        name = re.sub(r"[\x00-\x1f\x7f]", "", filename) or "download"
        fallback = re.sub(r'[^\x20-\x7e]|["\\]', "_", name).strip()
        encoded = urllib.parse.quote(name.encode("utf-8", "replace"), safe="!#$&+-.^_`|~")
        return f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{encoded}"

    def _requested_range(self, size: int) -> tuple[int, int] | None:
        """Return first and last byte, or None for the whole file."""
        match = _RANGE.fullmatch((self.headers.get("Range") or "").strip())
        if match is None or not (match[1] or match[2]):
            return None  # Several ranges are allowed to be answered with the whole file.
        if match[1]:
            start, end = int(match[1]), int(match[2]) if match[2] else size - 1
        else:
            start, end = max(0, size - int(match[2])), size - 1
        if start >= size or end < start or (not match[1] and int(match[2]) == 0):
            raise IndexError
        return start, min(end, size - 1)

    def _serve_local(self, relative: str | None, download: bool) -> None:
        path = resolve_relative(self.app.config.local_root(), relative)
        mime = type_for_name(path.name) if path else None
        if path is None or mime is None:
            raise RequestError(HTTPStatus.NOT_FOUND, "The file no longer exists.")
        self._send_file(path, mime, path.name if download else "")

    def _send_file(self, path: Path, content_type: str, download_name: str) -> None:
        try:
            file, info = open_regular(path)
        except OSError:
            raise RequestError(HTTPStatus.NOT_FOUND, "The file no longer exists.") from None
        with file:
            size = info.st_size
            try:
                wanted = self._requested_range(size)
            except IndexError:
                self._start(416, content_type, 0)
                self.send_header("Content-Range", f"bytes */{size}")
                self.end_headers()
                return
            start, end = wanted or (0, size - 1)
            self._start(206 if wanted else 200, content_type, end - start + 1)
            if wanted:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Last-Modified", formatdate(info.st_mtime, usegmt=True))
            self.send_header("Cache-Control", "private, no-store")
            if download_name:
                self.send_header("Content-Disposition", self._content_disposition(download_name))
            self.end_headers()
            file.seek(start)
            self._copy(file, end - start + 1)

    def _copy(self, file: IO[bytes], remaining: int) -> None:
        while remaining > 0 and (chunk := file.read(min(CHUNK, remaining))):
            self.wfile.write(chunk)
            remaining -= len(chunk)

    def _get_media(self, query: dict[str, str]) -> None:
        self._proxy(query, download=False)

    def _get_download(self, query: dict[str, str]) -> None:
        self._proxy(query, download=True)

    def _proxy(self, query: dict[str, str], download: bool) -> None:
        """Pass on a picture or video, so that its server never sees the browser."""
        client = self.app.registry.clients.get(query.get("source", "").lower())
        url = query.get("url", "")
        thumbnail = query.get("kind") == "thumb"
        if client is None:
            raise ValueError("Unknown source.")
        allowed = client.definition.is_allowed_thumbnail if thumbnail else client.definition.is_allowed_media
        if not allowed(url):
            raise ValueError("Media URL is not allowed.")
        requested = (self.headers.get("Range") or "").strip()
        byte_range = requested if _RANGE.fullmatch(requested) else ""
        with client.open_media(url, thumbnail=thumbnail, byte_range=byte_range) as response:
            media_type = safe_media_type(response.media_type, response.url) or "application/octet-stream"
            length = response.headers.get("Content-Length") or ""
            self._start(
                response.status, media_type, int(length) if length.isdigit() and len(length) < 16 else None
            )
            content_range = response.headers.get("Content-Range") or ""
            if re.fullmatch(r"bytes (\d+-\d+|\*)/(\d+|\*)", content_range):
                self.send_header("Content-Range", content_range)
            if byte_range and response.status == 206:
                self.send_header("Accept-Ranges", "bytes")
            self.send_header("Cache-Control", "private, no-store")
            if download:
                name = Path(urllib.parse.unquote(urllib.parse.urlsplit(url).path)).name
                self.send_header("Content-Disposition", self._content_disposition(name))
            self.end_headers()
            try:
                while chunk := response.read(CHUNK):
                    self.wfile.write(chunk)
            except OutboundError as exc:
                # The headers are sent. Closing early tells the browser that data is missing.
                log.debug("Media stream ended early: %s", exc)

    GET_ROUTES: ClassVar[dict[str, Callable[[Handler, dict[str, str]], None]]] = {
        "/api/bootstrap": _get_bootstrap,
        "/api/sessions": _get_sessions,
        "/api/sources/add/status": _get_add_status,
        "/api/state": _get_state,
        "/api/batch/status": _get_batch_status,
        "/api/batch/download": _get_batch_download,
        "/api/media": _get_media,
        "/api/download": _get_download,
    }
    PUBLIC_POST_ROUTES: ClassVar[dict[str, Callable[[Handler, dict[str, Any]], None]]] = {
        "/api/setup": _post_setup,
        "/api/login": _post_login,
    }
    POST_ROUTES: ClassVar[dict[str, Callable[[Handler, dict[str, Any]], None]]] = {
        "/api/logout": _post_logout,
        "/api/logout-all": _post_logout_all,
        "/api/sessions/end": _post_end_session,
        "/api/sources/add": _post_add_sources,
        "/api/sources/remove": _post_remove_source,
        "/api/search": _post_search,
        "/api/avoid": _post_avoid,
        "/api/local/query": _post_local_query,
        "/api/local/random": _post_local_random,
        "/api/local/resolve-saved": _post_resolve_saved,
        "/api/batch/create": _post_create_batch,
        "/api/batch/cancel": _post_cancel_batch,
    }
    LIST_ROUTES = frozenset({"/api/batch/create", "/api/local/resolve-saved"})
