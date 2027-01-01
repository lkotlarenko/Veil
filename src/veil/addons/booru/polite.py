# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Asks sites no faster than they like it, and says in plain words why one refused."""

from __future__ import annotations

import threading
import time
from collections import OrderedDict
from typing import Any
from urllib import parse

from veil.addons.booru.definition import SHARED_HOSTS, SourceError
from veil.core.i18n import t
from veil.security.outbound import OutboundClient, OutboundResponse

TRIES = 3
FIRST_REST = 2.0  # Seconds after the first “too many requests”, and twice as many after the second.
MOST_REST = 15.0  # A site that wants a longer rest gets it, and the person a message.
MAX_HOSTS = 64


class Busy(SourceError):
    """The site has too much to do, or a problem of its own. The same question may work later."""


class NeedsKey(SourceError):
    """The site only answers to somebody with an account."""


def refusal(status: int, *, keyed: bool = False) -> SourceError:
    """What an answer with this status means for the person who looks at it."""
    if status == 429:
        return Busy("The site gets too many requests at the moment. Wait a few minutes, then try again.")
    if status >= 500:
        return Busy(t("The site has a problem of its own (status {status}). Try again later.", status=status))
    if status == 401 or (status == 403 and keyed):
        if keyed:
            return NeedsKey("The site did not accept the user ID and the API key.")
        return NeedsKey("This site asks for a user ID and an API key.")
    if status == 403:
        return SourceError(
            "The site does not let Veil in (status 403). It may need an API key, or a check that only a browser can pass."
        )
    if status in {404, 410}:
        return SourceError(t("There is no list of posts at this address (status {status}).", status=status))
    return SourceError(t("The site refused the request (status {status}). Try again later.", status=status))


def _group(host: str) -> str:
    """Boards of one hosting service count as one site, because the service counts them like that."""
    return next((shared for shared in SHARED_HOSTS if host == shared or host.endswith("." + shared)), "")


class PoliteClient:
    """The way out for all sources together. A rest that one site asks for holds for all requests to it."""

    def __init__(self, outbound: OutboundClient, interval: float) -> None:
        self._outbound = outbound
        self._interval = interval
        self._lock = threading.Lock()
        self._next: OrderedDict[str, float] = OrderedDict()

    def _wait(self, name: str, step: float) -> None:
        with self._lock:
            now = time.monotonic()
            begin = max(now, self._next.get(name, 0.0))
            if step or name in self._next:
                self._next[name] = begin + step
                self._next.move_to_end(name)
                while len(self._next) > MAX_HOSTS:
                    self._next.popitem(last=False)
        if begin > now:
            time.sleep(begin - now)

    def _rest(self, name: str, seconds: float) -> None:
        with self._lock:
            self._next[name] = max(self._next.get(name, 0.0), time.monotonic() + seconds)

    def open(self, url: str, *, spaced: bool = True, **wishes: Any) -> OutboundResponse:
        """Like ``OutboundClient.open``. ``spaced`` is for pages: pictures come from fast servers, many at once."""
        host = (parse.urlsplit(url).hostname or "").casefold().rstrip(".")
        name = _group(host) or host
        step = self._interval if spaced and _group(host) else 0.0
        for number in range(TRIES):
            self._wait(name, step)
            response = self._outbound.open(url, **wishes)
            if response.status != 429:
                break
            asked = str(response.headers.get("Retry-After") or "").strip()
            rest = float(asked) if asked.isdigit() and len(asked) < 6 else FIRST_REST * 2**number
            if rest > MOST_REST or number == TRIES - 1:
                break
            response.close()
            self._rest(name, rest)
        return response
