# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Asks sites no faster than they like it, and says in plain words why one refused."""

from __future__ import annotations

import threading
import time
from collections import OrderedDict
from email.utils import parsedate_to_datetime
from typing import Any
from urllib import parse

from veil.addons.booru.definition import SHARED_HOSTS, SourceError
from veil.core.i18n import many, t
from veil.security.outbound import OutboundClient, OutboundResponse

TRIES = 3
FIRST_REST = 2.0  # Seconds after the first “too many requests”, and twice as many after the second.
MOST_REST = 15.0  # A site that wants a longer rest gets it, and the person a message.
LONGEST = 3600.0  # Nobody is kept away for longer than this, whatever a site says.
FULL = frozenset({429, 503})  # 503 only counts with a time.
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


def wanted_rest(text: str) -> float | None:
    """Read how long a site wants to be left alone: seconds, or a date."""
    text = text.strip()
    if text.isdigit() and len(text) < 9:
        return float(text)
    try:
        then = parsedate_to_datetime(text)
    except (TypeError, ValueError):
        return None
    return max(0.0, then.timestamp() - time.time()) if then.tzinfo else None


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
        self._shut: OrderedDict[str, float] = OrderedDict()  # Until when a site is not asked at all.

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

    def _check(self, name: str) -> None:
        """A site that asked for a long rest is left alone, also if somebody tries again and again."""
        with self._lock:
            left = self._shut.get(name, 0.0) - time.monotonic()
            if left <= 0:
                self._shut.pop(name, None)
                return
        raise Busy(many(max(1, round(left / 60)), "The site gets too many requests and wants a rest. Try again in {n} minute.",
                        "The site gets too many requests and wants a rest. Try again in {n} minutes."))  # fmt: skip

    def _shut_for(self, name: str, seconds: float) -> None:
        with self._lock:
            self._shut[name] = time.monotonic() + min(seconds, LONGEST)
            self._shut.move_to_end(name)
            while len(self._shut) > MAX_HOSTS:
                self._shut.popitem(last=False)

    def _rest(self, name: str, seconds: float) -> None:
        with self._lock:
            self._next[name] = max(self._next.get(name, 0.0), time.monotonic() + seconds)

    def open(self, url: str, *, spaced: bool = True, **wishes: Any) -> OutboundResponse:
        """Like ``OutboundClient.open``. ``spaced`` is for pages: pictures come from fast servers, many at once."""
        host = (parse.urlsplit(url).hostname or "").casefold().rstrip(".")
        name = _group(host) or host
        step = self._interval if spaced and _group(host) else 0.0
        self._check(name)
        for number in range(TRIES):
            self._wait(name, step)
            response = self._outbound.open(url, **wishes)
            asked = wanted_rest(str(response.headers.get("Retry-After") or ""))
            if response.status not in FULL or (response.status != 429 and asked is None):
                break
            rest = FIRST_REST * 2**number if asked is None else asked
            if rest > MOST_REST or number == TRIES - 1:
                self._shut_for(name, rest)
                break
            response.close()
            self._rest(name, rest)
        return response
