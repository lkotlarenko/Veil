# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The sites that somebody is signed in to, so that Fetch gets the same files as their browser.

A person signs in to a site themselves, in a window of the browser on the computer of Veil, or enters the cookies of
their own browser. Veil never sees the password. The cookies are secrets: encrypted, for one person, and never told to
a page. Every site only gets those that a browser would send there, and only over an encrypted connection.
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from veil.addons.fetch.links import checked_link
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.i18n import N, t
from veil.core.job import Job
from veil.core.site_session import MAX_COOKIES, entered, pairs
from veil.security import window
from veil.security.files import private_folder
from veil.security.window import Found

PATIENCE = 10 * 60.0  # How long a window stays open.
MAX_SITES = 50
MAX_FOUND = 150
_SECRET = "sites"  # noqa: S105 - its name, not its content
NOT_HERE = N(
    "Open Veil on the computer where it runs to sign in with a window, or enter the cookies by hand."
)


@dataclass(frozen=True)
class Account:
    agent: str
    cookies: tuple[Found, ...]
    since: float


def site_of(url: str) -> str:
    return (urlsplit(url).hostname or "").lower().removeprefix("www.")


def _belongs(found: Found, host: str, site: str) -> bool:
    """Browsers refuse cookies for a whole ending such as ".com", so a wide one of this host is fine."""
    return found.fits(host) or found.host == site or found.host.endswith(f".{site}")


def _usable(found: Found) -> bool:
    text = f"{found.name}={found.value}"
    return bool(found.name) and text.isascii() and text.isprintable() and ";" not in text


class Accounts:
    def __init__(self, context: AddonContext) -> None:
        self._context = context
        self._lock = threading.Lock()
        self._known: dict[str, Account] | None = None
        self._done: set[str] = set()  # Jobs whose person said that they are signed in.

    # --- What is kept ---

    def _all(self) -> dict[str, Account]:
        """Needs the lock."""
        if self._known is None:
            kept = json.loads(self._context.get_secret(_SECRET) or "{}")
            self._known = {
                site: Account(
                    item["agent"], tuple(Found(*cookie) for cookie in item["cookies"]), item["since"]
                )
                for site, item in kept.items()
            }
        return self._known

    def _keep(self, known: dict[str, Account]) -> None:
        kept = {
            site: {"agent": item.agent, "since": item.since,
                   "cookies": [[one.domain, one.name, one.value, one.path] for one in item.cookies]}
            for site, item in known.items()
        }  # fmt: skip
        self._context.set_secret(_SECRET, json.dumps(kept) if kept else "")
        self._known = known

    def _join(self, site: str, account: Account) -> None:
        with self._lock:
            known = {name: item for name, item in self._all().items() if name != site}
            if len(known) >= MAX_SITES:
                raise Problem("Fetch is signed in to too many sites. Sign out of one first.", status=409)
            self._keep({**known, site: account})

    def forget(self, site: str) -> None:
        with self._lock:
            self._keep({name: item for name, item in self._all().items() if name != site})

    def public(self, *, here: bool) -> dict[str, Any]:
        """What a page may know. The cookies themselves are never told."""
        with self._lock:
            sites = [{"site": site, "since": item.since} for site, item in sorted(self._all().items())]
        return {"sites": sites, "window": window.offered() if here else ""}

    def headers(self, url: str) -> Mapping[str, str]:
        """What one address gets, like in a browser. It is asked again for every redirect."""
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
        if parts.scheme != "https" or not host:
            return {}
        path = parts.path or "/"
        with self._lock:
            accounts = list(self._all().values())
        for account in accounts:
            fitting = [
                f"{one.name}={one.value}"
                for one in account.cookies
                if one.fits(host) and (path == one.path or path.startswith(one.path.rstrip("/") + "/"))
            ]
            if fitting:
                # Many sites only accept a login together with the browser that made it.
                return {
                    "Cookie": "; ".join(fitting),
                    **({"User-Agent": account.agent} if account.agent else {}),
                }
        return {}

    # --- By hand ---

    def enter(self, url: str, agent: str, cookies: str) -> str:
        site = site_of(_secure(url))
        session = entered(agent, cookies, (site,))
        if not session.cookies:
            raise Problem("Enter the cookies first.")
        found = tuple(
            Found(f".{site}", name, part.partition("=")[2]) for name, part in pairs(session.cookies).items()
        )
        self._join(site, Account(session.agent, found[:MAX_FOUND], time.time()))
        return site

    # --- The window ---

    def start(self, url: str, *, here: bool) -> Job:
        address = _secure(url)
        if not here or not window.offered():
            raise Problem(NOT_HERE, status=409)
        return self._context.submit(
            "sign-in", {"url": address}, title=t("Signing in to {site}", site=site_of(address))
        )

    def done(self, job_id: str) -> None:
        """The person is signed in. The window can close."""
        if self._context.job(job_id) is None:
            raise Problem("This window is not open any more.", status=404)
        self._done.add(job_id)

    def run(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        job.told = True  # Whoever signs in is looking at it.
        url = str(params["url"])
        host, site = (urlsplit(url).hostname or "").lower(), site_of(url)
        browser = window.installed_browser()
        if browser is None:
            raise Problem(NOT_HERE)
        try:
            signed = window.sign_in(
                browser, url, lambda found: _belongs(found, host, site), outbound=self._context.outbound,
                folder=private_folder(self._context.cache / "windows"), timeout=PATIENCE, pause=job.pause,
                done=lambda: job.id in self._done, on_open=lambda stop: _stop_with(job, stop),
            )  # fmt: skip
        finally:
            self._done.discard(job.id)
        found = [one for one in signed.cookies if _usable(one)][:MAX_FOUND] if signed else []
        if signed is None or not found:
            return {"signed": False, "site": site}
        if sum(len(one.name) + len(one.value) + 2 for one in found) > MAX_COOKIES:
            raise Problem("This site keeps too much in the browser. Veil cannot take over the sign-in.")
        self._join(site, Account(signed.agent, tuple(found), time.time()))
        return {"signed": True, "site": site}


def _secure(url: str) -> str:
    """The address of a site, also without https:// in front. A login never travels without encryption."""
    text = url.strip()
    if text and "://" not in text:
        text = f"https://{text}"
    if not checked_link(text).lower().startswith("https://"):
        raise Problem("Veil only signs in to sites with an encrypted address, one that begins with https://.")
    return text


def _stop_with(job: Job, stop: Any) -> None:
    job.on_stop(stop)
