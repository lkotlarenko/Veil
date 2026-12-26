# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Reads the feeds of podcasts. A feed comes from a stranger, so everything in it becomes plain, short text."""

from __future__ import annotations

import html
import json
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin, urlsplit
from xml.etree.ElementTree import Element

from veil.core.xml import BadXml, read_xml

MAX_EPISODES = 3000
MAX_TITLE, MAX_ABOUT, MAX_ADDRESS = 300, 8000, 2000
MAX_CHAPTERS = 500
_ATOM = "{http://www.w3.org/2005/Atom}"
_ITUNES = "{http://www.itunes.com/dtds/podcast-1.0.dtd}"
_PODCAST = "{https://podcastindex.org/namespace/1.0}"
_CHAPTERS = "{http://podlove.org/simple-chapters}"
_CONTENT = "{http://purl.org/rss/1.0/modules/content/}encoded"
_BREAK = re.compile(r"(?i)<\s*(?:br|/p|/li|/h\d|/div)\b[^>]*>")
_TAG = re.compile(r"<[^<>]{0,2000}>")
_HIDDEN = re.compile(r"(?is)<(script|style)\b.{0,100000}?</\1\s*>")


class BadFeed(ValueError):
    """There is no podcast in this answer."""


@dataclass(frozen=True)
class Episode:
    guid: str
    title: str
    about: str
    link: str
    address: str
    mime: str
    size: int
    seconds: float
    published: float
    chapters: str = ""  # A list as JSON, or the address of one.


@dataclass(frozen=True)
class Show:
    title: str
    author: str
    about: str
    link: str
    picture: str
    episodes: list[Episode] = field(default_factory=list)


def plain_text(value: str, most: int) -> str:
    """Text without any tags. Paragraphs stay."""
    text = _TAG.sub("", _BREAK.sub("\n", _HIDDEN.sub("", value[: most * 8])))
    lines = (" ".join(line.split()) for line in html.unescape(text).splitlines())
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()[:most]


def web_address(value: str | None, base: str) -> str:
    """A complete address that begins with https://, or nothing."""
    try:
        address = urljoin(base, (value or "").strip())
        parts = urlsplit(address)
    except ValueError:
        return ""
    if parts.scheme == "http":  # Nearly all of these can be reached securely, too.
        address, parts = f"https{address[4:]}", urlsplit(f"https{address[4:]}")
    ok = parts.scheme == "https" and parts.hostname and len(address) <= MAX_ADDRESS and not re.search(r"[\s\x00-\x1f]", address)  # fmt: skip
    return address if ok else ""


def seconds_of(value: str) -> float:
    """Read "1:02:03", "62:03" or "3723"."""
    parts = value.strip().split(":")
    if not 1 <= len(parts) <= 3 or not all(re.fullmatch(r"\d{1,7}(\.\d{1,3})?", part) for part in parts):
        return 0
    total = 0.0
    for part in parts:
        total = total * 60 + float(part)
    return min(total, 10**6)


def _moment(value: str) -> float:
    """Read a date in one of the two ways that feeds write it."""
    for read in (parsedate_to_datetime, datetime.fromisoformat):
        try:
            found = read(value.strip())
            found = found if found.tzinfo else found.replace(tzinfo=UTC)
            return max(0.0, min(found.timestamp(), 4 * 10**9))
        except (ValueError, TypeError, OverflowError, IndexError):
            continue
    return 0


def _text(part: Element, *names: str) -> str:
    return next((found.text for name in names if (found := part.find(name)) is not None and found.text), "")


def _chapters(item: Element, base: str) -> str:
    inside = item.find(f"{_CHAPTERS}chapters")
    if inside is not None:
        found = [
            {"at": seconds_of(one.get("start", "")), "title": plain_text(one.get("title", ""), MAX_TITLE)}
            for one in list(inside.iter(f"{_CHAPTERS}chapter"))[:MAX_CHAPTERS]
        ]
        return json.dumps(sorted(found, key=lambda one: float(one["at"]))) if found else ""
    outside = item.find(f"{_PODCAST}chapters")
    return web_address(outside.get("url"), base) if outside is not None else ""


def _files(item: Element, base: str) -> Iterator[tuple[str, str, int]]:
    for one in (*item.findall("enclosure"), *(link for link in item.findall(f"{_ATOM}link") if link.get("rel") == "enclosure")):  # fmt: skip
        address = web_address(one.get("url") or one.get("href"), base)
        size = one.get("length", "")
        if address:
            yield address, (one.get("type") or "").strip().lower()[:100], int(size) if size.isascii() and size.isdigit() and len(size) < 13 else 0  # fmt: skip


def _episode(item: Element, base: str) -> Episode | None:
    files = list(_files(item, base))
    # Some feeds also have articles or pictures. Without sound there is nothing to hear.
    file = next((one for one in files if one[1].startswith(("audio/", "video/mp4"))), None) or next((one for one in files if not one[1]), None)  # fmt: skip
    if file is None:
        return None
    title = plain_text(_text(item, "title", f"{_ATOM}title"), MAX_TITLE)
    about = _text(item, _CONTENT, "description", f"{_ITUNES}summary", f"{_ATOM}content", f"{_ATOM}summary")
    link = _text(item, "link")
    return Episode(
        guid=(_text(item, "guid", f"{_ATOM}id").strip() or file[0])[:MAX_ADDRESS], title=title or "…", about=plain_text(about, MAX_ABOUT),
        link=web_address(link, base) if link else "", address=file[0], mime=file[1], size=file[2],
        seconds=seconds_of(_text(item, f"{_ITUNES}duration")),
        published=_moment(_text(item, "pubDate", f"{_ATOM}published", f"{_ATOM}updated")), chapters=_chapters(item, base),
    )  # fmt: skip


def read_show(data: bytes, base: str) -> Show:
    """Return what a feed says. ``base`` is its address."""
    try:
        root = read_xml(data)
    except BadXml as exc:
        raise BadFeed from exc
    channel = root.find("channel") if root.tag == "rss" else root if root.tag == f"{_ATOM}feed" else None
    if channel is None:
        raise BadFeed
    picture = channel.find(f"{_ITUNES}image")
    address = picture.get("href") if picture is not None else _text(channel, "image/url", f"{_ATOM}logo", f"{_ATOM}icon")  # fmt: skip
    episodes: dict[str, Episode] = {}
    for item in (*channel.findall("item"), *channel.findall(f"{_ATOM}entry")):
        if len(episodes) >= MAX_EPISODES:
            break
        if (one := _episode(item, base)) is not None:
            episodes.setdefault(one.guid, one)
    title = plain_text(_text(channel, "title", f"{_ATOM}title"), MAX_TITLE)
    if not episodes and not title:
        raise BadFeed
    link = _text(channel, "link")
    return Show(
        title=title or (urlsplit(base).hostname or ""), author=plain_text(_text(channel, f"{_ITUNES}author", f"{_ATOM}author/{_ATOM}name"), MAX_TITLE),
        about=plain_text(_text(channel, "description", f"{_ITUNES}summary", f"{_ATOM}subtitle"), MAX_ABOUT),
        link=web_address(link, base) if link else "", picture=web_address(address, base) if address else "", episodes=list(episodes.values()),
    )  # fmt: skip


def read_chapters(data: bytes) -> list[dict[str, object]]:
    """Read chapters from a file of their own, as podcasts of today have them."""
    try:
        listed = json.loads(data)["chapters"]
    except (ValueError, KeyError, TypeError, RecursionError):
        return []
    found = [
        {"at": float(one["startTime"]), "title": plain_text(one["title"], MAX_TITLE)}
        for one in (listed if isinstance(listed, list) else [])[:MAX_CHAPTERS]
        if isinstance(one, dict) and type(one.get("startTime")) in {int, float} and 0 <= one["startTime"] < 10**6
        and isinstance(one.get("title"), str) and one.get("toc") is not False
    ]  # fmt: skip
    return sorted(found, key=lambda one: float(str(one["at"])))
