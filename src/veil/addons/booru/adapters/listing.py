# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Sites without an interface for programs: Veil reads their result pages (HTML)."""

from __future__ import annotations

import html
import re
from html.parser import HTMLParser
from itertools import pairwise
from math import gcd
from urllib import parse

from veil.addons.booru.adapters.base import Adapter, Page, Post, rating_from
from veil.addons.booru.definition import SourceDefinition, SourceError, dedupe, normalize_url, tags_from_title
from veil.core.media_types import type_for_name


class ListingAdapter(Adapter):
    accept = "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"

    def address(self, tags: list[str], offset: int, credentials: tuple[str, str] | None = None) -> str:
        """Replace only the usual fields of the query, and keep what else the address of the source has."""
        parts = parse.urlsplit(self.source.source_url)
        values = parse.parse_qs(parts.query, keep_blank_values=True)
        values["page"] = ["post"]
        values["s"] = ["list"]
        values["tags"] = [" ".join(tags) if tags else "all"]
        values.pop("pid", None)
        if offset > 0:
            values["pid"] = [str(offset)]
        return parse.urlunsplit(parts._replace(query=parse.urlencode(values, doseq=True), fragment=""))

    def read(self, body: bytes) -> Page:
        parser = ListingParser(self.source)
        try:
            parser.feed(body.decode("utf-8", "replace"))
            parser.finish()
        except Exception as exc:
            raise SourceError("The site sent a page that Veil cannot read.") from exc
        return Page(
            posts=[item.as_dict() for item in parser.items],
            last=parser.last_pid,  # Themes show old or incomplete links, so this is never certain.
            empty=parser.empty_markers,
            step=parser.page_size_hint,
        )


class ListingParser(HTMLParser):
    """Finds posts in ``span.thumb > a > img``, and links to other pages."""

    def __init__(self, source: SourceDefinition) -> None:
        super().__init__(convert_charrefs=True)
        self.source = source
        self.items: list[Post] = []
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
        rating = re.search(r"\brating\s*:\s*(?P<name>\w+)", title, re.IGNORECASE)
        mime = type_for_name(parse.urlsplit(candidates[0]).path)
        self.items.append(
            Post(
                post_id=post_id,
                post_url=post_url,
                thumb_url=thumb_url,
                url=candidates[0],
                tags=dedupe(tags),
                source=self.source.id,
                url_candidates=candidates,
                mime=mime,
                rating=rating_from(rating["name"]) if rating else "",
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
            stride = 0
            for left, right in pairwise(positives):
                delta = right - left
                if delta > 0:
                    stride = gcd(stride, delta)
            if stride > 0:
                self.page_size_hint = stride
        if self.last_pid is None:
            self.last_pid = max(positives) if positives else (0 if self.items else None)
