# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Under which addresses other devices in the network can reach this computer."""

from __future__ import annotations

import ipaddress
import socket
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

MAX_ADDRESSES = 8
_UP, _LOOPBACK, _POINT_TO_POINT = 0x1, 0x8, 0x10


@dataclass(frozen=True)
class Connection:
    address: str
    tunnel: bool = False  # A VPN. Phones at home cannot reach its address.
    virtual: bool = False  # Made by a program, for example for containers.


def network_addresses() -> list[str]:
    """Return the addresses of this computer, the most likely one first. No data is sent."""
    return best_first(_connections(), _route())


def best_first(connections: Iterable[Connection], route: str) -> list[str]:
    """Sort addresses. `route` is the one the system uses for the internet, also inside a VPN."""
    found = {item.address: item for item in connections}
    if route and route not in found:
        found[route] = Connection(route)
    usable = [item for item in found.values() if _is_usable(item.address)]
    usable.sort(key=lambda item: (item.tunnel, item.virtual, item.address != route))
    return [item.address for item in usable][:MAX_ADDRESSES]


def _is_usable(address: str) -> bool:
    parsed = ipaddress.ip_address(address)
    return not (parsed.is_loopback or parsed.is_link_local or parsed.is_unspecified or parsed.is_multicast)


def _route() -> str:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("192.0.2.1", 9))  # Only asks for the route. The address is reserved for examples.
            return str(probe.getsockname()[0])
        except OSError:
            return ""


if sys.platform == "win32":

    def _connections() -> list[Connection]:
        try:
            return [Connection(address) for address in socket.gethostbyname_ex(socket.gethostname())[2]]
        except OSError:
            return []

else:
    import fcntl

    _GET_ADDRESS, _GET_FLAGS = (0xC0206921, 0xC0206911) if sys.platform == "darwin" else (0x8915, 0x8913)

    def _connections() -> list[Connection]:
        found = []
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as query:
            for _, name in socket.if_nameindex():
                request = name.encode()[:15].ljust(64, b"\0")
                try:
                    flags = int.from_bytes(fcntl.ioctl(query, _GET_FLAGS, request)[16:18], sys.byteorder)
                    address = socket.inet_ntoa(fcntl.ioctl(query, _GET_ADDRESS, request)[20:24])
                except OSError:
                    continue  # No address, or the connection has just ended.
                if flags & _UP and not flags & _LOOPBACK:
                    found.append(Connection(address, bool(flags & _POINT_TO_POINT), _is_virtual(name)))
        return found

    def _is_virtual(name: str) -> bool:
        if sys.platform == "darwin":
            return not name.startswith("en")
        return not Path("/sys/class/net", name, "device").exists()
