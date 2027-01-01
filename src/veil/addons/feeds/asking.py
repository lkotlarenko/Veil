# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Everything that Feeds asks on the internet. It all goes through ``security/outbound.py``."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin, urlsplit

from veil.addons.feeds.page import main_part
from veil.addons.feeds.reading import (
    Article,
    BadFeed,
    Feed,
    feeds_in_page,
    read_article,
    read_feed,
    web_address,
)
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.i18n import N, t
from veil.core.job import Job
from veil.core.media_types import picture_type
from veil.security.outbound import OutboundError, OutboundResponse

MAX_FEED, MAX_PAGE, MAX_PICTURE = 16 * 1024**2, 8 * 1024**2, 16 * 1024**2
PATIENCE = 25.0
ACCEPT = "application/atom+xml, application/rss+xml, application/feed+json, application/xml;q=0.9, text/html;q=0.8, */*;q=0.5"  # fmt: skip
GUESSES = ("/feed", "/rss.xml", "/atom.xml", "/index.xml")  # Where feeds are if the page does not say.
MAX_WAIT = 24 * 3600.0
NO_FEED = N("Veil found no feed at this address. Look for a link named RSS or Feed on the website.")
_AGE = re.compile(r"(?:^|[,\s])max-age=(\d{1,9})")


class AskProblem(Problem):
    """``gone`` says that asking again is of no use, and ``wait`` how long the server wants to be left alone."""

    def __init__(self, text: str, *, gone: bool = False, wait: float = 0) -> None:
        super().__init__(text, status=502)
        self.gone = gone
        self.wait = wait


@dataclass(frozen=True)
class Asked:
    """``feed`` is None if nothing has changed. ``rest`` is how long the server says that its answer stays true."""

    feed: Feed | None
    address: str
    etag: str = ""
    modified: str = ""
    rest: float = 0


def typed_address(text: str) -> str:
    """What somebody typed or pasted, as an address."""
    text = text.strip()
    if text.lower().startswith("feed:"):  # Written like feed:https://… or feed://…
        text = text[5:].removeprefix("//")
    address = web_address(text if "://" in text else f"https://{text}")
    if not address or "." not in (urlsplit(address).hostname or ""):
        raise Problem("Enter the address of a website or of a feed, such as example.org.")
    return address


class Asker:
    def __init__(self, context: AddonContext, clock: Callable[[], float]) -> None:
        self._context = context
        self._clock = clock

    @contextmanager
    def _open(self, address: str, limit: int, job: Job | None, headers: Mapping[str, str]) -> Iterator[OutboundResponse]:  # fmt: skip
        try:
            response = self._context.outbound.open(
                address, headers={"User-Agent": "Veil", "Accept-Encoding": "gzip", **headers}, allow=lambda url: url.startswith("https://"),
                max_bytes=limit, idle_timeout=15.0, total_timeout=PATIENCE,
            )  # fmt: skip
        except OutboundError as exc:
            if job:
                job.check()
            raise AskProblem(str(exc)) from exc
        withdraw = job.on_stop(response.abort) if job else lambda: None
        try:
            if response.status not in {200, 304}:
                raise self._refused(response)
            yield response
        except OutboundError as exc:
            if job:
                job.check()
            raise AskProblem(str(exc)) from exc
        finally:
            withdraw()
            response.close()

    def _refused(self, response: OutboundResponse) -> AskProblem:
        status = response.status
        if status == 410:
            return AskProblem(N("The website says that this is gone for good."), gone=True)
        if status == 404:
            return AskProblem(N("There is nothing at this address any more."))
        if status in {401, 403}:
            return AskProblem(N("The website does not let Veil read this."))
        wait = self._wait(response.headers.get("Retry-After") or "")
        if status in {429, 503}:
            return AskProblem(N("The website asks for a break. Veil waits before it asks again."), wait=wait or 3600.0)  # fmt: skip
        return AskProblem(t("The website could not answer (status {status}).", status=status), wait=wait)

    def _wait(self, value: str) -> float:
        value = value.strip()
        if value.isascii() and value.isdigit() and len(value) < 10:
            return min(float(value), MAX_WAIT)
        try:
            return max(0.0, min(parsedate_to_datetime(value).timestamp() - self._clock(), MAX_WAIT))
        except (ValueError, TypeError, OverflowError, IndexError):
            return 0

    def feed(self, address: str, etag: str = "", modified: str = "", job: Job | None = None) -> Asked:
        """Ask for a feed. With ``etag`` and ``modified``, a server only sends it if it has changed."""
        headers = {"Accept": ACCEPT, **({"If-None-Match": etag} if etag else {}), **({"If-Modified-Since": modified} if modified else {})}  # fmt: skip
        with self._open(address, MAX_FEED, job, headers) as response:
            age = _AGE.search(response.headers.get("Cache-Control") or "")
            rest = min(float(age[1]), MAX_WAIT) if age else 0.0
            if response.status == 304:
                return Asked(None, address, etag, modified, rest)
            data = response.read_decoded(MAX_FEED)
            tag, changed = ((response.headers.get(name) or "")[:500] for name in ("ETag", "Last-Modified"))
            try:
                return Asked(read_feed(data, response.url), address, tag, changed, rest)
            except BadFeed as exc:
                raise AskProblem(NO_FEED) from exc

    def discover(self, text: str) -> tuple[list[tuple[str, str]], Asked | None]:
        """Find the feeds at an address that somebody typed. If there is only one, it is already read."""
        address = typed_address(text)
        with self._open(address, MAX_FEED, None, {"Accept": ACCEPT}) as response:
            data, base = response.read_decoded(MAX_FEED), response.url
            tag, changed = ((response.headers.get(name) or "")[:500] for name in ("ETag", "Last-Modified"))
        try:
            return [(address, "")], Asked(read_feed(data, base), address, tag, changed)
        except BadFeed:
            found = feeds_in_page(data, base)
        if len(found) > 1:
            return found, None
        for guess in [found[0][0]] if found else [urljoin(base, place) for place in GUESSES]:
            try:
                return [(guess, "")], self.feed(guess)
            except AskProblem:
                continue
        raise Problem(NO_FEED)

    def whole_text(self, address: str, *, trackers: bool) -> Article:
        """Read the web page of an article, and leave out everything around its text."""
        with self._open(address, MAX_PAGE, None, {"Accept": "text/html"}) as response:
            if "html" not in response.media_type.lower():
                raise Problem("The web page of this article holds no text that Veil can read.")
            data, base = response.read_decoded(MAX_PAGE), response.url
            charset = response.headers.get_content_charset("") or ""
        return read_article(main_part(decoded(data, charset)), base, trackers=trackers)

    def picture(self, address: str) -> bytes:
        with self._open(address, MAX_PICTURE, None, {"Accept": "image/avif,image/webp,image/*"}) as response:
            data = response.read_decoded(MAX_PICTURE)
        if not picture_type(data[:32]):
            raise Problem("This picture cannot be shown.", status=404)
        return data


_CHARSET = re.compile(rb"<meta[^>]{0,300}charset\s*=\s*[\"']?\s*([A-Za-z0-9_-]{2,30})", re.IGNORECASE)


def decoded(data: bytes, charset: str) -> str:
    """The text of a web page, in the way of writing that it names."""
    named = _CHARSET.search(data[:4096])
    for name in (charset, named[1].decode() if named else "", "utf-8"):
        try:
            if name:
                return data.decode(name)
        except (LookupError, UnicodeDecodeError):
            continue
    return data.decode("utf-8", "replace")
