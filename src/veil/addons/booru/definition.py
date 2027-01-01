# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""One source: its addresses, and what belongs to it."""

from __future__ import annotations

import html
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any
from urllib import parse

from veil.core.errors import Problem
from veil.core.i18n import t

MAX_CANDIDATES = 12
FILE_ENDINGS = ("png", "jpg", "jpeg", "webp", "gif", "avif", "webm", "mp4", "m4v", "mov")
# Hosting services that give every board a name of its own and keep the pictures of all on others.
SHARED_HOSTS = ("booru.org",)
KEY_WAYS = ("", "basic", "bearer")  # In the address, or as one of the two usual headers.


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
    return any(
        source_host.endswith(f".{shared}") and (host == shared or host.endswith(f".{shared}"))
        for shared in SHARED_HOSTS
    )


class SourceError(Problem):
    """A site did not answer as expected."""

    status = 502
    code = "source"


class NoSuchFile(SourceError):
    """There is no picture or video at this address. It may exist with another ending."""


@dataclass(frozen=True, slots=True)
class SourceDefinition:
    """Small, validated configuration for one remote Veil source.

    The configuration stays tiny on purpose: an ``alias`` for the page, a
    ``source_url`` with a list of posts, a ``source_img_path`` with the files and
    ``api``, the kind of site. This class knows the addresses of a source and which
    of them belong to it. The package ``adapters`` knows how to search.
    """

    id: str
    alias: str
    source_url: str
    source_img_path: str
    enabled: bool = True
    api: str = ""
    api_host: str = ""
    api_requires_key: bool = False
    key_way: str = ""
    _thumb_regex: re.Pattern[str] = field(init=False, repr=False, compare=False)
    _source_parts: parse.SplitResult = field(init=False, repr=False, compare=False)
    _image_parts: parse.SplitResult = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,31}", self.id):
            raise Problem("This source has an invalid name.")
        if not self.alias.strip():
            raise Problem("This source has no name.")
        source_parts = parse.urlsplit(self.source_url)
        image_parts = parse.urlsplit(self.source_img_path)
        for parts in (source_parts, image_parts):
            if parts.scheme != "https" or not parts.netloc:
                raise Problem(t("The addresses of {name} must start with https://.", name=self.alias))
        if not source_parts.path:
            raise Problem(t("The address of {alias} does not lead to a list of posts.", alias=self.alias))
        if not image_parts.path or image_parts.path == "/":
            raise Problem(t("The picture address of {alias} does not lead to a folder.", alias=self.alias))
        if not image_parts.path.endswith("/"):
            image_parts = image_parts._replace(path=image_parts.path + "/")
        if self.api not in {"", "dapi"}:
            raise Problem(t("Veil does not know the kind of access that {alias} uses.", alias=self.alias))
        if self.key_way not in KEY_WAYS:
            raise Problem(t("Veil does not know the kind of access that {alias} uses.", alias=self.alias))
        object.__setattr__(self, "_source_parts", source_parts)
        object.__setattr__(self, "_image_parts", image_parts)
        if self.api:
            domain = self._source_domain
            api_host = self.api_host.strip().casefold().rstrip(".")
            if not api_host:
                api_host = f"api.{domain}" if self.api_requires_key else (source_parts.hostname or "")
            if api_host != domain and not api_host.endswith("." + domain):
                raise Problem(t("The access address of {alias} belongs to another site.", alias=self.alias))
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
            raise Problem("This source is damaged.")
        # Credential fields mark a source whose post API needs a key. Entries
        # written before the "api" field existed are recognised the same way.
        requires_key = "user_id" in raw or "api_key" in raw
        return cls(
            id=str(source_id).strip().lower(),
            alias=str(raw.get("alias", "")).strip(),
            source_url=str(raw.get("source_url", "")).strip(),
            source_img_path=str(raw.get("source_img_path", "")).strip(),
            enabled=bool(raw.get("enabled", True)),
            api=str(raw.get("api", "dapi" if requires_key else "")).strip().lower(),
            api_host=str(raw.get("api_host", "")).strip(),
            api_requires_key=requires_key,
        )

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

        base_path = self._image_parts.path.rstrip("/")
        candidates: list[str] = []
        for ext in dedupe([thumb_ext, *FILE_ENDINGS]):
            path = f"{base_path}/{bucket}/{stem}.{ext}"
            candidate = parse.urlunsplit(("https", self.media_host, path, "", ""))
            if self.is_allowed_media(candidate):
                candidates.append(candidate)
        return candidates

    def addresses_of(self, media_url: str) -> list[str]:
        """Return where a file may be: at this address, or beside it with another ending.

        Many sites only show a preview, which is a JPEG even if the file is a PNG or a video.
        """
        parts = parse.urlsplit(media_url)
        stem, dot, _ending = parts.path.rpartition(".")
        others = [parse.urlunsplit(parts._replace(path=f"{stem}.{ending}")) for ending in FILE_ENDINGS]
        found = dedupe([media_url, *(others if dot and "/" not in _ending else [])])
        return [url for url in found if self.is_allowed_media(url)][:MAX_CANDIDATES]

    @property
    def site_host(self) -> str:
        return (self._source_parts.hostname or "").casefold().rstrip(".")

    @property
    def site_domain(self) -> str:
        return self._source_domain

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
