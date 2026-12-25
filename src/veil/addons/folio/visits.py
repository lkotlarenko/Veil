# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What one extension does on the internet. Every request goes through security/outbound.py.

Each extension has its own cookies, which no other extension and no catalog ever sees.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from email.message import Message
from http.cookiejar import Cookie, CookieJar
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from urllib.request import Request

from veil.addons.folio.fetching import BROWSER_CHECK, Fetcher, is_browser_check
from veil.core.contract import AddonContext
from veil.core.i18n import in_this_language, t
from veil.core.jobs import Job
from veil.security.outbound import OutboundError

MAX_BODY = 24 * 1024**2
MAX_BODIES = 64 * 1024**2  # For everything that one question to an extension needs.
MAX_REQUESTS = 300
MAX_HEADERS = 60
MAX_HEADER = 16 * 1024
MAX_COOKIES = 300
MAX_COOKIE = 8 * 1024
PARALLEL = 5
TIME = 30.0
MAX_TIME = 60.0
MAX_PERIOD = 3600.0
AGENT = "Mozilla/5.0 (compatible; Veil)"
# A redirect to another site must not take a login along.
PRIVATE = {"authorization", "cookie"}


class _Received:
    """A response as ``http.cookiejar`` wants it."""

    def __init__(self, headers: Message) -> None:
        self._headers = headers

    def info(self) -> Message:
        return self._headers


@dataclass
class Trip:
    """What one question to an extension used so far."""

    job: Job | None = None
    requests: int = 0
    received: int = 0
    answers: int = 0  # Real ones, no checks of the browser.
    trouble: str = ""  # Why the last request did not work.
    lock: threading.Lock = field(default_factory=threading.Lock)


class Visitor:
    def __init__(self, context: AddonContext, cookies: Sequence[Mapping[str, Any]] = ()) -> None:
        self._context = context
        self._fetcher = Fetcher(context)
        self._lock = threading.Lock()
        self._jar = CookieJar()
        self._limit: tuple[int, float] | None = None
        self._times: deque[float] = deque()
        self.changed = False
        for item in cookies:
            self._jar.set_cookie(_cookie(item))

    # --- Cookies ---

    def cookies(self) -> list[dict[str, Any]]:
        """Return everything that is worth keeping."""
        with self._lock:
            self.changed = False
            kept = [cookie for cookie in self._jar if len(cookie.value or "") <= MAX_COOKIE]
        return [
            {"name": item.name, "value": item.value or "", "domain": item.domain, "path": item.path,
             "secure": item.secure, "expires": item.expires, "wide": item.domain_initial_dot}
            for item in kept[-MAX_COOKIES:]
        ]  # fmt: skip

    def forget(self) -> None:
        with self._lock:
            self._jar.clear()
            self.changed = True

    def _answered(self, url: str, headers: Message) -> None:
        if headers.get_all("Set-Cookie"):
            with self._lock:
                self._jar.extract_cookies(_Received(headers), Request(url))  # type: ignore[arg-type]  # noqa: S310 - never opened
                self.changed = True

    def _cookies_for(self, url: str) -> str:
        request = Request(url)  # noqa: S310 - never opened
        with self._lock:
            self._jar.add_cookie_header(request)
        return request.get_header("Cookie") or ""

    def headers(self, first: str, own: Mapping[str, str]) -> Any:
        """Return the headers for each address on the way. ``own`` are those of the extension."""
        known = {name.lower(): value for name, value in own.items()}

        def headers(url: str) -> Mapping[str, str]:
            same = urlsplit(url)[:2] == urlsplit(first)[:2]
            found = {name: value for name, value in known.items() if same or name not in PRIVATE}
            cookies = [found.pop("cookie", ""), self._cookies_for(url)]
            names = {part.partition("=")[0].strip() for part in cookies[0].split(";")}
            kept = [part for part in cookies[1].split("; ") if part and part.partition("=")[0] not in names]
            joined = "; ".join(part for part in (cookies[0].strip("; "), *kept) if part)
            found = {
                "user-agent": AGENT,
                "accept": "*/*",
                **found,
                "accept-encoding": "gzip",
                **({"cookie": joined} if joined else {}),
            }
            return {
                "-".join(part.capitalize() for part in name.split("-")): value
                for name, value in found.items()
            }

        return headers

    # --- Requests ---

    def slow_down(self, limit: object) -> None:
        """An extension knows how many requests its site likes: a number for a number of seconds."""
        if (
            isinstance(limit, list)
            and len(limit) == 2
            and all(isinstance(part, int | float) for part in limit)
        ):
            count, seconds = int(limit[0]), min(float(limit[1]), MAX_PERIOD)
            self._limit = (count, seconds) if count > 0 and seconds > 0 else None

    def _wait(self, trip: Trip) -> None:
        while True:
            with self._lock:
                now = time.monotonic()
                if self._limit is None:
                    return
                count, seconds = self._limit
                while self._times and now - self._times[0] >= seconds:
                    self._times.popleft()
                if len(self._times) < count:
                    self._times.append(now)
                    return
                rest = seconds - (now - self._times[0])
            pause(trip.job, min(rest, 5.0) + 0.01)

    def fetch(
        self, requests: object, bodies: Sequence[bytes], trip: Trip
    ) -> tuple[dict[str, Any], list[bytes]]:
        """Do what an extension asks for. Return one answer for each request, and their contents."""
        if not isinstance(requests, list) or not all(isinstance(item, dict) for item in requests):
            raise ValueError("These are no requests.")
        if len(requests) == 1:
            found = [self._one(requests[0], bodies, trip)]
        else:
            with ThreadPoolExecutor(PARALLEL) as pool:
                found = list(pool.map(in_this_language(lambda item: self._one(item, bodies, trip)), requests))
        answers: list[dict[str, Any]] = []
        parts: list[bytes] = []
        for answer, body in found:
            if body is not None:
                answer["body"] = len(parts)
                parts.append(body)
            answers.append(answer)
        return {"answers": answers}, parts

    def _one(
        self, request: dict[str, Any], bodies: Sequence[bytes], trip: Trip
    ) -> tuple[dict[str, Any], bytes | None]:
        """Failures never stop an extension. It decides itself what to do then."""
        url, at = str(request["url"]), int(request["body"])
        headers = {str(name): str(value) for name, value in dict(request["headers"]).items()}
        if len(headers) > MAX_HEADERS or any(len(value) > MAX_HEADER for value in headers.values()):
            return {"error": True}, None
        with trip.lock:
            trip.requests += 1
            if trip.requests > MAX_REQUESTS or trip.received > MAX_BODIES:
                trip.trouble = t("It asked for too much at once.")
                return {"error": True}, None
        wanted = float(request["timeout"] or 0)
        try:
            self._wait(trip)
            with self._context.outbound.open(
                url, headers=self.headers(url, headers), allow=lambda _url: True, max_bytes=MAX_BODY,
                method=str(request["method"]), body=bodies[at] if at >= 0 else b"", answered=self._answered,
                total_timeout=min(wanted, MAX_TIME) if wanted > 0 else TIME,
            ) as response:  # fmt: skip
                withdraw = trip.job.on_stop(response.abort) if trip.job else lambda: None
                try:
                    body = response.read_decoded(MAX_BODY)
                finally:
                    withdraw()
        except OutboundError as exc:
            if trip.job:
                trip.job.check()
            trip.trouble = str(exc)
            return {"error": True}, None
        known: dict[str, str] = {}
        for name, value in response.headers.items():
            lower = name.lower()
            known[lower] = f"{known[lower]}, {value}" if lower in known else str(value)
        with trip.lock:
            trip.received += len(body)
            if is_browser_check(response.status, known):
                trip.trouble = BROWSER_CHECK
            else:
                trip.answers += 1
        for name in ("content-encoding", "content-length", "transfer-encoding"):
            known.pop(name, None)  # They describe what was sent, and not what the extension gets.
        return {"status": response.status, "url": response.url, "headers": known}, body

    def picture(self, url: str, own: Mapping[str, str], path: Path, job: Job | None) -> None:
        """Save a picture as it is."""
        self._wait(Trip(job))
        self._fetcher.picture(url, self.headers(url, own), path, job)

    def file(self, url: str, own: Mapping[str, str], path: Path, limit: int, job: Job | None) -> None:
        """Save an archive."""
        self._wait(Trip(job))
        self._fetcher.save(
            url,
            self.headers(url, own),
            path,
            limit,
            job=job,
            timeout=300.0,
            check=lambda head: head.startswith(b"PK"),
        )


def pause(job: Job | None, seconds: float) -> None:
    """Wait. Stopping the job ends it at once."""
    if job:
        job.pause(seconds)
    else:
        time.sleep(seconds)


def _cookie(item: Mapping[str, Any]) -> Cookie:
    domain, expires = str(item["domain"]), item.get("expires")
    return Cookie(
        0, str(item["name"]), str(item["value"]), None, False, domain, bool(item.get("wide")), bool(item.get("wide")),
        str(item.get("path") or "/"), True, bool(item.get("secure")),
        int(expires) if isinstance(expires, int | float) else None, expires is None, None, None, {},
    )  # fmt: skip
