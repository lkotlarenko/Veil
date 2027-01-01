# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Requests to the services that the owner set up, such as a cloud, a calendar or a box in the home network.

They follow the same rules as all others, with three exceptions that the owner can allow for one service at a time:
an address in the home network, there also a connection without encryption, and a program on this computer. The last one
means exactly 127.0.0.1 and ::1, never a name that somebody else could point there, and never Veil itself. What stays
forbidden in any case are link-local addresses (where clouds hand out keys), and everything else that is neither public
nor part of a home network. Redirects are never followed, because they could lead anywhere, and take the password along.
"""

from __future__ import annotations

import ipaddress
import time
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from urllib.parse import urlsplit

from veil.core.i18n import t
from veil.security.outbound import OutboundClient, OutboundError, OutboundResponse, is_public_address

METHODS = {"GET", "HEAD", "PUT", "POST", "DELETE", "PROPFIND", "REPORT", "MKCOL", "MOVE"}
CONNECT_TIMEOUT = 20.0
IDLE_TIMEOUT = 60.0
_HOME = [
    ipaddress.ip_network(network) for network in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7")
]  # fmt: skip
# Some clouds tell the secrets of a computer to every program that asks this address.
_NEVER = [ipaddress.ip_network("fd00:ec2::/32")]
# What the owner may type for a program on this computer, and where Veil then goes. No name server is asked.
_HERE = {"localhost": ["127.0.0.1", "::1"], "127.0.0.1": ["127.0.0.1"], "::1": ["::1"]}
# Other programs than web servers listen here. Some of them can be tricked by a web request.
_USUAL_PORTS = {80, 443}
_LOWEST_PORT, _HIGHEST_PORT = 1024, 65535


def is_home_address(value: str) -> bool:
    """Return whether an IP address belongs to a usual home network."""
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        return False
    return any(address in network for network in _HOME) and not any(address in network for network in _NEVER)


@dataclass(frozen=True)
class ServiceAddress:
    """Where a service is, and what the owner allowed for it."""

    url: str  # Without a slash at the end.
    host: str
    port: int
    secure: bool
    home: bool  # Whether addresses of the home network are allowed.
    here: bool = False  # Whether it is a program on this computer, and nothing else.

    @property
    def name(self) -> str:
        """The value of the Host header."""
        host = f"[{self.host}]" if ":" in self.host else self.host
        return host if self.port == (443 if self.secure else 80) else f"{host}:{self.port}"


def service_address(
    url: str, *, home: bool = False, plain: bool = False, here: bool = False
) -> ServiceAddress:
    """Check what the owner typed. ``plain`` allows http://, but only together with ``home``. What goes to this
    computer (``here``) leaves it on no way, so it needs no encryption."""
    if not url.isprintable() or any(character.isspace() or character == "\\" for character in url):
        raise OutboundError("The address is not valid.")
    try:
        parts = urlsplit(url)
        host, port = (parts.hostname or "").rstrip("."), parts.port
        host = host if ":" in host else host.encode("idna").decode("ascii")
    except (ValueError, UnicodeError) as exc:
        raise OutboundError("The address is not valid.") from exc
    if not host or "%" in host or parts.username is not None or parts.password is not None or parts.query or parts.fragment:  # fmt: skip
        raise OutboundError("The address is not valid. Enter it without a name, password or question mark.")
    host = host.casefold()
    if here and host not in _HERE:
        raise OutboundError(
            "This is not the address of a program on this computer. It begins with http://localhost or http://127.0.0.1."
        )
    if parts.scheme == "http" and not here and not (plain and home):
        raise OutboundError(
            "The address begins with http://, so everyone in the network could read along. Use https://, or"
            " allow it for a device in your home network."
        )
    if parts.scheme not in {"http", "https"}:
        raise OutboundError("The address must begin with https://.")
    secure = parts.scheme == "https"
    port = (443 if secure else 80) if port is None else port
    if port not in _USUAL_PORTS and not _LOWEST_PORT <= port <= _HIGHEST_PORT:
        raise OutboundError("The number behind the name of the server cannot be used.")
    shown = f"[{host}]" if ":" in host else host
    path = parts.path.rstrip("/")
    return ServiceAddress(f"{parts.scheme}://{shown}:{port}{path}", host, port, secure, home, here)


class _Body:
    """Hands on the pieces of a body and remembers why reading them failed. That is not the fault of the server."""

    def __init__(self, pieces: Iterable[bytes]) -> None:
        self._pieces = pieces
        self.fault: Exception | None = None

    def __iter__(self) -> Iterator[bytes]:
        try:
            yield from self._pieces
        except Exception as exc:
            self.fault = exc
            raise


class ServiceClient:
    """``own`` says whether an address and port belong to Veil itself. Only the owner of Veil can open the home network:
    for everybody else, ``may_stay_home`` is false, whatever they allow for a service."""

    def __init__(
        self, outbound: OutboundClient, own: Callable[[str, int], bool], *, may_stay_home: bool = True
    ) -> None:
        self._outbound = outbound
        self._own = own
        self._may_stay_home = may_stay_home

    def _addresses(self, place: ServiceAddress) -> list[str]:
        """Resolve the name and refuse it if a single one of its addresses is not allowed."""
        if place.here:
            if not self._may_stay_home:
                raise OutboundError("Only the owner of this Veil can use a program on this computer.")
            if any(self._own(address, place.port) for address in _HERE["localhost"]):
                raise OutboundError("This is the address of Veil itself.")
            return _HERE[place.host]
        try:
            addresses = list(dict.fromkeys(self._outbound.resolve(place.host)))
        except (OSError, UnicodeError) as exc:
            raise OutboundError(t("{host} could not be found.", host=place.host)) from exc
        if not addresses:
            raise OutboundError(t("{host} could not be found.", host=place.host))
        for address in addresses:
            if self._own(address, place.port):
                raise OutboundError("This is the address of Veil itself.")
            if is_public_address(address):
                if not place.secure:
                    raise OutboundError("Without encryption, only devices in your home network are allowed.")
            elif address in _HERE["localhost"]:
                raise OutboundError(
                    "This address is the computer on which Veil runs. Veil only goes there if the service has a switch for that, and it is on."
                )
            elif not is_home_address(address):
                raise OutboundError("This address is neither on the internet nor in your home network.")
            elif not self._may_stay_home:
                raise OutboundError(
                    "This address is in the home network. Only the owner of this Veil can use it."
                )
            elif not place.home:
                raise OutboundError(
                    "This address is in your home network. Allow that for this service if it is right."
                )
        return addresses

    def open(
        self,
        place: ServiceAddress,
        method: str,
        target: str,
        *,
        headers: Mapping[str, str],
        body: Iterable[bytes] = (),
        size: int = 0,
        max_bytes: int,
        total_timeout: float,
        idle_timeout: float = IDLE_TIMEOUT,
    ) -> OutboundResponse:
        """Send one request. ``target`` is the encoded path with its query, ``body`` has exactly ``size`` bytes."""
        if method not in METHODS or not target.startswith("/") or not target.isascii() or not target.isprintable() or " " in target:  # fmt: skip
            raise OutboundError("This kind of request is not allowed.")
        started = time.monotonic()
        greeting, deadline = started + min(CONNECT_TIMEOUT, total_timeout), started + total_timeout
        connection = self._outbound.reach(place.host, self._addresses(place), CONNECT_TIMEOUT, greeting, place.port)  # fmt: skip
        root = place.url.split("/", 3)
        pieces = _Body(body) if size else b""
        try:
            return self._outbound.talk(
                connection, f"{root[0]}//{root[2]}{target}", place.host, method, pieces, headers, idle_timeout,
                greeting, deadline, max_bytes, port=place.port, secure=place.secure,
                size=size if method in {"PUT", "POST", "PROPFIND", "REPORT"} else None,
            )  # fmt: skip
        except OutboundError:
            if isinstance(pieces, _Body) and pieces.fault is not None:
                raise pieces.fault from None
            raise
