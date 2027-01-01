# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Sites with the common post interface ("page=dapi"), which answers in XML or JSON."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from typing import Any
from urllib import parse

from veil.addons.booru.adapters.base import Adapter, Page, Post, rating_from
from veil.addons.booru.definition import SourceDefinition, SourceError, normalize_url, tags_from_title
from veil.addons.booru.polite import NeedsKey
from veil.core.media_types import type_for_name
from veil.core.xml import BadXml, read_xml

_ABOUT_ACCESS = re.compile(r"auth|api.?key|log.?in|credential|access denied", re.IGNORECASE)


class DapiAdapter(Adapter):
    accept = "application/xml,text/xml;q=0.9,application/json;q=0.8,*/*;q=0.7"

    def address(self, tags: list[str], offset: int, credentials: tuple[str, str] | None = None) -> str:
        # Result pages use "all" for everything. Here it would be a tag that hardly any post has.
        wanted = [] if [tag.casefold() for tag in tags] == ["all"] else tags
        values = {"page": "dapi", "s": "post", "q": "index", "limit": self.page_size,
                  "pid": max(0, offset) // self.page_size, "tags": " ".join(wanted)}  # fmt: skip
        if self.source.api_requires_key:
            values["json"] = 1
        if credentials and not self.source.key_way:
            user, key = credentials
            values["user_id" if user.isdigit() else "login"] = user
            values["api_key"] = key
        path = parse.urlsplit(self.source.source_url).path or "/index.php"
        return parse.urlunsplit(("https", self.source.api_host, path, parse.urlencode(values), ""))

    def read(self, body: bytes) -> Page:
        posts, count = DapiParser(self.source).parse(body) if body.strip() else ([], None)
        if not posts:
            return Page(empty=True)
        last = (count - 1) // self.page_size * self.page_size if count and count > 0 else None
        return Page([post.as_dict() for post in posts], last, exact=last is not None, step=self.page_size)


def records(body: bytes) -> tuple[list[dict[str, str]], int | None]:
    """Return the posts as the site wrote them, and how many there are. Sites answer in JSON or in XML."""

    def number(value: object) -> int | None:
        try:
            return int(str(value))
        except ValueError:
            return None

    def plain(record: Mapping[Any, Any]) -> dict[str, str]:
        return {str(name).lower(): str(value or "") for name, value in record.items()}

    decoded = body.decode("utf-8", "replace")
    try:
        raw = json.loads(decoded)
    except (json.JSONDecodeError, RecursionError):
        try:
            root = read_xml(decoded.encode(), "utf-8")
        except BadXml as exc:
            raise SourceError("The site sent an answer that Veil cannot read.") from exc
        if root.tag.lower().split("}")[-1] != "posts":
            said = " ".join([root.text or "", *map(str, root.attrib.values())])
            if _ABOUT_ACCESS.search(said):
                raise NeedsKey("This site asks for a user ID and an API key.") from None
            raise SourceError("The site sent an unexpected answer.") from None
        nodes = [node for node in root if node.tag.lower().split("}")[-1] == "post"]
        return [plain(node.attrib) for node in nodes], number(root.attrib.get("count"))
    found: Any = raw
    if isinstance(raw, dict):
        found = raw.get("posts", raw.get("post"))
        if found is None and (raw.get("success") in {False, "false"} or "error" in raw or "message" in raw):
            found = str(raw.get("message") or raw.get("error") or raw.get("reason") or "error")
    if isinstance(found, str):  # Not posts, but a sentence, and with the status of a good answer.
        if _ABOUT_ACCESS.search(found):
            raise NeedsKey("This site asks for a user ID and an API key.")
        raise SourceError("The site sent an unexpected answer.")
    if isinstance(found, dict):
        found = [found]
    posts = [
        plain(record) for record in (found if isinstance(found, list) else []) if isinstance(record, dict)
    ]
    return posts, number(raw.get("count")) if isinstance(raw, dict) else None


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
        posts, self.count = records(body)
        for post in posts:
            self._append_post(post)
        return self.items, self.count
