# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The private way from outside: the own devices of the owner reach Veil through Tailscale, wherever they are.

Tailscale passes requests on to this computer's own address, and only to the port of Veil. No port of the router is opened
and nothing is on the public internet. Veil itself decides which requests it takes: the guard asks for ``host``, which is
empty as long as the owner has not switched this on. Everybody still has to log in.

Nothing here runs by itself. Veil only remembers the address. After a start, it speaks to Tailscale only if its own port has changed.
"""

from __future__ import annotations

import getpass
import logging
import threading
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from veil.core import tailnet
from veil.core.errors import Problem
from veil.core.i18n import N
from veil.core.job import Job, JobHandler
from veil.core.process import ProcessError
from veil.core.tailnet import AgreeError, DeniedError, Look, Passed, Tailnet

if TYPE_CHECKING:
    from veil.app import Application

log = logging.getLogger("veil")

OWNER, KIND = "tunnel", "change"
ON, OFF, ALLOW = "on", "off", "allow"
SETTING = "tunnel"
TIMEOUT = 300.0
TITLES = {
    ON: N("Turning on private remote access"),
    OFF: N("Turning off private remote access"),
    ALLOW: N("Asking your system"),
}
NOT_NOW = {
    tailnet.MISSING: N("Tailscale is not installed on this computer."),
    tailnet.ASLEEP: N("Tailscale is installed, but it is not running. Open it once."),
    tailnet.LOGIN: N("Sign in to Tailscale on this computer first."),
    tailnet.WAITING: N("Whoever manages your Tailscale account has to approve this computer first."),
    tailnet.PAUSED: N("Tailscale is switched off on this computer. Open it and connect."),
    tailnet.OLD: N("This Tailscale is too old. Update it first."),
    tailnet.NO_NAME: N("This computer has no name in your Tailscale network. Switch on MagicDNS in your Tailscale account."),
}  # fmt: skip


@dataclass(frozen=True)
class Kept:
    """What the owner switched on: the name and the port outside, and the port of Veil to which it leads."""

    name: str
    port: int
    inside: int

    @property
    def host(self) -> str:
        """As browsers write it in a request."""
        return self.name if self.port == 443 else f"{self.name}:{self.port}"

    @property
    def target(self) -> str:
        return _target(self.inside)


def _target(port: int) -> str:
    return f"http://127.0.0.1:{port}"


def _read(text: str) -> Kept | None:
    name, *ports = text.split(" ")
    if tailnet.NAME.fullmatch(name) and len(ports) == 2 and all(port.isdigit() for port in ports):
        return Kept(name, int(ports[0]), int(ports[1]))
    return None


class Tunnel:
    def __init__(self, app: Application, network: Tailnet) -> None:
        self._app, self._network = app, network
        self._lock = threading.Lock()
        self._kept = _read(str(app.settings.get(SETTING)))
        app.jobs.register(OWNER, {KIND: JobHandler(run=self._run, timeout=TIMEOUT, keep=3600.0, aside=True)})

    # --- For every request ---

    @property
    def is_open(self) -> bool:
        return self._kept is not None and self._app.owner.is_set

    @property
    def host(self) -> str:
        """What a request has to name to come in this way. Empty if none may."""
        return self._kept.host if self._kept is not None and self._app.owner.is_set else ""

    @property
    def address(self) -> str:
        return f"https://{self.host}/" if self.host else ""

    def _keep(self, kept: Kept | None) -> None:
        self._kept = kept
        self._app.settings.set(SETTING, f"{kept.name} {kept.port} {kept.inside}" if kept else "")
        self._app.wake_all()  # Open pages from outside end if this was switched off.

    # --- For the page of the owner ---

    def public(self) -> dict[str, Any]:
        """How everything is right now. Tailscale is asked each time, and never without a page that asks."""
        kept = self._kept
        try:
            look = self._network.look()
        except (ProcessError, OSError):
            look = Look(tailnet.ASLEEP)
        state = look.state
        if state == tailnet.READY:
            state = self._state(kept, look)
        return {
            "state": state,
            "on": self.is_open,
            "address": self.address if state in {"on", "public"} else "",
            "name": look.name,
        }

    @staticmethod
    def _state(kept: Kept | None, look: Look) -> str:
        if kept is None:
            return "off"
        passed = (look.passes or {}).get(kept.port, Passed())
        if look.name != kept.name or passed.target != kept.target:
            return "lost"  # Somebody changed it in Tailscale, or signed in with another account.
        return "public" if passed.public else "on"

    def change(self, what: str, only: str = "") -> Job:
        """``only`` is the name that this computer must still have. Otherwise, nothing happens."""
        if what not in TITLES:
            raise Problem("Choose on or off.")
        if what == ON and not self._app.owner.is_set:
            raise Problem("Choose an owner password first.")
        if any(job.addon == OWNER and not job.finished for job in self._app.jobs.all()):
            raise Problem("Veil is still busy with this. Wait a moment.", status=409)
        return self._app.jobs.submit(OWNER, KIND, {"what": what, "only": only}, title=TITLES[what])

    # --- The work ---

    def _run(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        what = str(params["what"])
        try:
            with self._lock:
                if what == OFF:
                    return {"left": not self._turn_off()}
                if what == ALLOW:
                    self._network.allow(getpass.getuser(), lambda process: _end_with(job, process))
                self._turn_on(job, str(params.get("only", "")))
        except AgreeError as exc:
            return {"agree": exc.address}
        except DeniedError:
            return {"denied": True}
        except ProcessError as exc:
            job.check()
            raise Problem(str(exc)) from exc
        return {"address": self.address}

    def _look(self) -> tuple[Look, dict[int, Passed]]:
        look = self._network.look()
        if look.state != tailnet.READY:
            raise Problem(NOT_NOW[look.state], code=look.state)
        if look.passes is None:
            raise Problem(tailnet.CHANGED)
        return look, dict(look.passes)

    def _turn_on(self, job: Job, only: str) -> None:
        look, passes = self._look()
        if only and look.name != only:  # Such as after a backup came back on another computer.
            raise Problem(tailnet.CHANGED)
        before, inside = self._kept, self._app.server.port
        own = {_target(inside), *([before.target] if before else [])}
        port = next((port for port in tailnet.PORTS if port not in passes or passes[port].target in own), 0)
        if not port:
            raise Problem(
                "Tailscale already passes on other things at every port that Veil could use. Turn one of them off first."
            )
        job.check()
        self._network.serve(port, _target(inside), lambda process: _end_with(job, process))
        _, passes = self._look()
        now = passes.get(port, Passed())
        if now.target != _target(inside) or now.public:
            if now.target == _target(inside):
                self._network.stop(port)  # The whole internet could knock. That must never stay.
            raise Problem(tailnet.CHANGED)
        self._keep(Kept(look.name, port, inside))
        if (
            before is not None
            and before.port != port
            and passes.get(before.port, Passed()).target == before.target
        ):
            self._network.stop(before.port)

    def _turn_off(self) -> bool:
        """Say whether Tailscale has forgotten it, too. Veil takes no more requests in any case."""
        kept = self._kept
        self._keep(None)
        if kept is None:
            return True
        try:
            look, passes = self._look()
            # Only what Veil itself has put there. Everything else belongs to somebody else.
            if passes.get(kept.port, Passed()).target == kept.target and look.name == kept.name:
                self._network.stop(kept.port)
        except (Problem, ProcessError, OSError) as exc:
            log.info("Tailscale could not be asked to forget Veil: %s", type(exc).__name__)
            return False
        return True

    # --- With the rest of Veil ---

    def follow(self) -> None:
        """Lead to the new port of Veil after it has changed. At the old one, there could soon be another program."""
        server = getattr(self._app, "server", None)
        if server is None or not self.is_open or self._kept is None or self._kept.inside == server.port:
            return
        try:
            self.change(ON, only=self._kept.name)
        except Problem as exc:
            log.warning("The private way from outside could not follow: %s", type(exc).__name__)

    def leave(self) -> None:
        """Before Veil is removed from this computer."""
        if self._kept is not None:
            with self._lock:
                self._turn_off()


def _end_with(job: Job, process: Any) -> None:
    job.on_stop(process.stop)
