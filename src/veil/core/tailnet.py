# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Speaks to Tailscale, a program that connects the devices of one account with each other.

Veil only ever asks it for four things: how it is doing, what it passes on, to pass on one address of this computer
inside the private network of the account, and to stop that. The way to the public internet that Tailscale also has is
never used, and ``_ask`` refuses everything else. Nothing here runs by itself: each question comes from a page that the
owner has open, or from a press.
"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from veil.core.errors import Problem
from veil.core.i18n import N
from veil.core.process import ProcessError, ProcessResult, RunningProcess, find_binary, run

PROGRAM = "tailscale"
# The first one is the usual one. The others are for people who already pass on something else.
PORTS = (443, 8443, 10000)
OLDEST = (1, 52)  # Before that, the program understood other words.
ASK_TIMEOUT = 10.0
# The program waits if the account has to agree first. Veil shows the address for that and does not wait along.
SERVE_TIMEOUT = 25.0
ALLOW_TIMEOUT = 180.0  # The system asks for a password, and people need a moment.
NAME = re.compile(
    r"(?=.{1,253}$)[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+\.ts\.net"
)
_AGREE = re.compile(r"https://login\.tailscale\.com/[A-Za-z0-9/?=&._~%-]{1,300}")
_TARGET = re.compile(r"http://127\.0\.0\.1:[1-9][0-9]{0,4}")
_USER = re.compile(r"[a-z_][a-z0-9_.-]{0,31}\$?")

MISSING, ASLEEP, LOGIN, WAITING, PAUSED, OLD, NO_NAME, READY = (
    "missing", "asleep", "login", "waiting", "paused", "old", "no_name", "ready",
)  # fmt: skip
_STATES = {
    "Running": READY,
    "NeedsLogin": LOGIN,
    "NoState": LOGIN,
    "NeedsMachineAuth": WAITING,
    "Stopped": PAUSED,
}
DENIED = N("Tailscale does not allow Veil to change this yet.")
CHANGED = N("Tailscale could not do this. Open Tailscale, look whether it is connected, and try again.")


class DeniedError(Problem):
    """The system only lets its administrator change what Tailscale passes on."""


class AgreeError(Problem):
    """The account has to allow encrypted addresses first. ``address`` is the page for that."""

    def __init__(self, address: str) -> None:
        super().__init__("Your Tailscale account has to allow this once.", code="agree")
        self.address = address


@dataclass(frozen=True)
class Passed:
    """What Tailscale passes on at one port of this computer."""

    target: str = ""  # Empty if it is something that Veil does not know.
    public: bool = False  # Whether the whole internet can reach it.


@dataclass(frozen=True)
class Look:
    """How Tailscale is doing right now."""

    state: str
    name: str = ""  # Of this computer in the private network, such as "desk.tail1234.ts.net".
    passes: Mapping[int, Passed] | None = None  # By port. None if it could not be found out.


def _usual_places() -> list[Path]:
    if sys.platform == "win32":
        return [Path(r"C:\Program Files\Tailscale\tailscale.exe")]
    if sys.platform == "darwin":
        return [Path("/Applications/Tailscale.app/Contents/MacOS/Tailscale")]
    return [Path("/usr/bin/tailscale"), Path("/usr/sbin/tailscale")]


def _find() -> Path | None:
    return find_binary(PROGRAM) or next((place for place in _usual_places() if place.is_file()), None)


class Tailnet:
    def __init__(
        self, find: Callable[[], Path | None] = _find, start: Callable[..., ProcessResult] = run
    ) -> None:
        self._find, self._start = find, start

    # --- Questions ---

    def look(self) -> Look:
        program = self._find()
        if program is None:
            return Look(MISSING)
        reply = self._ask(program, ("status", "--json", "--peers=false"))
        status = _read(reply)
        if not status:
            return Look(ASLEEP)
        state = _STATES.get(str(status.get("BackendState")), ASLEEP)
        if state != READY:
            return Look(state)
        if _version(str(status.get("Version"))) < OLDEST:
            return Look(OLD)
        own = status.get("Self")
        name = str(own.get("DNSName") or "").rstrip(".").lower() if isinstance(own, dict) else ""
        if not NAME.fullmatch(name):
            return Look(NO_NAME)
        return Look(READY, name, self._passes(program, name))

    def _passes(self, program: Path, name: str) -> dict[int, Passed] | None:
        reply = self._ask(program, ("serve", "status", "--json"))
        if reply.code != 0 or reply.truncated:
            return None
        found = _read(reply)
        return _passed(found, name)

    # --- Changes ---

    def serve(self, port: int, target: str, on_start: Callable[[RunningProcess], None] | None = None) -> None:
        """Pass on an address of this computer to the own devices of the account, and to nobody else."""
        self._change(port, target, on_start)

    def stop(self, port: int) -> None:
        """Stop what is passed on at this port. Everything at other ports stays."""
        self._change(port, "off", None)

    def _change(self, port: int, target: str, on_start: Callable[[RunningProcess], None] | None) -> None:
        program = self._find()
        if program is None:
            raise Problem("Tailscale is not installed on this computer.", code=MISSING)
        heard = bytearray()
        try:
            reply = self._ask(program, ("serve", "--bg", "--yes", f"--https={port}"), (target,), ASK_TIMEOUT if target == "off" else SERVE_TIMEOUT, on_start, heard.extend)  # fmt: skip
        except ProcessError:
            _look_for_page(bytes(heard))
            raise
        said = reply.output + b"\n" + reply.errors
        _look_for_page(said)
        if reply.code != 0:
            if b"denied" in said.lower():
                raise DeniedError(DENIED, code="denied")
            raise Problem(CHANGED)

    def allow(self, user: str, on_start: Callable[[RunningProcess], None] | None = None) -> None:
        """Let this person change what Tailscale passes on. The system asks for the password in its own window."""
        program, asker = self._find(), find_binary("pkexec") if sys.platform == "linux" else None
        if program is None or asker is None or not _USER.fullmatch(user):
            raise Problem("Veil cannot ask for this on your system.")
        reply = self._start(asker, (str(program), "set", f"--operator={user}"), (), timeout=ALLOW_TIMEOUT, on_start=on_start)  # fmt: skip
        if reply.code != 0:
            raise Problem(
                "Nothing was changed. The password was not given, or this system could not ask for it."
            )

    def _ask(
        self, program: Path, options: Sequence[str], values: Sequence[str] = (), timeout: float = ASK_TIMEOUT,
        on_start: Callable[[RunningProcess], None] | None = None, watch: Callable[[bytes], None] | None = None,
    ) -> ProcessResult:  # fmt: skip
        """The only way to the program. What is not one of these questions is not asked."""
        known = (
            (tuple(options) in {("status", "--json", "--peers=false"), ("serve", "status", "--json")} and not values)
            or (
                tuple(options) in {("serve", "--bg", "--yes", f"--https={port}") for port in PORTS}
                and len(values) == 1 and (values[0] == "off" or bool(_TARGET.fullmatch(values[0])))
            )
        )  # fmt: skip
        if not known:
            raise ValueError("Veil never asks Tailscale for this.")
        # On macOS, the app and the command are the same file.
        return self._start(program, options, values, timeout=timeout, on_start=on_start, watch=watch, environment={"TAILSCALE_BE_CLI": "1"})  # fmt: skip


def _look_for_page(said: bytes) -> None:
    if found := _AGREE.search(said.decode("utf-8", "replace")):
        raise AgreeError(found[0])


def _read(reply: ProcessResult) -> dict[str, Any]:
    try:
        found = json.loads(reply.output) if reply.code == 0 and not reply.truncated else None
    except (ValueError, RecursionError):
        return {}
    return found if isinstance(found, dict) else {}


def _version(text: str) -> tuple[int, ...]:
    found = re.match(r"(\d{1,6})\.(\d{1,6})", text)
    return (int(found[1]), int(found[2])) if found else (0,)


def _dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _passed(config: dict[str, Any], name: str) -> dict[int, Passed]:
    """Read what is passed on. What people started in a terminal counts, too, and so does everything unknown."""
    found: dict[int, Passed] = {}
    for part in (config, *map(_dict, _dict(config.get("Foreground")).values())):
        for port in _dict(part.get("TCP")):
            if str(port).isdigit():
                found.setdefault(int(port), Passed())
        for place, server in _dict(part.get("Web")).items():
            host, _, port = str(place).rpartition(":")
            if not port.isdigit():
                continue
            handlers = _dict(_dict(server).get("Handlers"))
            only = (
                _dict(handlers.get("/"))
                if set(handlers) == {"/"} and host.lower() == name and part is config
                else {}
            )
            found[int(port)] = Passed(str(only.get("Proxy") or "").rstrip("/"))
        for place, on in _dict(part.get("AllowFunnel")).items():
            port = str(place).rpartition(":")[2]
            if on and port.isdigit():
                found[int(port)] = Passed(found.get(int(port), Passed()).target, True)
    return found
