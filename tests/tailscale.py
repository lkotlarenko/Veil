# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A pretended Tailscale that understands the same words as the real one. No test needs an account or a network."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from tests.helpers import Browser, Reply
from veil.app import Application
from veil.core.process import ProcessResult
from veil.core.tailnet import Tailnet

NAME = "desk.tail1234.ts.net"
PHONE = "100.101.102.103"
PROGRAM = Path(__file__).resolve()  # Any file that is there. It is never started.


class Tailscale:
    def __init__(self) -> None:
        self.asked: list[list[str]] = []
        self.there, self.awake = True, True
        self.state, self.version, self.name = "Running", "1.106.7-t1234", NAME
        self.config: dict[str, Any] = {}
        self.denies = False
        self.agree = ""
        self.listens: Callable[[], None] = lambda: None  # Something that happens while it works.

    def put(self, app: Application) -> Tailscale:
        app.tunnel._network = Tailnet(lambda: PROGRAM if self.there else None, self._start)
        return self

    def serves(self, port: int, target: str, *, mount: str = "/", public: bool = False) -> None:
        place = f"{self.name}:{port}"
        self.config.setdefault("TCP", {})[str(port)] = {"HTTPS": True}
        self.config.setdefault("Web", {}).setdefault(place, {"Handlers": {}})["Handlers"][mount] = {
            "Proxy": target
        }
        if public:
            self.config.setdefault("AllowFunnel", {})[place] = True

    def target(self, port: int = 443) -> str:
        server = self.config.get("Web", {}).get(f"{self.name}:{port}", {"Handlers": {}})
        return str(server["Handlers"].get("/", {}).get("Proxy", ""))

    def _start(self, program: Path, options: Any, values: Any = (), **more: Any) -> ProcessResult:
        words = [*options, *values]
        self.asked.append(words)
        if program != PROGRAM:  # The window of the system that asks for a password.
            self.denies = False
            return _said("")
        if not self.awake:
            return _said("", "failed to connect to local tailscaled; it doesn't appear to be running", 1)
        if words[0] == "status":
            own = {"DNSName": f"{self.name}."} if self.state == "Running" else None
            return _said(json.dumps({"Version": self.version, "BackendState": self.state, "Self": own}))
        if words[:2] == ["serve", "status"]:
            return _said(json.dumps(self.config or None))
        self.listens()
        if self.denies:
            return _said("", "error: Access denied: serve config denied\n\nUse 'sudo tailscale serve'", 1)
        if self.agree:
            return _said(
                f"\nServe is not enabled on your tailnet.\nTo enable, visit:\n\n         {self.agree}\n"
            )
        port, place = int(words[3].split("=")[1]), ""
        place = f"{self.name}:{port}"
        if words[4] == "off":
            del self.config["Web"][place]["Handlers"]["/"]
            if not self.config["Web"][place]["Handlers"]:
                del self.config["Web"][place], self.config["TCP"][str(port)]
        else:
            self.serves(port, words[4])
        return _said("Available within your tailnet:")


def _said(output: str, errors: str = "", code: int = 0) -> ProcessResult:
    return ProcessResult(code, output.encode(), errors.encode(), False)


class FromOutside(Browser):
    """A phone somewhere else, as its requests arrive after Tailscale has passed them on."""

    def __init__(self, port: int, host: str = NAME, address: str = PHONE) -> None:
        super().__init__(port)
        self.outside, self.address = host, address

    def send(
        self, method: str, path: str, body: Any = None, headers: dict[str, str | None] | None = None
    ) -> Reply:
        passed: dict[str, str | None] = {
            "Host": self.outside, "X-Forwarded-For": self.address, "X-Forwarded-Host": self.outside,
            "X-Forwarded-Proto": "https", "Tailscale-User-Login": "owner@example.org", "Tailscale-User-Name": "Owner",
        }  # fmt: skip
        if method == "POST":
            passed["Origin"] = f"https://{self.outside}"
        return super().send(method, path, body, {**passed, **(headers or {})})
