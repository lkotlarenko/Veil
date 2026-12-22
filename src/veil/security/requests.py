# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Checks that a request was really meant for this server."""

from __future__ import annotations

import ipaddress
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

_HOST = re.compile(r"(\[[0-9a-f:.]+\]|[a-z0-9._-]+)(?::([0-9]{1,5}))?")


def _plain_ip(value: str) -> str:
    try:
        ip = ipaddress.ip_address(value.split("%", 1)[0])
    except ValueError:
        return ""
    mapped = getattr(ip, "ipv4_mapped", None)
    return str(mapped or ip)


def is_loopback(value: str) -> bool:
    ip = _plain_ip(value)
    return bool(ip) and ipaddress.ip_address(ip).is_loopback


@dataclass(frozen=True)
class RequestPolicy:
    """Which Host and Origin values belong to this server.

    A hostile website can point its own name at this computer (DNS rebinding),
    but it cannot make the browser send another name. So a name is accepted only
    if it was configured, and an address only if the connection arrived on it.
    The computer's own names count only with HTTPS, because devices in the
    network can answer for them, but have no certificate.
    """

    port: int
    names: frozenset[str] = field(default_factory=frozenset)
    secure_name: Callable[[str], bool] = lambda name: False

    @classmethod
    def build(
        cls, port: int, names: Iterable[str], secure_name: Callable[[str], bool] = lambda name: False
    ) -> RequestPolicy:
        cleaned = frozenset(name.strip().lower().rstrip(".") for name in names)
        for name in cleaned:
            match = _HOST.fullmatch(name)
            if match is None or match[2]:
                raise ValueError(f"Not a valid host name: {name!r}")
        return cls(port, cleaned, secure_name)

    def allows_host(self, header: str | None, local_address: str, *, secure: bool = False) -> bool:
        match = _HOST.fullmatch((header or "").lower())
        if match is None:
            return False
        name = match[1].strip("[]").rstrip(".")
        if int(match[2] or (443 if secure else 80)) != self.port:
            return False
        if name in self.names or (secure and self.secure_name(name)):
            return True
        if name == "localhost":
            return is_loopback(local_address)
        address = _plain_ip(name)
        return bool(address) and address == _plain_ip(local_address)

    def allows_origin(self, origin: str | None, host: str | None, *, secure: bool = False) -> bool:
        scheme = "https" if secure else "http"
        return bool(origin and host) and str(origin).lower() == f"{scheme}://{str(host).lower()}"
