# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Where Veil can be reached: its address, its port, and whether other devices may come in."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from veil.app import Application


import re
import socket
import threading
from typing import TYPE_CHECKING, Any

from veil.core.addresses import network_addresses
from veil.core.errors import Problem
from veil.core.i18n import said, t
from veil.core.start_options import DEFAULT_PORT, check_port
from veil.security.requests import is_loopback
from veil.web.server import PortTakenError, open_socket

if TYPE_CHECKING:
    pass

LOOPBACK, EVERYWHERE = "127.0.0.1", "0.0.0.0"  # noqa: S104 - used only after an opt-in
KEEP_OLD_PORT = 600.0  # Seconds in which the old address still leads to the new one.
OTHER_PORTS = 20
_NAME = re.compile(r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?")


def computer_names() -> list[str]:
    """Return the names under which other devices may know this computer."""
    name = socket.gethostname().split(".", 1)[0].lower()
    return [name, f"{name}.local"] if _NAME.fullmatch(name) and name != "localhost" else []


def known_as() -> list[str]:
    """Return every name and address under which a device may come in. The certificate covers all of them at once, so
    a browser that was told to accept it does not have to ask again for the next address."""
    return [*computer_names(), *network_addresses()]


class Network:
    """The switch that lets other devices in. It is off until the owner turns it on."""

    def __init__(self, app: Application) -> None:
        self._app = app
        self._lock = threading.Lock()
        # An address from the command line wins over the switch.
        self.fixed_host = ""
        self.fixed_port = False

    @property
    def allowed(self) -> bool:
        if self.fixed_host:
            return not is_loopback(self.fixed_host)
        return self._app.owner.is_set and bool(self._app.settings.get("network"))

    @property
    def host(self) -> str:
        return self.fixed_host or (EVERYWHERE if self.allowed else LOOPBACK)

    def switch(self, enabled: bool) -> None:
        with self._lock:
            if self.fixed_host:
                raise Problem("This was chosen when Veil was started and cannot be changed here.")
            if enabled and not self._app.owner.is_set:
                raise Problem("Choose an owner password first.")
            before = self.allowed
            self._app.settings.set("network", enabled)
            self._app.pairing.cancel()
            try:
                self._app.server.listen_on(self.host)
            except Exception:
                self._app.settings.set("network", before)
                raise
        self._app.wake_all()
        self._app.changed()

    # --- The port ---

    @property
    def usual_port(self) -> int:
        """The port that Veil wants. If another program has it, Veil uses a different one."""
        return self._app.server.port if self.fixed_port else self._app.options.usual_port

    def use_port(self, port: object) -> None:
        """Move Veil to another port, now and for later starts."""
        with self._lock:
            if self.fixed_port or self.fixed_host:
                raise Problem("This was chosen when Veil was started and cannot be changed here.")
            wanted, before = check_port(port), self._app.options
            self._app.options = before.write(
                self._app.folders.data, port=0 if wanted == DEFAULT_PORT else wanted
            )
            try:
                self._app.server.listen_on(self.host, wanted, KEEP_OLD_PORT)
            except PortTakenError as exc:
                self._app.options = before.write(self._app.folders.data)
                free = self._free_port(wanted)
                also = [t("{port} is free.", port=free)] if free else []
                raise Problem(" ".join([said(exc), *also]), status=409) from None
            except Exception:
                self._app.options = before.write(self._app.folders.data)
                raise
            self._app.pairing.cancel()
        self._app.tunnel.follow()
        self._app.tell_everybody("moved", {"port": self._app.server.port})
        self._app.changed()

    def _free_port(self, taken: int) -> int:
        for port in range(taken + 1, taken + 1 + OTHER_PORTS):
            try:
                check_port(port)
                open_socket(self.host, port).close()
            except (Problem, OSError):
                continue
            return port
        return 0

    def links(self) -> list[str]:
        """Return where other devices can open Veil, the most likely address first."""
        if not self.allowed:
            return []
        hosts = network_addresses() if self.host in {EVERYWHERE, "::"} else [self.host]
        shown = (f"[{host}]" if ":" in host else host for host in hosts)
        return [f"https://{host}:{self._app.server.port}/" for host in shown]

    def public(self) -> dict[str, Any]:
        links = self.links()
        return {
            "enabled": self.allowed,
            "can_change": not self.fixed_host,
            "address": links[0] if links else "",
            "port": self._app.server.port,
            "usual_port": self.usual_port,
            "can_change_port": not (self.fixed_port or self.fixed_host),
        }
