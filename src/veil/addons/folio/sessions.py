# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What somebody takes over from their own browser, so that a site lets an extension in.

Some sites check a browser before they answer. Veil never does such a check itself. A person who passed it in
their own browser can enter the name and the cookies of that browser. Only the sites of the extension get them.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from veil.core.errors import Problem

MAX_AGENT = 500
MAX_COOKIES = 12 * 1024
PASSED = "cf_clearance"  # The cookie that says that somebody passed the check.


@dataclass(frozen=True)
class Session:
    agent: str = ""
    cookies: str = ""
    hosts: tuple[str, ...] = ()

    def cookies_for(self, url: str) -> str:
        """Return the cookies for one address. A redirect to another site gets none."""
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
        known = any(host == name or host.endswith(f".{name}") for name in self.hosts)
        return self.cookies if known and parts.scheme == "https" else ""

    def without_check(self) -> Session:
        """The same without the sign of a check. Other cookies may be a login, so they stay."""
        rest = [part for name, part in pairs(self.cookies).items() if name != PASSED]
        return Session(self.agent, "; ".join(rest), self.hosts)

    def kept(self) -> dict[str, str]:
        return {"agent": self.agent, "cookies": self.cookies}


def pairs(text: str) -> dict[str, str]:
    """The cookies of a header by their names, each as it was written."""
    parts = (part.strip() for part in text.split(";"))
    return {part.partition("=")[0].strip(): part for part in parts if part}


def hosts_of(addresses: Iterable[object]) -> tuple[str, ...]:
    hosts = {(urlsplit(str(url)).hostname or "").lower().removeprefix("www.") for url in addresses}
    return tuple(sorted(host for host in hosts if "." in host))


def kept_session(kept: Mapping[str, Any], hosts: tuple[str, ...]) -> Session:
    return Session(str(kept.get("agent") or ""), str(kept.get("cookies") or ""), hosts)


def entered(agent: str, cookies: str, hosts: tuple[str, ...]) -> Session:
    """Check what a person typed or pasted, also with the name of the header in front."""
    agent = re.sub(r"(?i)^user-agent:", "", agent.strip()).strip()
    cookies = re.sub(r"(?i)^cookie:", "", cookies.strip()).strip(" ;")
    if re.fullmatch(r"[\w.-]{30,}", cookies):
        cookies = f"{PASSED}={cookies}"  # Only the value.
    if len(agent) > MAX_AGENT or not agent.isascii() or not agent.isprintable():
        raise Problem("This is not the name of a browser. It usually begins with Mozilla/5.0.")
    good = (
        cookies.isascii() and cookies.isprintable() and all("=" in part for part in pairs(cookies).values())
    )
    if len(cookies) > MAX_COOKIES or not good:
        raise Problem("These are no cookies. They look like name=value, with a semicolon between them.")
    if cookies and not hosts:
        raise Problem("This extension does not say which site it belongs to, so Veil cannot send cookies.")
    return Session(agent, cookies, hosts)
