# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The only way Veil talks to other servers.

Every request, including every redirect, is limited to HTTPS on port 443 of a
public address. The connection goes to the exact address that was checked, so a
name that later resolves to a private address cannot be used to reach it.

Only a download that the user asked for with an address of the old kind may use
HTTP on port 80. A redirect never leads from an encrypted address to such a one.
"""

from __future__ import annotations

import http.client
import io
import ipaddress
import select
import socket
import ssl
import sys
import threading
import time
import zlib
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from email.message import Message
from types import TracebackType
from typing import Any
from urllib.parse import urljoin, urlsplit

from veil.core.i18n import t

MAX_REDIRECTS = 5
CHUNK = 64 * 1024
# Windows does not wake a waiting read when the connection is shut down, so look regularly.
WAKE_INTERVAL: float | None = 0.25 if sys.platform == "win32" else None
REDIRECTS = {301, 302, 303, 307, 308}
METHODS = {"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE"}
MAX_BODY = 4 * 1024**2
# These decide where a request goes and where it ends, so only this module sets them.
_OWN_HEADERS = {
    "host", "connection", "content-length", "transfer-encoding", "te", "trailer", "upgrade", "expect", "keep-alive",
    "proxy-authorization", "proxy-connection",
}  # fmt: skip
Headers = Mapping[str, str] | Callable[[str], Mapping[str, str]]

_PUBLIC_IPV6 = ipaddress.ip_network("2000::/3")
_BLOCKED = [
    ipaddress.ip_network(network)
    for network in (
        # IPv4: this network, private, carrier NAT, loopback, link-local, special
        # use, documentation, 6to4 relay, benchmarks, multicast and reserved.
        "0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8", "169.254.0.0/16", "172.16.0.0/12",
        "192.0.0.0/24", "192.0.2.0/24", "192.88.99.0/24", "192.168.0.0/16", "198.18.0.0/15",
        "198.51.100.0/24", "203.0.113.0/24", "224.0.0.0/4", "240.0.0.0/4",
        # IPv6 ranges inside 2000::/3 that wrap IPv4 or are not on the internet.
        "2001::/23", "2001:db8::/32", "2002::/16", "3fff::/20",
    )
]  # fmt: skip


class OutboundError(Exception):
    """A request was refused or failed. The message never contains the URL's query."""


def is_public_address(value: str) -> bool:
    """Return whether an IP address belongs to a server on the public internet."""
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        return False  # Includes scoped addresses such as fe80::1%eth0.
    if address.version == 6 and address not in _PUBLIC_IPV6:
        return False  # Includes IPv4-mapped, NAT64, loopback, link-local and private addresses.
    if any(address.version == network.version and address in network for network in _BLOCKED):
        return False
    return address.is_global and not address.is_multicast


@dataclass(frozen=True)
class PageAddress:
    """The checked parts of a web address."""

    host: str
    port: int
    name: str  # For the Host header.
    target: str  # The path and query.


def page_address(url: str) -> PageAddress:
    """Take apart the address of a web page. Refuses everything that is not a usual one."""
    if not url.isprintable() or any(character.isspace() or character == "\\" for character in url):
        raise OutboundError("The address is not valid.")
    try:
        parts = urlsplit(url)
        host, port = (parts.hostname or "").rstrip("."), parts.port
        host = host if ":" in host else host.encode("idna").decode("ascii")
    except (ValueError, UnicodeError) as exc:
        raise OutboundError("The address is not valid.") from exc
    usual = {"http": 80, "https": 443}.get(parts.scheme)
    if usual is None:
        raise OutboundError("Only addresses that begin with https:// or http:// are allowed.")
    if not host or "%" in host or parts.username is not None or parts.password is not None:
        raise OutboundError("The address is not valid.")
    if port not in {None, 80, 443}:
        raise OutboundError("Only the usual web addresses are allowed, without a number after the name.")
    name = f"[{host}]" if ":" in host else host
    port = port or usual
    target = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
    return PageAddress(host, port, name if port == usual else f"{name}:{port}", target)


def _system_resolver(host: str) -> list[str]:
    return [str(entry[4][0]) for entry in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)]


def _system_connector(address: str, timeout: float, port: int = 443) -> socket.socket:
    return socket.create_connection((address, port), timeout)


def _tls_context() -> ssl.SSLContext:
    context = ssl.create_default_context()
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    return context


def _shut_down(connection: socket.socket) -> None:
    """Unblock a thread that is waiting for this socket."""
    try:
        socket.socket.shutdown(connection, socket.SHUT_RDWR)
    except OSError:
        pass


class _Reader(io.RawIOBase):
    """Reads from a connection until another thread calls ``abort``."""

    def __init__(self, connection: socket.socket) -> None:
        self._connection = connection
        self._aborted = False

    def readable(self) -> bool:
        return True

    def abort(self) -> None:
        self._aborted = True
        _shut_down(self._connection)

    def _wait(self, interval: float) -> None:
        if isinstance(self._connection, ssl.SSLSocket) and self._connection.pending():
            return
        end = time.monotonic() + (self._connection.gettimeout() or 0.0)
        while not self._aborted:
            remaining = end - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("The server took too long.")
            if select.select([self._connection], [], [], min(interval, remaining))[0]:
                return

    def readinto(self, buffer: Any) -> int:
        if WAKE_INTERVAL is not None:
            self._wait(WAKE_INTERVAL)
        count = 0 if self._aborted else self._connection.recv_into(buffer)
        # A stopped connection ends like a finished file. Checked after reading, so nobody mistakes one for the other.
        if self._aborted:
            raise ConnectionAbortedError("The request was stopped.")
        return count


class _ReaderSocket:
    """The part of a socket that http.client needs, reading through ``_Reader``."""

    def __init__(self, connection: socket.socket) -> None:
        self.reader = _Reader(connection)
        self.sendall = connection.sendall

    def makefile(self, _mode: str) -> io.BufferedReader:
        return io.BufferedReader(self.reader)

    def close(self) -> None:
        """OutboundResponse closes the connection itself."""


class OutboundResponse:
    """A response body that is read in bounded pieces."""

    def __init__(
        self,
        url: str,
        raw: http.client.HTTPResponse,
        connection: socket.socket,
        reader: _Reader,
        idle: float,
        deadline: float,
        limit: int,
    ) -> None:
        self.url = url
        self.status = raw.status
        self.headers: Message = raw.headers
        self._raw = raw
        self._connection = connection
        self._reader = reader
        self._idle = idle
        self._deadline = deadline
        self._limit = limit
        self._received = 0

    def __enter__(self) -> OutboundResponse:
        return self

    def __exit__(
        self, kind: type[BaseException] | None, error: BaseException | None, trace: TracebackType | None
    ) -> None:
        self.close()

    @property
    def media_type(self) -> str:
        return (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()

    def read(self, size: int = CHUNK) -> bytes:
        """Return the next piece as it was sent, or ``b""`` at the end."""
        if self._raw.isclosed():
            return b""
        remaining = self._deadline - time.monotonic()
        if remaining <= 0:
            raise OutboundError("The server took too long.")
        try:
            self._connection.settimeout(min(self._idle, remaining))
            # read1 waits for one network packet at most, so slow servers cannot stretch the deadline.
            data = self._raw.read1(size)
        except (OSError, ValueError, http.client.HTTPException) as exc:
            raise OutboundError("The connection was interrupted.") from exc
        if not data and self._raw.length:
            raise OutboundError("The server closed the connection too early.")
        self._received += len(data)
        if self._received > self._limit:
            raise OutboundError("The response is too large.")
        return data

    def read_decoded(self, limit: int) -> bytes:
        """Return the whole body. ``limit`` applies to the decompressed size."""
        encoding = (self.headers.get("Content-Encoding") or "identity").strip().lower()
        if encoding not in {"identity", "gzip", "deflate"}:
            raise OutboundError("The server used an unsupported compression.")
        body = bytearray()
        decoder = None if encoding == "identity" else zlib.decompressobj(47)  # gzip or zlib header
        while chunk := self.read():
            if decoder is None:
                body += chunk
            else:
                pending = chunk
                try:
                    while True:
                        piece = decoder.decompress(pending, CHUNK)
                        body += piece
                        pending = decoder.unconsumed_tail
                        if len(body) > limit or (not pending and len(piece) < CHUNK):
                            break
                except zlib.error as exc:
                    raise OutboundError("The compressed response is damaged.") from exc
            if len(body) > limit:
                raise OutboundError("The response is too large.")
        if decoder is not None and not decoder.eof:
            raise OutboundError("The compressed response is incomplete.")
        return bytes(body)

    def abort(self) -> None:
        """Stop a read that is running in another thread."""
        self._reader.abort()

    def close(self) -> None:
        self._raw.close()
        self._connection.close()


class OutboundClient:
    """Opens checked HTTPS requests. Tests replace the three network functions."""

    def __init__(
        self,
        resolver: Callable[[str], list[str]] = _system_resolver,
        connector: Callable[[str, float, int], socket.socket] = _system_connector,
        tls: Callable[[socket.socket, str], socket.socket] | None = None,
    ) -> None:
        self._resolve = resolver
        self._connect = connector
        self._context: ssl.SSLContext | None = None
        self._tls = tls or self._wrap_tls

    def _wrap_tls(self, connection: socket.socket, host: str) -> socket.socket:
        if self._context is None:
            self._context = _tls_context()
        # The certificate must match the name, although we connect to the address.
        return self._context.wrap_socket(connection, server_hostname=host, do_handshake_on_connect=False)

    @staticmethod
    def _host(url: str, plain: bool = False) -> tuple[str, bool]:
        """Return the name of the server, and whether the connection is encrypted."""
        try:
            parts = urlsplit(url)
            host, port = (parts.hostname or "").rstrip("."), parts.port
            host = host if ":" in host else host.encode("idna").decode("ascii")
        except (ValueError, UnicodeError) as exc:
            raise OutboundError("The address is not valid.") from exc
        secure = parts.scheme == "https"
        if not host or parts.username or parts.password or not (secure or (plain and parts.scheme == "http")):
            raise OutboundError("Only plain HTTPS addresses are allowed.")
        if port not in {None, 443 if secure else 80}:
            raise OutboundError("Only plain HTTPS addresses are allowed.")
        return host, secure

    def resolve(self, host: str) -> list[str]:
        """Return the addresses of a name, unchecked."""
        return self._resolve(host)

    def public_addresses(self, host: str) -> list[str]:
        """Resolve a name and refuse it if any of its addresses is not public."""
        try:
            addresses = list(dict.fromkeys(self._resolve(host)))
        except (OSError, UnicodeError) as exc:
            raise OutboundError(t("{host} could not be found.", host=host)) from exc
        if not addresses:
            raise OutboundError(t("{host} could not be found.", host=host))
        if not all(is_public_address(address) for address in addresses):
            raise OutboundError("Private and local network addresses are not allowed.")
        return addresses

    def connect(self, host: str, port: int, timeout: float) -> socket.socket:
        """Open a plain connection to a public address. Only for security/proxy.py."""
        return self._dial(host, timeout, time.monotonic() + timeout, port)

    def _dial(self, host: str, idle: float, deadline: float, port: int = 443) -> socket.socket:
        return self.reach(host, self.public_addresses(host), idle, deadline, port)

    def reach(
        self, host: str, addresses: list[str], idle: float, deadline: float, port: int
    ) -> socket.socket:
        """Connect to the first of these addresses that answers. They must have been checked."""
        problem: OSError | None = None
        for address in addresses[:4]:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            try:
                return self._connect(address, min(idle, remaining), port)
            except OSError as exc:
                problem = exc
        raise OutboundError(t("{host} could not be reached.", host=host)) from problem

    def _send(self, url: str, host: str, method: str, body: bytes, headers: Mapping[str, str], idle: float,
              deadline: float, limit: int, secure: bool) -> OutboundResponse:  # fmt: skip
        port = 443 if secure else 80
        plain = self._dial(host, idle, deadline, port)
        return self.talk(plain, url, host, method, body, headers, idle, deadline, deadline, limit,
                         port=port, secure=secure)  # fmt: skip

    def talk(self, plain: socket.socket, url: str, host: str, method: str, body: bytes | Iterable[bytes],
              headers: Mapping[str, str], idle: float, handshake: float, deadline: float, limit: int, *,
              port: int = 443, secure: bool = True, size: int | None = None) -> OutboundResponse:  # fmt: skip
        """Send one request over a connection to a checked address. ``size`` belongs to a body in pieces."""
        connection = plain
        timer: threading.Timer | None = None
        try:
            connection = self._tls(plain, host) if secure else plain
            connection.settimeout(idle)
            timer = threading.Timer(max(0.0, handshake - time.monotonic()), _shut_down, (connection,))
            timer.daemon = True
            timer.start()
            if isinstance(connection, ssl.SSLSocket):
                connection.do_handshake()
            if deadline != handshake:  # Sending a large body may take longer than getting to know each other.
                timer.cancel()
                timer = threading.Timer(max(0.0, deadline - time.monotonic()), _shut_down, (connection,))
                timer.daemon = True
                timer.start()
            client = (http.client.HTTPSConnection if secure else http.client.HTTPConnection)(host, port)
            client.auto_open = 0  # Never reconnect to an unchecked address.
            wrapper = _ReaderSocket(connection)
            client.sock = wrapper
            parts = urlsplit(url)
            target = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
            allowed = {name: value for name, value in headers.items() if name.lower() not in _OWN_HEADERS}
            if size is not None:
                allowed["Content-Length"] = str(size)
            client.request(method, target, body or None, {**allowed, "Connection": "close"})
            answer = client.getresponse()
            if time.monotonic() >= deadline:
                # The timer cut the connection, which looks like the end of the headers.
                raise TimeoutError("The server took too long.")
            return OutboundResponse(url, answer, connection, wrapper.reader, idle, deadline, limit)
        except (OSError, ValueError, http.client.HTTPException) as exc:
            connection.close()
            if isinstance(exc, ssl.SSLCertVerificationError):
                raise OutboundError(t("The certificate of {host} is not valid.", host=host)) from exc
            raise OutboundError(t("{host} did not answer correctly.", host=host)) from exc
        except BaseException:
            connection.close()
            raise
        finally:
            if timer is not None:
                timer.cancel()

    def open(
        self,
        url: str,
        *,
        headers: Headers,
        allow: Callable[[str], bool],
        max_bytes: int,
        method: str = "GET",
        body: bytes = b"",
        answered: Callable[[str, Message], None] = lambda url, headers: None,
        idle_timeout: float = 10.0,
        connect_deadline: float = 20.0,
        total_timeout: float = 20.0,
        plain: bool = False,
    ) -> OutboundResponse:
        """Request ``url``. ``allow`` is asked about it and about every redirect.

        ``headers`` can be a function of the address, so that a password or cookie never goes to another
        host. ``answered`` sees the headers of every answer, also of redirects. With ``plain``, the address
        may be one without encryption, and redirects may lead to such addresses until the first encrypted one.
        """
        started = time.monotonic()
        if method not in METHODS or len(body) > MAX_BODY:
            raise OutboundError("This kind of request is not allowed.")
        for _hop in range(MAX_REDIRECTS + 1):
            host, secure = self._host(url, plain)
            plain = not secure
            if not allow(url):
                raise OutboundError(t("{host} is not an allowed address for this request.", host=host))
            response = self._send(
                url, host, method, body, headers(url) if callable(headers) else headers,
                idle_timeout, started + min(connect_deadline, total_timeout), max_bytes, secure,
            )  # fmt: skip
            answered(url, response.headers)
            if response.status not in REDIRECTS:
                response._deadline = started + total_timeout
                return response
            location = response.headers.get("Location")
            response.close()
            if not location:
                raise OutboundError(t("{host} sent an invalid redirect.", host=host))
            url = urljoin(url, location)
            if response.status == 303 or (response.status in {301, 302} and method == "POST"):
                method, body = ("HEAD" if method == "HEAD" else "GET"), b""
        raise OutboundError("The server redirected too often.")
