# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The only way out for programs that Veil starts, such as yt-dlp.

Such a program follows addresses that a website gives it. It may only talk to this
small proxy on loopback, which connects to public addresses and nothing else. Each
connection goes to the exact address that was checked, and all bytes are counted.
"""

from __future__ import annotations

import base64
import hmac
import secrets
import select
import socket
import threading
import time
from collections.abc import Callable
from types import TracebackType

from veil.security.outbound import OutboundClient, OutboundError, page_address

CHUNK = 64 * 1024
MAX_HEAD = 64 * 1024
MAX_REST, LAST_WORDS = 1024 * 1024, 2.0  # What a refused request may still send, and how long.
MAX_CONNECTIONS = 32
MAX_REQUESTS = 50_000
IDLE = 60.0
HEAD_TIMEOUT = 15.0
WAKE = 0.25
_OWN_HEADERS = {b"proxy-authorization", b"proxy-connection", b"connection", b"keep-alive", b"host"}


class _StatusLine(Exception):
    def __init__(self, status: str) -> None:
        super().__init__(status)
        self.status = status


class PublicProxy:
    """A proxy for one program. It needs a random password, so that no other program can use it."""

    def __init__(
        self,
        outbound: OutboundClient,
        *,
        max_bytes: int,
        spend: Callable[[int], None] = lambda count: None,
        login: bool = True,
    ) -> None:
        """``spend`` hears about received bytes.

        Only a window that a person uses goes without a ``login``, because a browser would ask the person for the
        password. The way still leads only to public addresses, and ends with the window.
        """
        self._needs_login = login
        self.agent = ""  # How the program calls itself.
        self._outbound = outbound
        self._max_bytes = max_bytes
        self._spend = spend
        self._received = 0
        self._requests = 0
        self._open: set[socket.socket] = set()
        self._lock = threading.Lock()
        self._places = threading.BoundedSemaphore(MAX_CONNECTIONS)
        self._closed = threading.Event()
        password = secrets.token_urlsafe(24)
        self._login = b"Basic " + base64.b64encode(f"veil:{password}".encode())
        self._listener = socket.create_server(("127.0.0.1", 0), backlog=MAX_CONNECTIONS)
        self._listener.settimeout(WAKE)
        self.port = int(self._listener.getsockname()[1])
        self.url = f"http://veil:{password}@127.0.0.1:{self.port}"
        self.refused = ""  # Why the last address was refused. For the user.
        self.too_large = False
        self._thread = threading.Thread(target=self._accept, name="veil-proxy", daemon=True)
        self._thread.start()

    def __enter__(self) -> PublicProxy:
        return self

    def __exit__(
        self, kind: type[BaseException] | None, error: BaseException | None, trace: TracebackType | None
    ) -> None:
        self.close()

    def close(self) -> None:
        self._closed.set()
        self._listener.close()
        with self._lock:
            connections = list(self._open)
        for connection in connections:
            try:
                connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        self._thread.join(2)

    def _accept(self) -> None:
        while not self._closed.is_set():
            try:
                connection, _address = self._listener.accept()
            except TimeoutError:
                continue
            except OSError:
                return
            if not self._places.acquire(blocking=False):
                connection.close()
                continue
            threading.Thread(target=self._serve, args=(connection,), daemon=True).start()

    def _keep(self, connection: socket.socket) -> None:
        with self._lock:
            self._open.add(connection)
        if self._closed.is_set():
            raise OSError("The proxy is closed.")

    def _drop(self, connection: socket.socket) -> None:
        with self._lock:
            self._open.discard(connection)
        connection.close()

    def _serve(self, client: socket.socket) -> None:
        server: socket.socket | None = None
        try:
            self._keep(client)
            client.settimeout(HEAD_TIMEOUT)
            try:
                server, first = self._connect(*self._read_head(client))
            except OutboundError as exc:
                self.refused = str(exc)
                raise _StatusLine("403 Forbidden") from exc
            self._keep(server)
            if first:
                server.sendall(first)
            else:
                client.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
            self._relay(client, server)
        except _StatusLine as exc:
            try:
                client.sendall(
                    f"HTTP/1.1 {exc.status}\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".encode()
                )
                self._let_go(client)
            except OSError:
                pass
        except OSError:
            pass
        finally:
            for connection in (client, server):
                if connection is not None:
                    self._drop(connection)
            self._places.release()

    @staticmethod
    def _let_go(client: socket.socket) -> None:
        """Wait a moment for the rest of a refused request. The system throws an answer away if something is unread."""
        client.shutdown(socket.SHUT_WR)
        end, left = time.monotonic() + LAST_WORDS, MAX_REST
        while left > 0 and (wait := end - time.monotonic()) > 0:
            client.settimeout(wait)
            data = client.recv(CHUNK)
            if not data:
                return
            left -= len(data)

    @staticmethod
    def _read_head(client: socket.socket) -> tuple[bytes, list[bytes], bytes]:
        data = b""
        while b"\r\n\r\n" not in data:
            chunk = client.recv(CHUNK)
            data += chunk
            if not chunk or len(data) > MAX_HEAD:
                raise _StatusLine("400 Bad Request")
        head, _, rest = data.partition(b"\r\n\r\n")
        first, *headers = head.split(b"\r\n")
        return first, headers, rest

    def _connect(self, first: bytes, headers: list[bytes], rest: bytes) -> tuple[socket.socket, bytes]:
        """Check a request. Return the connection and what to send first, or nothing for a tunnel."""
        fields = [(name.strip(), value.strip()) for name, _, value in (h.partition(b":") for h in headers)]
        login = next((value for name, value in fields if name.lower() == b"proxy-authorization"), b"")
        if self._needs_login and not hmac.compare_digest(login, self._login):
            raise _StatusLine("407 Proxy Authentication Required")
        agent = next((value for name, value in fields if name.lower() == b"user-agent"), b"")
        self.agent = agent[:500].decode("ascii", "ignore") or self.agent
        with self._lock:
            self._requests += 1
            if self._requests > MAX_REQUESTS:
                raise _StatusLine("429 Too Many Requests")
        try:
            method, target, _version = first.decode("ascii").split(" ")
        except ValueError as exc:
            raise _StatusLine("400 Bad Request") from exc
        if method == "CONNECT":
            address = page_address(f"https://{target}")
            if rest or address.target != "/":
                raise _StatusLine("400 Bad Request")
            return self._outbound.connect(address.host, address.port, IDLE), b""
        if method not in {"GET", "HEAD", "POST"} or not target.lower().startswith("http://"):
            raise _StatusLine("405 Method Not Allowed")
        address = page_address(target)
        lines = [f"{method} {address.target} HTTP/1.1".encode(), b"Host: " + address.name.encode()]
        lines += [name + b": " + value for name, value in fields if name.lower() not in _OWN_HEADERS]
        lines += [b"Connection: close", b"", rest]
        return self._outbound.connect(address.host, address.port, IDLE), b"\r\n".join(lines)

    def _relay(self, client: socket.socket, server: socket.socket) -> None:
        for connection in (client, server):
            connection.settimeout(IDLE)
        waited = 0.0
        while not self._closed.is_set():
            ready = select.select([client, server], [], [], WAKE)[0]
            waited = 0.0 if ready else waited + WAKE
            if waited > IDLE:
                return
            for source in ready:
                data = source.recv(CHUNK)
                if not data:
                    return
                if source is server:
                    self._count(len(data))
                (client if source is server else server).sendall(data)

    def _count(self, size: int) -> None:
        with self._lock:
            self._received += size
            self.too_large |= self._received > self._max_bytes
        if self.too_large:
            raise OSError("Too much data.")
        self._spend(size)
