#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Generic, dependency-free HTML listing clients for Veil Media sources.

The remote-source layer is deliberately data-driven. Each compatible source is
identified by a small definition in the root ``sources.json`` describing its
listing URL, original-media base path, and any source credentials required by
the configured transport. The shared adapter derives common booru conventions
from that configuration.

Only parsed metadata is cached. Raw HTML is kept for the lifetime of one fetch.
"""

from __future__ import annotations

import hashlib
import html
import json
import logging
import os
import re
import threading
import time
import xml.etree.ElementTree as ET
from collections import OrderedDict
from collections.abc import Iterable
from dataclasses import dataclass, field
from html.parser import HTMLParser
from itertools import pairwise
from pathlib import Path
from typing import Any
from urllib import parse

from veil_media.config import load_source_config
from veil_media.media_types import safe_media_type, type_for_name
from veil_media.security.outbound import OutboundClient, OutboundError, OutboundResponse

log = logging.getLogger("veil")

LISTING_PAGE_SIZE = 20
MAX_PAGE_BYTES = 8 * 1024 * 1024
MAX_MEDIA_BYTES = 2 * 1024 * 1024 * 1024
LISTING_TIMEOUT = 8.0
USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64; rv:155.0) Gecko/20100101 Firefox/155.0"
LISTING_CACHE_TTL = 600.0
LISTING_CACHE_MAX = 128
LISTING_CACHE_SWEEP_INTERVAL = 300.0
DAPI_PAGE_SIZE = 20
# Sources that need an API key are asked at most about once per second.
KEYED_API_MIN_INTERVAL = 1.05


def normalize_url(value: str, base_scheme: str = "https:") -> str:
    """Normalize an HTML URL value without silently changing its host."""
    value = html.unescape(str(value or "")).replace("\\/", "/").strip()
    if value.startswith("//"):
        value = base_scheme + value
    return value.rstrip("\"'<> )]")


def normalize_tag(value: str) -> str:
    """Normalize one search/content tag."""
    value = html.unescape(str(value or "")).strip().lower()
    value = value.replace("-", "_").replace(" ", "_")
    value = re.sub(r"_+", "_", value)
    if not value or len(value) > 128 or any(c in value for c in "<>\"'"):
        return ""
    return value


def normalize_search_tags(raw: str) -> list[str]:
    """Split and normalize search tags while preserving first-seen order."""
    values = re.split(r"[,;\n]+", str(raw or ""))
    out: list[str] = []
    seen: set[str] = set()
    for value in values:
        tag = normalize_tag(value)
        if tag and tag not in seen:
            seen.add(tag)
            out.append(tag)
    return out


def dedupe(values: Iterable[str]) -> list[str]:
    """Return non-empty values in first-seen order without duplicates."""
    out: list[str] = []
    seen: set[str] = set()
    for value in values:
        if value and value not in seen:
            seen.add(value)
            out.append(value)
    return out


def tags_from_title(title: str) -> list[str]:
    """Extract normalized tags from a booru preview title/alt field."""
    title = html.unescape(str(title or "")).strip()
    if not title:
        return []
    title = re.split(r"\s+score\s*:", title, maxsplit=1, flags=re.IGNORECASE)[0]
    title = re.split(r"\s+rating\s*:", title, maxsplit=1, flags=re.IGNORECASE)[0]
    return dedupe(normalize_tag(part) for part in title.split())


def host_matches_source(host: str, source_host: str) -> bool:
    """Return whether a media/CDN host is plausibly owned by the configured source."""
    host = host.casefold().rstrip(".")
    source_host = source_host.casefold().rstrip(".")
    if not host or not source_host:
        return False
    if host == source_host or host.endswith("." + source_host):
        return True
    # Classic booru.org installs commonly use sibling CDN hosts such as
    # img.booru.org / thumbs.booru.org for a source at foo.booru.org.
    return source_host.endswith(".booru.org") and (host == "booru.org" or host.endswith(".booru.org"))


@dataclass(frozen=True, slots=True)
class SourceDefinition:
    """Small, validated configuration for one remote Veil source.

    The public configuration intentionally stays tiny: an ``alias`` for UI,
    a ``source_url`` listing entry point, and a ``source_img_path`` base URL for
    original media. Booru-style thumbnail/post conventions are derived by the
    shared adapter instead of being duplicated per source.
    """

    id: str
    alias: str
    source_url: str
    source_img_path: str
    user_id: str = ""
    api_key: str = ""
    enabled: bool = True
    api: str = ""
    api_host: str = ""
    api_requires_key: bool = False
    _thumb_regex: re.Pattern[str] = field(init=False, repr=False, compare=False)
    _source_parts: parse.SplitResult = field(init=False, repr=False, compare=False)
    _image_parts: parse.SplitResult = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,31}", self.id):
            raise ValueError(f"Invalid source id: {self.id!r}")
        if not self.alias.strip():
            raise ValueError(f"Source {self.id!r} has no alias")
        source_parts = parse.urlsplit(self.source_url)
        image_parts = parse.urlsplit(self.source_img_path)
        for field_name, parts in (("source_url", source_parts), ("source_img_path", image_parts)):
            if parts.scheme != "https" or not parts.netloc:
                raise ValueError(f"{field_name} must be an HTTPS URL")
        if not source_parts.path:
            raise ValueError(f"source_url for {self.id!r} must point to a listing page")
        if not image_parts.path or image_parts.path == "/":
            raise ValueError(f"source_img_path for {self.id!r} must point to an image directory")
        if not image_parts.path.endswith("/"):
            image_parts = image_parts._replace(path=image_parts.path + "/")
        if self.api not in {"", "dapi"}:
            raise ValueError(f"api for {self.id!r} must be empty or 'dapi'")
        object.__setattr__(self, "_source_parts", source_parts)
        object.__setattr__(self, "_image_parts", image_parts)
        if self.api:
            domain = self._source_domain
            api_host = self.api_host.strip().casefold().rstrip(".")
            if not api_host:
                api_host = f"api.{domain}" if self.api_requires_key else (source_parts.hostname or "")
            if api_host != domain and not api_host.endswith("." + domain):
                raise ValueError(f"api_host for {self.id!r} must belong to the source domain")
            object.__setattr__(self, "api_host", api_host)
        object.__setattr__(
            self,
            "_thumb_regex",
            re.compile(
                r"(?:^|/)thumbnails/+?(?P<bucket>[^/]+)/thumbnail_(?P<stem>[^/?#]+)\.(?P<thumb_ext>[^/?#]+)$",
                re.IGNORECASE,
            ),
        )

    @classmethod
    def from_dict(cls, source_id: str, raw: dict[str, Any]) -> SourceDefinition:
        if not isinstance(raw, dict):
            raise ValueError("Source definition must be an object")
        # Credential fields mark a source whose post API needs a key. Entries
        # written before the "api" field existed are recognised the same way.
        requires_key = "user_id" in raw or "api_key" in raw
        return cls(
            id=str(source_id).strip().lower(),
            alias=str(raw.get("alias", "")).strip(),
            source_url=str(raw.get("source_url", "")).strip(),
            source_img_path=str(raw.get("source_img_path", "")).strip(),
            user_id=str(raw.get("user_id", "")).strip(),
            api_key=str(raw.get("api_key", "")).strip(),
            enabled=bool(raw.get("enabled", True)),
            api=str(raw.get("api", "dapi" if requires_key else "")).strip().lower(),
            api_host=str(raw.get("api_host", "")).strip(),
            api_requires_key=requires_key,
        )

    @property
    def page_size(self) -> int:
        """Return the conservative default listing stride for legacy callers."""
        return LISTING_PAGE_SIZE

    @property
    def name(self) -> str:
        """Return the user-facing alias for compatibility with older callers."""
        return self.alias

    @property
    def aliases(self) -> tuple[str, ...]:
        """Return automatically derived source tokens for discovery."""
        hostname = self._source_parts.hostname or ""
        values = {self.id, self.alias.casefold(), hostname.casefold()}
        if hostname.startswith("www."):
            values.add(hostname[4:])
        return tuple(sorted(x for x in values if x))

    @property
    def media_host(self) -> str:
        """Return the hostname that serves original media."""
        return self._image_parts.hostname or ""

    @property
    def referer_url(self) -> str:
        """Return the source listing URL used as the browser-like request referer."""
        return self.source_url

    @property
    def origin_referer_url(self) -> str:
        """Return the source origin used for CDN/download requests."""
        return parse.urlunsplit((self._source_parts.scheme, self._source_parts.netloc, "/", "", ""))

    @property
    def origin_url(self) -> str:
        """Return the source origin used to resolve relative links in listing HTML."""
        return parse.urlunsplit((self._source_parts.scheme, self._source_parts.netloc, "", "", ""))

    @property
    def source_root_url(self) -> str:
        """Return the source origin plus the listing page path."""
        return parse.urlunsplit(
            (self._source_parts.scheme, self._source_parts.netloc, self._source_parts.path, "", "")
        )

    def matches_name(self, value: str) -> bool:
        """Return whether an input token refers to this source."""
        token = str(value or "").strip().casefold()
        return token in {x.casefold() for x in self.aliases}

    def public_dict(self, *, enabled: bool | None = None) -> dict[str, Any]:
        """Return frontend-safe metadata while keeping configuration internals private."""
        return {
            "id": self.id,
            "alias": self.alias,
            "name": self.alias,
            "aliases": list(self.aliases),
            "source_url": self.source_url,
            "enabled": self.enabled if enabled is None else bool(enabled),
        }

    @property
    def api_supported(self) -> bool:
        """Return whether this source is configured to use the standard post API."""
        return self.api == "dapi"

    def build_api_url(self, tags: list[str], page: int, limit: int = DAPI_PAGE_SIZE) -> str:
        """Build a standard Danbooru-style DAPI post-list URL.

        The human-facing listing UI uses ``all`` as a convenient sentinel for
        an unrestricted search. The DAPI does not: a literal ``all`` is treated
        as a real tag and can produce an empty or unexpectedly tiny result set.
        Therefore the shared API adapter translates the sentinel to an empty
        tag query while preserving every other user-supplied tag unchanged.
        """
        if not self.api_supported:
            raise ValueError(f"Source {self.id!r} does not expose a supported DAPI")
        normalized_tags = [str(tag).strip() for tag in tags if str(tag).strip()]
        if len(normalized_tags) == 1 and normalized_tags[0].casefold() == "all":
            normalized_tags = []
        query_values = {
            "page": "dapi",
            "s": "post",
            "q": "index",
            "limit": max(1, min(1000, int(limit))),
            "pid": max(0, int(page)),
            "tags": " ".join(normalized_tags),
        }
        if self.api_requires_key:
            query_values["json"] = "1"
        query = parse.urlencode(query_values)
        return parse.urlunsplit(
            (self._source_parts.scheme, self.api_host, self._source_parts.path or "/index.php", query, "")
        )

    def build_dapi_page(self, tags: list[str], offset: int, limit: int = DAPI_PAGE_SIZE) -> str:
        """Build a DAPI URL using the viewer's offset semantics."""
        page_size = max(1, int(limit))
        return self.build_api_url(tags, max(0, int(offset)) // page_size, page_size)

    def build_listing_url(self, tags: list[str], pid: int) -> str:
        """Build a listing URL by replacing only the standard booru query fields."""
        values = parse.parse_qs(self._source_parts.query, keep_blank_values=True)
        values["page"] = ["post"]
        values["s"] = ["list"]
        values["tags"] = [" ".join(tags) if tags else "all"]
        values.pop("pid", None)
        normalized_pid = max(0, int(pid))
        if normalized_pid:
            values["pid"] = [str(normalized_pid)]
        query = parse.urlencode(values, doseq=True)
        return parse.urlunsplit(
            (self._source_parts.scheme, self._source_parts.netloc, self._source_parts.path, query, "")
        )

    def post_url(self, post_id: str) -> str:
        """Build the canonical post URL from the numeric id and source listing path."""
        if not str(post_id).isdigit():
            raise ValueError("Invalid post id")
        query = parse.urlencode({"page": "post", "s": "view", "id": str(post_id)})
        return parse.urlunsplit(
            (self._source_parts.scheme, self._source_parts.netloc, self._source_parts.path, query, "")
        )

    @staticmethod
    def _clean_segment(value: str) -> str:
        """Reject path traversal and malformed path pieces from scraped URLs."""
        if not value or value in {".", ".."} or any(part in value for part in ("/", "\\")):
            return ""
        return value

    def media_urls_from_thumb(self, thumb_url: str) -> list[str]:
        """Resolve a booru thumbnail URL into original-media candidates."""
        value = normalize_url(thumb_url)
        try:
            parsed = parse.urlsplit(value)
        except ValueError:
            return []
        if parsed.scheme != "https":
            return []
        match = self._thumb_regex.search(parsed.path)
        if not match:
            return []
        bucket = self._clean_segment(match.group("bucket"))
        stem = self._clean_segment(match.group("stem"))
        thumb_ext = self._clean_segment(match.group("thumb_ext")).lower()
        if not bucket or not stem or not thumb_ext:
            return []

        extensions = [thumb_ext, "png", "jpg", "jpeg", "webp", "gif", "avif", "webm", "mp4", "m4v", "mov"]
        base_path = self._image_parts.path.rstrip("/")
        candidates: list[str] = []
        for ext in dedupe(extensions):
            path = f"{base_path}/{bucket}/{stem}.{ext}"
            candidate = parse.urlunsplit(("https", self.media_host, path, "", ""))
            if self.is_allowed_media(candidate):
                candidates.append(candidate)
        return candidates

    @property
    def _source_domain(self) -> str:
        """Return the registrable hostname suffix used to trust source-owned CDN subdomains."""
        hostname = (self._source_parts.hostname or "").casefold().rstrip(".")
        return hostname[4:] if hostname.startswith("www.") else hostname

    def trusts_host(self, host: str) -> bool:
        """Return whether a host is the source itself, its subdomain or its image host."""
        domain = self._source_domain
        return bool(host) and (
            host in {self.media_host.casefold().rstrip("."), domain}
            or bool(domain and host.endswith("." + domain))
        )

    @property
    def api_host_name(self) -> str:
        return (parse.urlsplit(self.build_api_url([], 0)).hostname or "") if self.api_supported else ""

    def is_allowed_thumbnail(self, value: str) -> bool:
        """Return whether a thumbnail URL belongs to this source."""
        try:
            host = (parse.urlsplit(value).hostname or "").casefold().rstrip(".")
        except ValueError:
            return False
        own_host = (self._source_parts.hostname or "").casefold()
        return (self.trusts_host(host) or host_matches_source(host, own_host)) and self.thumb_is_allowed(
            value
        )

    def is_allowed_media(self, value: str) -> bool:
        """Return whether a media URL belongs to the source image path or a source-owned CDN host."""
        try:
            parsed = parse.urlsplit(str(value or ""))
        except ValueError:
            return False
        host = (parsed.hostname or "").casefold().rstrip(".")
        if parsed.scheme != "https" or not self.trusts_host(host):
            return False
        base_path = self._image_parts.path.rstrip("/")
        normalized_path = re.sub(r"/+", "/", parsed.path)
        normalized_base = re.sub(r"/+", "/", base_path)
        if not normalized_path.startswith(normalized_base + "/"):
            return False
        tail = normalized_path[len(normalized_base) + 1 :]
        parts = tail.split("/")
        return len(parts) == 2 and all(parts) and all(part not in {".", ".."} for part in parts)

    def thumb_is_allowed(self, value: str) -> bool:
        """Return whether a scraped thumbnail has the generic booru thumbnail shape."""
        try:
            parsed = parse.urlsplit(normalize_url(value))
        except ValueError:
            return False
        return parsed.scheme == "https" and bool(self._thumb_regex.search(parsed.path))


def load_source_definitions(path: Path) -> dict[str, SourceDefinition]:
    """Load and validate every remote source. Having no remote source is valid."""
    raw = load_source_config(path)
    definitions: dict[str, SourceDefinition] = {}
    tokens: set[str] = set()
    for source_id, entry in raw.items():
        source_id = str(source_id).strip().lower()
        if source_id == "local":
            continue
        definition = SourceDefinition.from_dict(source_id, entry)
        if definition.id in definitions:
            raise ValueError(f"Duplicate source id: {definition.id}")
        if not definition.enabled:
            continue
        for token in definition.aliases:
            if token in tokens:
                raise ValueError(f"Duplicate source alias: {token}")
        tokens.update(definition.aliases)
        definitions[definition.id] = definition
    return definitions


def listing_page_pids(last_pid: int | None, page_size: int = LISTING_PAGE_SIZE) -> list[int]:
    """Return valid page offsets from zero through the observed final page."""
    if last_pid is None:
        return [0]
    step = max(1, int(page_size))
    return list(range(0, max(0, int(last_pid)) + 1, step))


# (items, last page offset, page said it was empty, last page offset is exact)
ListingResult = tuple[list[dict[str, Any]], int | None, bool, bool]


@dataclass(slots=True)
class ListingItem:
    """Normalized media metadata shared by all remote source adapters."""

    post_id: str
    post_url: str
    thumb_url: str
    url: str
    tags: list[str]
    source: str
    url_candidates: list[str]
    mime: str | None = None
    file_size: int | None = None
    width: int | None = None
    height: int | None = None

    def as_dict(self) -> dict[str, Any]:
        """Serialize the normalized item for the JSON API."""
        payload: dict[str, Any] = {
            "id": self.post_id,
            "post_url": self.post_url,
            "thumb_url": self.thumb_url,
            "url": self.url,
            "tags": list(self.tags),
            "source": self.source,
        }
        if self.url_candidates and len(self.url_candidates) > 1:
            payload["url_candidates"] = list(self.url_candidates)
        if self.mime:
            payload["mime"] = self.mime
        if self.file_size is not None and self.file_size >= 0:
            payload["file_size"] = self.file_size
        if self.width is not None and self.width > 0:
            payload["width"] = self.width
        if self.height is not None and self.height > 0:
            payload["height"] = self.height
        return payload


class ListingParser(HTMLParser):
    """Generic parser for booru-style ``span.thumb > a > img`` listing markup."""

    def __init__(self, source: SourceDefinition) -> None:
        super().__init__(convert_charrefs=True)
        self.source = source
        self.items: list[ListingItem] = []
        self.pids = {0}
        self.page_size_hint: int | None = None
        self.last_pid: int | None = None
        self.last_pid_explicit = False
        self.empty_markers = False
        self._thumb_depth = 0
        self._thumb_anchor: dict[str, str] | None = None
        self._thumb_img: dict[str, str] | None = None
        self._all_text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attrs_d = {k.lower(): (v or "") for k, v in attrs}
        href = html.unescape(attrs_d.get("href", ""))
        if "page=post" in href and "s=list" in href and "pid=" in href:
            try:
                absolute = parse.urljoin(self.source.origin_url + "/", href)
                pid = int(parse.parse_qs(parse.urlparse(absolute).query).get("pid", [""])[0])
                if pid >= 0:
                    self.pids.add(pid)
                    marker = (attrs_d.get("alt", "") + " " + attrs_d.get("title", "")).lower()
                    if "last page" in marker:
                        self.last_pid = pid
                        self.last_pid_explicit = True
            except (TypeError, ValueError):
                pass
        if tag.lower() == "span" and "thumb" in {c.lower() for c in attrs_d.get("class", "").split()}:
            if self._thumb_depth == 0:
                self._thumb_anchor = None
                self._thumb_img = None
            self._thumb_depth += 1
        if self._thumb_depth and tag.lower() == "a" and self._thumb_anchor is None:
            self._thumb_anchor = attrs_d
        if self._thumb_depth and tag.lower() == "img" and self._thumb_img is None:
            self._thumb_img = attrs_d

    def handle_endtag(self, tag: str) -> None:
        low = tag.lower()
        if low == "span" and self._thumb_depth:
            self._thumb_depth -= 1
            if self._thumb_depth == 0:
                self._finish_thumb()

    def handle_data(self, data: str) -> None:
        self._all_text.append(data)

    @staticmethod
    def _mime_for_candidate(url: str) -> str | None:
        ext = Path(parse.urlsplit(url).path).suffix.lower()
        return type_for_name("x" + ext)

    def _finish_thumb(self) -> None:
        anchor = self._thumb_anchor or {}
        img = self._thumb_img or {}
        href = html.unescape(anchor.get("href", ""))
        absolute_href = parse.urljoin(self.source.origin_url + "/", href)
        href_query = parse.parse_qs(parse.urlparse(absolute_href).query)
        if href_query.get("page", [""])[0] != "post" or href_query.get("s", [""])[0] != "view":
            return
        post_id = href_query.get("id", [""])[0]
        if not post_id.isdigit():
            anchor_id = str(anchor.get("id", ""))
            match = re.fullmatch(r"p(?P<id>\d+)", anchor_id, flags=re.IGNORECASE)
            post_id = match.group("id") if match else ""
        if not post_id.isdigit():
            return
        thumb_url = normalize_url(img.get("src", ""))
        candidates = self.source.media_urls_from_thumb(thumb_url)
        if not thumb_url or not candidates or not self.source.thumb_is_allowed(thumb_url):
            return
        post_url = self.source.post_url(post_id)
        title = img.get("title", "") or img.get("alt", "")
        tags = tags_from_title(title)
        mime = self._mime_for_candidate(candidates[0])
        self.items.append(
            ListingItem(
                post_id=post_id,
                post_url=post_url,
                thumb_url=thumb_url,
                url=candidates[0],
                tags=dedupe(tags),
                source=self.source.id,
                url_candidates=candidates,
                mime=mime,
            )
        )

    def finish(self) -> None:
        text = " ".join(self._all_text).lower()
        self.empty_markers = any(
            marker in text
            for marker in ("no posts found", "no results", "no posts", "no images found", "0 posts")
        )
        # A pagination link is an absolute page offset, not a page stride.
        # Using the smallest observed PID caused the stride to mutate as the
        # site changed which neighboring links it rendered (e.g. 20 -> 180),
        # which could make the scheduler jump from 200 to 380 and skip pages.
        # Infer the stable stride from the GCD of adjacent offsets instead.
        positives = sorted(p for p in self.pids if 0 < p <= 1_000_000)
        # A single observed PID is an absolute offset, not evidence of the page
        # stride. Never replace the stable 20-item default with values such as
        # 240 merely because a later page happens to show one navigation link.
        self.page_size_hint = None
        if len(positives) >= 2:
            from math import gcd

            stride = 0
            for left, right in pairwise(positives):
                delta = right - left
                if delta > 0:
                    stride = gcd(stride, delta)
            if stride > 0:
                self.page_size_hint = stride
        if self.last_pid is None:
            self.last_pid = max(positives) if positives else (0 if self.items else None)


class DapiParser:
    """Parse standard Booru DAPI post responses into shared listing metadata."""

    def __init__(self, source: SourceDefinition) -> None:
        self.source = source
        self.items: list[ListingItem] = []
        self.count: int | None = None

    @staticmethod
    def _value(attrs: dict[str, Any], *names: str) -> str:
        for name in names:
            value = attrs.get(name)
            if value is not None and str(value).strip():
                return str(value).strip()
        return ""

    def _append_post(self, attrs: dict[str, Any]) -> None:
        post_id = self._value(attrs, "id")
        if not post_id.isdigit():
            return
        post_url = self.source.post_url(post_id)
        thumb_url = normalize_url(self._value(attrs, "preview_url", "preview-url", "thumb_url", "thumb-url"))
        media_url = normalize_url(self._value(attrs, "file_url", "file-url", "image_url", "image-url"))
        candidates = [media_url] if media_url and self.source.is_allowed_media(media_url) else []
        if not candidates and thumb_url:
            candidates = self.source.media_urls_from_thumb(thumb_url)
        if not candidates:
            return
        if thumb_url and not self.source.thumb_is_allowed(thumb_url):
            fallback_thumb = normalize_url(self._value(attrs, "sample_url", "sample-url"))
            thumb_url = fallback_thumb if self.source.thumb_is_allowed(fallback_thumb) else ""
        tags = tags_from_title(self._value(attrs, "tags", "tag_string", "tag-string"))
        mime = self._value(attrs, "mime_type", "mime-type") or ListingParser._mime_for_candidate(
            candidates[0]
        )

        def _int(*names: str) -> int | None:
            raw = self._value(attrs, *names)
            try:
                value = int(raw)
                return value if value >= 0 else None
            except (TypeError, ValueError):
                return None

        file_size = _int("file_size", "filesize", "size")
        width = _int("width")
        height = _int("height")
        self.items.append(
            ListingItem(
                post_id,
                post_url,
                thumb_url,
                candidates[0],
                tags,
                self.source.id,
                candidates,
                mime,
                file_size,
                width,
                height,
            )
        )

    def parse(self, body: bytes) -> tuple[list[ListingItem], int | None]:
        # Prefer JSON when the endpoint returns it, but retain XML compatibility
        # because standard Booru DAPI implementations commonly default to XML.
        decoded = body.decode("utf-8", "replace")
        try:
            raw = json.loads(decoded)
        except (json.JSONDecodeError, RecursionError):
            raw = None
        if raw is not None:
            if isinstance(raw, list):
                records: Any = raw
            elif isinstance(raw, dict):
                records = raw.get("posts", raw.get("post", []))
                raw_count = raw.get("count")
                try:
                    self.count = int(raw_count) if raw_count is not None else None
                except (TypeError, ValueError):
                    self.count = None
            else:
                records = []
            if isinstance(records, dict):
                records = [records]
            if isinstance(records, list):
                for record in records:
                    if isinstance(record, dict):
                        self._append_post({str(k).lower(): str(v or "") for k, v in record.items()})
                return self.items, self.count
        # Parsed as text, so the document cannot choose an encoding that hides a DTD.
        if "<!DOCTYPE" in decoded:
            raise SourceError("Source DAPI response contains a document type, which is not allowed.")
        try:
            root = ET.fromstring(decoded)  # noqa: S314 - DTDs and entities are refused above
        except ET.ParseError as exc:
            raise SourceError(f"Source DAPI response could not be parsed: {exc}") from exc
        if root.tag.lower().split("}")[-1] != "posts":
            raise SourceError("Source DAPI returned an unexpected document.")
        try:
            raw_count = root.attrib.get("count")
            if raw_count is not None:
                self.count = int(raw_count)
        except (TypeError, ValueError):
            self.count = None
        for node in root:
            if node.tag.lower().split("}")[-1] == "post":
                self._append_post({str(k).lower(): str(v or "") for k, v in node.attrib.items()})
        return self.items, self.count


class SourceError(RuntimeError):
    """Raised for remote source and source-configuration failures."""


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
            raise SourceError("The source request ended without a result.")
        return self.result


class SourceClient:
    """Rate-limited, cached, stampede-safe client for one configured source."""

    def __init__(
        self, source: SourceDefinition, min_interval: float = 0.65, outbound: OutboundClient | None = None
    ) -> None:
        self.definition = source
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
        shutdown_error = SourceError(f"{self.source_id} source client is closed.")
        for waiter in pending:
            waiter.reject(shutdown_error)

    def evict_oldest_cache_fraction(self, fraction: float = 0.5) -> int:
        """Evict the oldest bounded listing-cache entries and return the count."""
        with self._lock:
            if not self._listing_cache or self._closed:
                return 0
            ratio = max(0.0, min(1.0, float(fraction)))
            count = max(1, int(len(self._listing_cache) * ratio))
            removed = 0
            for _ in range(min(count, len(self._listing_cache))):
                self._listing_cache.popitem(last=False)
                removed += 1
            return removed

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
                    raise SourceError(f"Source returned HTTP {response.status}.")
                body = response.read_decoded(MAX_PAGE_BYTES)
        except OutboundError as exc:
            raise SourceError(str(exc)) from exc
        finally:
            self._active_outbound.clear()
        log.debug("[%s] <- %d bytes", self.source_id, len(body))
        return body

    def _api_credentials(self) -> tuple[str, str] | None:
        """Return API credentials. VEIL_<ID>_USER_ID and VEIL_<ID>_API_KEY win over the file."""
        prefix = "VEIL_" + re.sub(r"[^A-Z0-9]", "_", self.definition.id.upper())
        user_id = self.definition.user_id.strip()
        api_key = self.definition.api_key.strip()
        env_user = os.environ.get(prefix + "_USER_ID", "").strip()
        env_key = os.environ.get(prefix + "_API_KEY", "").strip()
        if env_user:
            user_id = env_user
        if env_key:
            api_key = env_key
        if user_id.isdigit() and api_key and not api_key.lower().startswith("replace_with_your_"):
            return user_id, api_key
        return None

    def _fetch_dapi_listing(self, tags: list[str], pid: int) -> ListingResult:
        limit = DAPI_PAGE_SIZE
        url = self.definition.build_dapi_page(tags, pid, limit)
        if self.definition.api_requires_key:
            credentials = self._api_credentials()
            if credentials is None:
                raise SourceError(f"{self.definition.alias} requires user_id and api_key in sources.json.")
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
            raise SourceError("Source DAPI returned malformed metadata.")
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
            raise SourceError(f"Source listing could not be parsed: {exc}") from exc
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
            raise SourceError("Source listing returned malformed metadata.")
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
                raise SourceError(f"{self.source_id} source client is closed.")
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
                raise SourceError(str(exc)) from exc
        try:
            result = self._fetch_and_parse_listing(normalized_tags, normalized_pid)
            if result[0] and not self._validate_listing_result(result):
                raise SourceError("Source listing returned malformed metadata.")
            self._cache_put(key, result)
            pending.resolve(self._clone_result(result))
            return self._clone_result(result)
        except BaseException as exc:
            error_value = exc if isinstance(exc, SourceError) else SourceError(str(exc))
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
            raise SourceError("Media URL is not allowed for this source.")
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
            problem = f"The source returned HTTP {response.status}."
        elif (response.headers.get("Content-Encoding") or "identity").strip().lower() != "identity":
            problem = "The source sent compressed media."
        elif response.status != 416 and safe_media_type(response.media_type, response.url) is None:
            problem = "The source did not send a supported picture or video."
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


class SourceRegistry:
    """Own all configured remote clients and support safe in-process reloads."""

    def __init__(
        self,
        definitions: dict[str, SourceDefinition] | None = None,
        min_interval: float = 0.65,
        outbound: OutboundClient | None = None,
    ) -> None:
        self.outbound = outbound or OutboundClient()
        all_definitions = definitions or {}
        self._lock = threading.RLock()
        self.min_interval = float(min_interval)
        self.definitions = {
            source_id: definition for source_id, definition in all_definitions.items() if definition.enabled
        }
        self.clients = {
            source_id: SourceClient(definition, min_interval, self.outbound)
            for source_id, definition in self.definitions.items()
        }

    def client(self, source_id: str) -> SourceClient:
        with self._lock:
            try:
                return self.clients[str(source_id).lower()]
            except KeyError as exc:
                raise SourceError(f"Unknown source: {source_id}") from exc

    def public_sources(self) -> list[dict[str, Any]]:
        with self._lock:
            return [
                definition.public_dict() for definition in self.definitions.values() if definition.enabled
            ]

    def reload_from_config(self, path: Path) -> list[dict[str, Any]]:
        """Reload sources in place while preserving clients whose definition did not change."""
        new_defs = load_source_definitions(path)
        with self._lock:
            old_defs = dict(self.definitions)
            for source_id in set(self.clients) - set(new_defs):
                self.clients.pop(source_id).close()
            for source_id, definition in new_defs.items():
                old = old_defs.get(source_id)
                if old != definition:
                    old_client = self.clients.pop(source_id, None)
                    if old_client is not None:
                        old_client.close()
                    self.clients[source_id] = SourceClient(definition, self.min_interval, self.outbound)
            self.definitions.clear()
            self.definitions.update(new_defs)
            return self.public_sources()

    def evict_oldest_cache_fraction(self, fraction: float = 0.5) -> int:
        """Ask every source client to discard its oldest listing-cache half."""
        return sum(client.evict_oldest_cache_fraction(fraction) for client in self.clients.values())

    def close(self) -> None:
        for client in self.clients.values():
            client.close()
