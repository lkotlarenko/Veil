# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Asking a calendar server or an address with a calendar file.

Every single request goes through ``security/service_client.py``, also those to which a server sends us on: the address is checked
again each time, and the home network is only allowed for the one computer that the owner typed in. The password only goes to that
computer, and to others below the same name, because some large services keep each calendar on another one.
"""

from __future__ import annotations

import base64
from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import quote, urljoin, urlsplit

from veil.core.errors import Problem
from veil.core.i18n import t
from veil.security.outbound import OutboundError
from veil.security.service_client import ServiceClient, service_address

MAX_HOPS = 5
MAX_ADDRESS = 2000
MAX_ANSWER = 20 * 1024 * 1024
TIMEOUT = 60.0
_GOOGLE = {
    "calendar.google.com",
    "www.google.com",
}  # The addresses of their pages look like calendars, but are none.
_REDIRECTS = {301, 302, 303, 307, 308}
_PLAIN = "/:@!$&'()*+,;=~-._%"
BUSY = {408, 425, 429, 500, 502, 503, 504, 509}


class RemoteProblem(Problem):
    """The text is for people. ``later`` tells that trying again may help. Otherwise the owner has to change something."""

    def __init__(self, message: str, *, later: bool = False, status: int = 502) -> None:
        super().__init__(message, status=status)
        self.later = later


@dataclass(frozen=True)
class Answer:
    status: int
    headers: Mapping[str, str]
    data: bytes
    url: str


def clean_address(url: str) -> str:
    """Check what the owner typed. Calendars are only fetched with encryption."""
    url = url.strip()
    if url.lower().startswith("webcal"):
        url = "https" + url[url.find(":") :]
    if "://" not in url:
        url = f"https://{url}"
    if len(url) > MAX_ADDRESS:
        raise RemoteProblem("The address is too long.", status=400)
    if url.lower().startswith("http://"):
        raise RemoteProblem("The address begins with http://, so others in between could read your calendar. Use https://.", status=400)  # fmt: skip
    try:
        parts = urlsplit(url)
        service_address(f"{parts.scheme}://{parts.netloc}{parts.path}")
    except ValueError:
        raise RemoteProblem("The address is not valid.", status=400) from None
    except OutboundError as exc:
        raise RemoteProblem(str(exc), status=400) from None
    if (parts.hostname or "").lower() in _GOOGLE and not parts.path.lower().endswith(".ics"):
        raise RemoteProblem("This address only opens Google Calendar in a browser. Copy the “Secret address in iCal format” from its settings. It ends with .ics.", status=400)  # fmt: skip
    return url.split("#")[0]


def host_of(url: str) -> str:
    return (urlsplit(url).hostname or "").lower().rstrip(".")


def _place(url: str) -> tuple[str, str, int]:
    parts = urlsplit(url)
    return parts.scheme, (parts.hostname or "").lower().rstrip("."), parts.port or 443


def related(first: str, other: str) -> bool:
    """Whether both names are below the same one, such as caldav.example.org and p12-caldav.example.org.

    The name above has to have two parts at least, and the first name three. So nobody is related only because of “.org”.
    """
    above = first.split(".")[1:]
    return first == other or (len(above) >= 2 and not above[-1].isdigit() and other.split(".")[1:] == above)


class Remote:
    """One address that the owner typed in, with what is needed to use it."""

    def __init__(
        self, client: ServiceClient, url: str, *, home: bool, user: str = "", password: str = ""
    ) -> None:
        self._client = client
        self.url = url
        self._home = home
        self._login = (
            base64.b64encode(f"{user}:{password}".encode()).decode("ascii") if user or password else ""
        )

    def may_know(self, url: str) -> bool:
        """Whether the password may go there."""
        try:
            scheme, host, port = _place(url)
            own = _place(self.url)
        except ValueError:
            return False
        return (scheme, host, port) == own or (
            scheme == "https" and port == own[2] == 443 and related(own[1], host)
        )

    def ask(self, method: str, url: str, *, headers: Mapping[str, str] | None = None, body: bytes = b"", limit: int = MAX_ANSWER) -> Answer:  # fmt: skip
        """Send one request, and follow when the server knows a better address. Changes are never sent elsewhere."""
        for _hop in range(MAX_HOPS + 1):
            answer = self._once(method, url, headers or {}, body, limit)
            if answer.status not in _REDIRECTS or method in {"PUT", "DELETE"}:
                return answer
            location = answer.headers.get("Location", "")
            if not location:
                break
            url = urljoin(url, location)
            if self._login and not self.may_know(url):
                raise RemoteProblem("The server sends Veil to someone else, who must not get your password. Check the address.")  # fmt: skip
        raise RemoteProblem("The server sends Veil from one address to the next. Check the address.")

    def _once(self, method: str, url: str, headers: Mapping[str, str], body: bytes, limit: int) -> Answer:
        try:
            parts = urlsplit(url)
            same = _place(url) == _place(self.url)
            place = service_address(f"{parts.scheme}://{parts.netloc}{parts.path}", home=self._home and same)
            target = quote(parts.path or "/", safe=_PLAIN) + (f"?{quote(parts.query, safe=_PLAIN + '?')}" if parts.query else "")  # fmt: skip
            login = {"Authorization": f"Basic {self._login}"} if self._login and self.may_know(url) else {}
            sent = {"User-Agent": "Veil", "Accept-Encoding": "gzip", **headers, **login}
            with self._client.open(
                place, method, target, headers=sent, body=(body,) if body else (), size=len(body), max_bytes=limit, total_timeout=TIMEOUT,
            ) as response:  # fmt: skip
                data = (
                    b"" if method == "HEAD" or response.status in {204, 304} else response.read_decoded(limit)
                )
                return Answer(response.status, dict(response.headers.items()), data, url)
        except OutboundError as exc:
            raise RemoteProblem(str(exc), later=True) from None
        except ValueError:
            raise RemoteProblem("The server sends Veil to an address that is not valid.") from None


def refused(status: int) -> RemoteProblem:
    """Why an answer is of no use, in words for people."""
    if status in {401, 403}:
        return RemoteProblem("The server refused the name or the password. Enter them again.")
    if status in {404, 410}:
        return RemoteProblem("There is no calendar at this address any more. Check the address.")
    if status in {405, 501}:
        return RemoteProblem("The server does not offer calendars at this address. Check the address.")
    if status == 507:
        return RemoteProblem("There is no room left at the server.", later=True)
    if status in BUSY or status == 423:
        return RemoteProblem("The server is busy or out of order. Veil tries again later.", later=True)
    return RemoteProblem(t("The server answered with an error ({status}).", status=status), later=True)
