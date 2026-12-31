# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Letting a person pass the check of a site: in a window of the installed browser, or by entering the cookies.

The window only opens on the computer that runs Veil, and only when somebody there asks for it, so no site can make
windows appear. Veil waits for the cookie of the check and does nothing in the window itself.
"""

from __future__ import annotations

import json
from typing import Any

from veil.addons.folio.extensions import Extensions
from veil.addons.folio.sessions import PASSED, Session, entered, pairs
from veil.core.browser import has_screen, screen_environment
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.i18n import N, t
from veil.core.job import Job
from veil.security import window
from veil.security.files import private_folder

PATIENCE = 5 * 60.0  # How long a window stays open.
NOT_HERE = N(
    "Open Veil on the computer where it runs to use the verification window, or enter the cookies by hand."
)


def window_browser() -> str:
    """The browser whose window can appear on this computer, or nothing."""
    if not has_screen() and not {"DISPLAY", "WAYLAND_DISPLAY"} & screen_environment().keys():
        return ""
    found = window.installed_browser()
    return found.name if found else ""


class Checks:
    def __init__(self, context: AddonContext, extensions: Extensions) -> None:
        self._context = context
        self._extensions = extensions

    def session(self, extension: str, *, here: bool) -> dict[str, Any]:
        """What a page may know. The cookies themselves never leave the computer."""
        about = json.loads(self._extensions.row(extension)["about"])
        visitor = self._extensions.state_of(extension).visitor
        session = visitor.session
        return {
            "agent": session.agent, "set": bool(session.cookies or visitor.cookies()), "entered": bool(session.cookies),
            "hosts": list(self._extensions.hosts(extension)), "url": about["url"], "window": window_browser() if here else "",
        }  # fmt: skip

    def enter(self, extension: str, agent: str, cookies: str | None) -> None:
        """Take over the name and the cookies of a browser. Without ``cookies``, the ones from before stay."""
        self._extensions.row(extension)
        old = self._extensions.state_of(extension).visitor.session.cookies
        hosts = self._extensions.hosts(extension)
        self._join(extension, entered(agent, old if cookies is None else cookies, hosts))

    def clear(self, extension: str) -> None:
        """Forget every cookie of a site, those that it set itself included."""
        self._extensions.row(extension)
        self._extensions.state_of(extension).visitor.forget()
        self._join(extension, Session(hosts=self._extensions.hosts(extension)))

    def _join(self, extension: str, session: Session) -> None:
        state = self._extensions.state_of(extension)
        state.visitor.join(session)
        with state.lock:
            state.made.clear()
        self._extensions.keep(extension, state, {})

    # --- The window ---

    def start(self, extension: str, *, here: bool) -> dict[str, Any]:
        name = self._extensions.row(extension)["name"]
        if not here or not window_browser():
            raise Problem(NOT_HERE, status=409)
        if not self._address(extension):
            raise Problem(
                "This extension does not say which site it belongs to, so Veil cannot send cookies."
            )
        job = self._context.submit("window", {"id": extension}, title=t("Browser check of {name}", name=name))
        return {"job": job.snapshot()}

    def _address(self, extension: str) -> str:
        """The page that wanted the check, or the start page of the site."""
        hosts = self._extensions.hosts(extension)
        asked = self._extensions.state_of(extension).visitor.check_at
        about = json.loads(self._extensions.row(extension)["about"])
        everywhere = Session(cookies=PASSED, hosts=hosts)
        return next((url for url in (asked, str(about["url"])) if url and everywhere.cookies_for(url)), "")

    def run(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        extension = str(params["id"])
        job.told = True  # Whoever passes the check is looking at it.
        browser, url = window.installed_browser(), self._address(extension)
        if browser is None or not url:
            raise Problem(NOT_HERE)
        hosts = self._extensions.hosts(extension)
        passed = window.pass_check(
            browser, url, PASSED, lambda host: any(host == name or host.endswith(f".{name}") for name in hosts),
            outbound=self._context.outbound, folder=private_folder(self._context.cache / "windows"), timeout=PATIENCE,
            pause=job.pause, on_open=lambda stop: _stop_with(job, stop),
        )  # fmt: skip
        if passed is None:
            return {"passed": False}
        others = pairs(self._extensions.state_of(extension).visitor.session.without_check().cookies)
        cookies = "; ".join([*others.values(), f"{PASSED}={passed.value}"])
        self._join(extension, entered(passed.agent, cookies, hosts))
        return {"passed": True}


def _stop_with(job: Job, stop: Any) -> None:
    job.on_stop(stop)
