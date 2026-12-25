# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The private line between a running Veil and its tray icon.

The tray program starts Veil and holds both ends of this line, so nobody else can use it and no
network address is needed. Each message is one line of JSON. The line also tells Veil when the
tray program is gone, and then Veil ends too.
"""

from __future__ import annotations

import json
import os
import threading
from collections.abc import Callable
from typing import IO, TYPE_CHECKING, Any

from veil.core.errors import Problem

if TYPE_CHECKING:
    from veil.app import Application

MAX_LINE = 4096


def write_line(stream: IO[bytes], message: dict[str, Any]) -> None:
    stream.write(json.dumps(message).encode() + b"\n")
    stream.flush()


def read_line(stream: IO[bytes]) -> dict[str, Any] | None:
    """Wait for the next message. None if the other side is gone."""
    while line := stream.readline(MAX_LINE):
        try:
            message = json.loads(line)
        except ValueError:
            continue
        if isinstance(message, dict):
            return message
    return None


class Control:
    """The end of the line inside Veil."""

    def __init__(self, asked: IO[bytes], told: IO[bytes]) -> None:
        self._asked = asked
        self._told = told
        self._lock = threading.Lock()
        self._last = b""

    @classmethod
    def take_over(cls) -> Control:
        """Use the standard input and output. Nothing else can write into the line after this."""
        asked, told = os.fdopen(os.dup(0), "rb"), os.fdopen(os.dup(1), "wb")
        nowhere = os.open(os.devnull, os.O_RDWR)
        os.dup2(nowhere, 0)
        os.dup2(nowhere, 1)
        os.close(nowhere)
        return cls(asked, told)

    def _send(self, message: dict[str, Any]) -> None:
        with self._lock:
            line = json.dumps(message).encode()
            if line != self._last:
                self._last = line
                try:
                    write_line(self._told, message)
                except OSError:
                    pass  # The tray program is gone. The reading side notices it.

    def report_problem(self, text: str) -> None:
        self._send({"problem": text})

    def serve(self, app: Application, open_page: Callable[[str], None]) -> None:
        """Tell the tray what changes and do what it asks for."""

        def tell() -> None:
            port, usual = app.server.port, app.network.usual_port
            network, update = app.network.public(), app.updates.public()
            self._send({
                "address": app.local_url, "network": network["enabled"], "can_change_network": network["can_change"],
                "startup": app.background.state(), "version": update["version"], "update": update["state"],
                "newest": update["newest"], "installed": update["installed"], "other_port": port if port != usual else 0,
                "icon": app.options.icon, "language": app.own.chosen_language(),
            })  # fmt: skip

        def do(message: dict[str, Any]) -> None:
            on = message.get("on") is True
            match message.get("do"):
                case "open" if not app.owner.is_set:
                    app.open_setup()
                case "open":
                    place = str(message.get("place") or "")
                    open_page(app.local_url + (f"#/{place}" if place else ""))
                case "network":
                    app.network.switch(on)
                case "startup":
                    app.background.switch(on)
                case "restart":
                    app.restart()
                case "quit":
                    app.server.stop()

        def listen() -> None:
            while (message := read_line(self._asked)) is not None:
                try:
                    do(message)
                except Problem:
                    if app.owner.is_set:  # Otherwise the page for the first start was just opened.
                        open_page(f"{app.local_url}#/settings")
                self._last = b""
                tell()
            app.server.stop()

        app.has_icon = True
        app.listeners.append(tell)
        tell()
        threading.Thread(target=listen, name="control", daemon=True).start()
