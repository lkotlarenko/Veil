# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Talks to one source: politely, cached and without repeating requests."""

from __future__ import annotations

import hashlib
import logging
import os
import re
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from typing import Any
from urllib import parse

from veil.addons.booru.definition import (
    DAPI_PAGE_SIZE,
    LISTING_PAGE_SIZE,
    SourceDefinition,
    SourceError,
    normalize_search_tags,
)
from veil.addons.booru.parsers import DapiParser, ListingParser
from veil.core.media_types import safe_media_type
from veil.security.outbound import OutboundClient, OutboundError, OutboundResponse

log = logging.getLogger("veil")

MAX_PAGE_BYTES = 8 * 1024 * 1024
MAX_MEDIA_BYTES = 2 * 1024 * 1024 * 1024
LISTING_TIMEOUT = 8.0
USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64; rv:155.0) Gecko/20100101 Firefox/155.0"
LISTING_CACHE_TTL = 600.0
LISTING_CACHE_MAX = 128
LISTING_CACHE_SWEEP_INTERVAL = 300.0
# Sources that need an API key are asked at most about once per second.
KEYED_API_MIN_INTERVAL = 1.05


# (items, last page offset, page said it was empty, last page offset is exact)
ListingResult = tuple[list[dict[str, Any]], int | None, bool, bool]
# Returns user id and API key. Both are read only when they are needed.
Credentials = Callable[[], tuple[str, str]]


class _PendingListing:
    """A one-shot wait primitive used to deduplicate concurrent identical fetches."""

    __slots__ = ("error", "event", "result")

    def __init__(self) -> None:
        self.event = threading.Event()
        self.result: ListingResult | None = None
        self.error: BaseException | None = None

    def resolve(self, result: ListingResult) -> None:
        if self.event.is_set():
            return
        self.result = result
        self.event.set()

    def reject(self, error_value: BaseException) -> None:
        if self.event.is_set():
            return
        self.error = error_value
        self.event.set()

    def wait(self) -> ListingResult:
        self.event.wait()
        if self.error is not None:
            raise self.error
        if self.result is None:
            raise SourceError("The site could not be read.")
        return self.result


class SourceClient:
    """Rate-limited, cached, stampede-safe client for one configured source."""

    def __init__(
        self,
        source: SourceDefinition,
        min_interval: float = 0.65,
        outbound: OutboundClient | None = None,
        credentials: Credentials = lambda: ("", ""),
    ) -> None:
        self.definition = source
        self._credentials = credentials
        self.outbound = outbound or OutboundClient()
        requested_interval = max(0.0, float(min_interval))
        self.min_interval = max(
            requested_interval, KEYED_API_MIN_INTERVAL if self.definition.api_requires_key else 0.0
        )
        self._last_request = 0.0
        self._lock = threading.RLock()
        self._request_lock = threading.Lock()
        self._listing_cache: OrderedDict[str, tuple[float, ListingResult]] = OrderedDict()
        self._pending_listings: dict[str, _PendingListing] = {}
        self._cache_sweeper: threading.Timer | None = None
        self._closed = False
        self._active_outbound = threading.Event()
        self._page_size = LISTING_PAGE_SIZE
        self._download_lock = threading.RLock()
        self._last_download_request = 0.0

    @property
    def source_id(self) -> str:
        return self.definition.id

    @property
    def page_size(self) -> int:
        """Return the source listing stride learned from its pagination markup."""
        with self._lock:
            return max(1, int(self._page_size))

    @staticmethod
    def _clone_result(result: ListingResult) -> ListingResult:
        items, last_pid, empty, last_pid_explicit = result
        cloned_items = []
        for item in items:
            cloned = dict(item)
            if isinstance(cloned.get("tags"), list):
                cloned["tags"] = list(cloned["tags"])
            if isinstance(cloned.get("url_candidates"), list):
                cloned["url_candidates"] = list(cloned["url_candidates"])
            cloned_items.append(cloned)
        return cloned_items, last_pid, empty, last_pid_explicit

    @staticmethod
    def _normalize_tag_list(tags: list[str]) -> list[str]:
        out: list[str] = []
        seen: set[str] = set()
        for raw in tags:
            for tag in normalize_search_tags(str(raw)):
                if tag not in seen:
                    seen.add(tag)
                    out.append(tag)
        return out

    def _canonical_listing_key(self, tags: list[str], pid: int) -> str:
        normalized_tags = sorted(self._normalize_tag_list(tags))
        params = [
            ("page", "post"),
            ("s", "list"),
            ("source", self.source_id),
            ("tags", " ".join(normalized_tags) if normalized_tags else "all"),
        ]
        normalized_pid = max(0, int(pid))
        if normalized_pid:
            params.append(("pid", str(normalized_pid)))
        canonical = "&".join(
            f"{parse.quote_plus(name, safe='')}={parse.quote_plus(value, safe='')}"
            for name, value in sorted(params)
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def cache_key(self, tags: list[str], pid: int) -> str:
        return self._canonical_listing_key(tags, pid)

    def _valid_item(self, item: Any) -> bool:
        if not isinstance(item, dict):
            return False
        post_id = str(item.get("id") or "")
        post_url = str(item.get("post_url") or "")
        thumb_url = str(item.get("thumb_url") or "")
        media_url = str(item.get("url") or "")
        tags = item.get("tags")
        candidates = item.get("url_candidates")
        try:
            canonical_post = self.definition.post_url(post_id)
        except ValueError:
            return False
        if candidates is None:
            candidates = [media_url]
        if (
            not isinstance(candidates, list)
            or not candidates
            or not all(isinstance(x, str) and self.definition.is_allowed_media(x) for x in candidates)
        ):
            return False
        thumb_valid = not thumb_url or self.definition.thumb_is_allowed(thumb_url)
        return (
            bool(post_id and post_id.isdigit())
            and post_url == canonical_post
            and thumb_valid
            and media_url in candidates
            and isinstance(tags, list)
            and all(isinstance(tag, str) and tag for tag in tags)
            and item.get("source") == self.source_id
        )

    def _validate_listing_result(self, result: ListingResult) -> bool:
        items, last_pid, empty, last_pid_explicit = result
        if not isinstance(items, list) or not items:
            return False
        if last_pid is not None and (not isinstance(last_pid, int) or last_pid < 0):
            return False
        if not isinstance(empty, bool) or not isinstance(last_pid_explicit, bool):
            return False
        return all(self._valid_item(item) for item in items)

    def _schedule_cache_sweeper_locked(self) -> None:
        if self._closed or not self._listing_cache:
            return
        timer = self._cache_sweeper
        if timer is not None and timer.is_alive():
            return
        timer = threading.Timer(LISTING_CACHE_SWEEP_INTERVAL, self._sweep_cache)
        timer.daemon = True
        timer.name = f"{self.source_id}-cache-sweeper"
        self._cache_sweeper = timer
        timer.start()

    def _sweep_cache(self) -> None:
        with self._lock:
            self._cache_sweeper = None
            if self._closed:
                return
            now = time.monotonic()
            expired = [key for key, entry in self._listing_cache.items() if entry[0] <= now]
            for key in expired:
                self._listing_cache.pop(key, None)
            if self._listing_cache:
                self._schedule_cache_sweeper_locked()

    def close(self) -> None:
        """Release the cache timer and wake pending callers; safe to repeat."""
        with self._lock:
            if self._closed:
                return
            self._closed = True
            timer = self._cache_sweeper
            self._cache_sweeper = None
            pending = list(self._pending_listings.values())
            self._pending_listings.clear()
            self._listing_cache.clear()
        if timer is not None:
            timer.cancel()
        shutdown_error = SourceError("This source was changed or removed. Search again.")
        for waiter in pending:
            waiter.reject(shutdown_error)

    def _trim_cache_locked(self) -> None:
        while len(self._listing_cache) > LISTING_CACHE_MAX:
            self._listing_cache.popitem(last=False)

    def _cache_get(self, key: str) -> ListingResult | None:
        now = time.monotonic()
        with self._lock:
            entry = self._listing_cache.get(key)
            if entry is None:
                return None
            if entry[0] <= now:
                self._listing_cache.pop(key, None)
                return None
            return self._clone_result(entry[1])

    def _cache_put(self, key: str, result: ListingResult) -> None:
        with self._lock:
            if self._closed or not self._validate_listing_result(result):
                return
            self._listing_cache[key] = (time.monotonic() + LISTING_CACHE_TTL, self._clone_result(result))
            self._listing_cache.move_to_end(key)
            self._trim_cache_locked()
            self._schedule_cache_sweeper_locked()

    def _trusts_page(self, url: str) -> bool:
        """Pages may redirect only within the source's own site."""
        host = (parse.urlsplit(url).hostname or "").casefold().rstrip(".")
        return host == self.definition.api_host_name or self.definition.trusts_host(host)

    def _get(self, url: str, timeout: float, dapi: bool = False) -> bytes:
        with self._request_lock:
            wait = self.min_interval - (time.monotonic() - self._last_request)
            if wait > 0:
                time.sleep(wait)
            self._last_request = time.monotonic()
        log.debug("[%s] GET %s", self.source_id, url.split("?", 1)[0])
        headers = {
            "User-Agent": USER_AGENT,
            "Accept": (
                "application/xml,text/xml;q=0.9,application/json;q=0.8,*/*;q=0.7"
                if dapi
                else "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
            ),
            "Accept-Encoding": "gzip, deflate",
            "Accept-Language": "en-US,en;q=0.8",
            "Referer": self.definition.referer_url,
        }
        self._active_outbound.set()
        try:
            with self.outbound.open(
                url, headers=headers, allow=self._trusts_page, max_bytes=MAX_PAGE_BYTES, idle_timeout=timeout
            ) as response:
                if not 200 <= response.status < 300:
                    raise SourceError(
                        f"The site refused the request (status {response.status}). Try again later."
                    )
                body = response.read_decoded(MAX_PAGE_BYTES)
        except OutboundError as exc:
            raise SourceError(str(exc)) from exc
        finally:
            self._active_outbound.clear()
        log.debug("[%s] <- %d bytes", self.source_id, len(body))
        return body

    def _api_credentials(self) -> tuple[str, str] | None:
        """Return API credentials. VEIL_<ID>_USER_ID and VEIL_<ID>_API_KEY win over saved ones."""
        prefix = "VEIL_" + re.sub(r"[^A-Z0-9]", "_", self.definition.id.upper())
        env_user = os.environ.get(prefix + "_USER_ID", "").strip()
        env_key = os.environ.get(prefix + "_API_KEY", "").strip()
        user_id, api_key = ("", "") if env_user and env_key else self._credentials()
        user_id, api_key = env_user or user_id, env_key or api_key
        if user_id.isdigit() and api_key and not api_key.lower().startswith("replace_with_your_"):
            return user_id, api_key
        return None

    def _fetch_dapi_listing(self, tags: list[str], pid: int) -> ListingResult:
        limit = DAPI_PAGE_SIZE
        url = self.definition.build_dapi_page(tags, pid, limit)
        if self.definition.api_requires_key:
            credentials = self._api_credentials()
            if credentials is None:
                raise SourceError(
                    f"{self.definition.alias} needs a user ID and an API key. Add them under Settings."
                )
            user_id, api_key = credentials
            separator = "&" if "?" in url else "?"
            url = f"{url}{separator}user_id={parse.quote(user_id)}&api_key={parse.quote(api_key)}"
        body = self._get(url, LISTING_TIMEOUT, dapi=True)
        if not body.strip():
            return ([], None, True, False)
        parser = DapiParser(self.definition)
        items, total_count = parser.parse(body)
        log.debug("[%s] %d posts, count %s", self.source_id, len(items), total_count)
        if not items:
            return ([], None, True, False)
        with self._lock:
            self._page_size = DAPI_PAGE_SIZE
        last_pid = None
        last_exact = False
        if isinstance(total_count, int) and total_count > 0:
            last_pid = max(0, ((total_count - 1) // DAPI_PAGE_SIZE) * DAPI_PAGE_SIZE)
            last_exact = True
        result = ([item.as_dict() for item in items], last_pid, False, last_exact)
        if not self._validate_listing_result(result):
            raise SourceError("The site sent an answer that Veil cannot read.")
        return result

    def _fetch_and_parse_listing(self, tags: list[str], pid: int) -> ListingResult:
        if self.definition.api_supported:
            return self._fetch_dapi_listing(tags, pid)
        url = self.definition.build_listing_url(tags, pid)
        body = self._get(url, LISTING_TIMEOUT)
        parser = ListingParser(self.definition)
        try:
            parser.feed(body.decode("utf-8", "replace"))
            parser.finish()
        except Exception as exc:
            raise SourceError("The site sent a page that Veil cannot read.") from exc
        with self._lock:
            if parser.page_size_hint and parser.page_size_hint > 0:
                self._page_size = parser.page_size_hint
        result = (
            [item.as_dict() for item in parser.items],
            parser.last_pid,
            parser.empty_markers,
            parser.last_pid_explicit,
        )
        if result[0] and not self._validate_listing_result(result):
            raise SourceError("The site sent a page that Veil cannot read.")
        return result

    def fetch_listing(self, tags: list[str], pid: int) -> ListingResult:
        normalized_tags = self._normalize_tag_list(tags)
        normalized_pid = max(0, int(pid))
        key = self._canonical_listing_key(normalized_tags, normalized_pid)
        cached = self._cache_get(key)
        if cached is not None:
            return cached
        with self._lock:
            if self._closed:
                raise SourceError("This source was changed or removed. Search again.")
            cached = self._cache_get(key)
            if cached is not None:
                return cached
            pending = self._pending_listings.get(key)
            if pending is None:
                pending = _PendingListing()
                self._pending_listings[key] = pending
                owner = True
            else:
                owner = False
        if not owner:
            try:
                return self._clone_result(pending.wait())
            except SourceError:
                raise
            except Exception as exc:
                raise SourceError("The site could not be read.") from exc
        try:
            result = self._fetch_and_parse_listing(normalized_tags, normalized_pid)
            if result[0] and not self._validate_listing_result(result):
                raise SourceError("The site sent a page that Veil cannot read.")
            self._cache_put(key, result)
            pending.resolve(self._clone_result(result))
            return self._clone_result(result)
        except BaseException as exc:
            error_value = exc if isinstance(exc, SourceError) else SourceError("The site could not be read.")
            pending.reject(error_value)
            raise error_value from exc
        finally:
            with self._lock:
                if self._pending_listings.get(key) is pending:
                    self._pending_listings.pop(key, None)

    def is_busy(self) -> bool:
        return self._active_outbound.is_set()

    def open_media(self, url: str, *, thumbnail: bool = False, byte_range: str = "") -> OutboundResponse:
        """Open a picture or video of this source for streaming."""
        allowed = self.definition.is_allowed_thumbnail if thumbnail else self.definition.is_allowed_media
        if not allowed(url):
            raise SourceError("This file does not belong to the source.")
        headers = {
            "User-Agent": USER_AGENT,
            "Accept": "image/avif,image/webp,image/*,video/*;q=0.8,*/*;q=0.5",
            "Accept-Encoding": "identity",
            "Referer": self.definition.origin_referer_url,
        }
        if byte_range:
            headers["Range"] = byte_range
        try:
            response = self.outbound.open(
                url,
                headers=headers,
                allow=allowed,
                max_bytes=MAX_MEDIA_BYTES,
                idle_timeout=20.0,
                total_timeout=3600.0,
            )
        except OutboundError as exc:
            raise SourceError(str(exc)) from exc
        problem = ""
        if response.status not in ({200, 206, 416} if byte_range else {200}):
            problem = f"The site refused the file (status {response.status})."
        elif (response.headers.get("Content-Encoding") or "identity").strip().lower() != "identity":
            problem = "The site sent the file in a form that Veil cannot show."
        elif response.status != 416 and safe_media_type(response.media_type, response.url) is None:
            problem = "The site did not send a supported picture or video."
        if problem:
            response.close()
            raise SourceError(problem)
        return response

    def open_download(self, url: str) -> OutboundResponse:
        """Like open_media, but at most about five new downloads per second."""
        with self._download_lock:
            wait = 0.18 - (time.monotonic() - self._last_download_request)
            if wait > 0:
                time.sleep(wait)
            self._last_download_request = time.monotonic()
        return self.open_media(url)
