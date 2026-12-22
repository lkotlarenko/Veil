# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Reads result pages (HTML) and post lists (XML or JSON) of booru-style sites."""

from __future__ import annotations

import html
import json
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from html.parser import HTMLParser
from itertools import pairwise
from pathlib import PurePosixPath
from typing import Any
from urllib import parse

from veil.addons.booru.definition import SourceDefinition, SourceError, dedupe, normalize_url, tags_from_title
from veil.core.media_types import type_for_name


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
        ext = PurePosixPath(parse.urlsplit(url).path).suffix.lower()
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
            raise SourceError("The site sent an answer that is not safe to read.")
        try:
            root = ET.fromstring(decoded)  # noqa: S314 - DTDs and entities are refused above
        except ET.ParseError as exc:
            raise SourceError("The site sent an answer that Veil cannot read.") from exc
        if root.tag.lower().split("}")[-1] != "posts":
            raise SourceError("The site sent an unexpected answer.")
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
