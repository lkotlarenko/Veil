# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Sites with the common post interface ("page=dapi"), which answers in XML or JSON."""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from typing import Any
from urllib import parse

from veil.addons.booru.adapters.base import Adapter, Page, Post, rating_from
from veil.addons.booru.definition import SourceDefinition, SourceError, normalize_url, tags_from_title
from veil.core.media_types import type_for_name


class DapiAdapter(Adapter):
    accept = "application/xml,text/xml;q=0.9,application/json;q=0.8,*/*;q=0.7"

    def address(self, tags: list[str], offset: int, credentials: tuple[str, str] | None = None) -> str:
        # Result pages use "all" for everything. Here it would be a tag that hardly any post has.
        wanted = [] if [tag.casefold() for tag in tags] == ["all"] else tags
        values = {"page": "dapi", "s": "post", "q": "index", "limit": self.page_size,
                  "pid": max(0, offset) // self.page_size, "tags": " ".join(wanted)}  # fmt: skip
        if self.source.api_requires_key:
            values["json"] = 1
        if credentials:
            values["user_id"], values["api_key"] = credentials
        path = parse.urlsplit(self.source.source_url).path or "/index.php"
        return parse.urlunsplit(("https", self.source.api_host, path, parse.urlencode(values), ""))

    def read(self, body: bytes) -> Page:
        posts, count = DapiParser(self.source).parse(body) if body.strip() else ([], None)
        if not posts:
            return Page(empty=True)
        last = (count - 1) // self.page_size * self.page_size if count and count > 0 else None
        return Page([post.as_dict() for post in posts], last, exact=last is not None, step=self.page_size)


class DapiParser:
    """Parse standard Booru DAPI post responses into shared listing metadata."""

    def __init__(self, source: SourceDefinition) -> None:
        self.source = source
        self.items: list[Post] = []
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
        mime = self._value(attrs, "mime_type", "mime-type") or type_for_name(
            parse.urlsplit(candidates[0]).path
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
            Post(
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
                rating_from(self._value(attrs, "rating")),
            )
        )

    def parse(self, body: bytes) -> tuple[list[Post], int | None]:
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
