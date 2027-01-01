# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Finds the files behind web pages.

Many sites are built alike, and the address of a page then tells where its file is. ``SERVICES`` lists these patterns. No
site is named: a pattern is tried wherever an address looks like it, and only counts if a file really is there. If none
does, the page itself is read: the video or sound that it shows, its download links, and the players inside of it.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import PurePosixPath
from typing import Any
from urllib.parse import parse_qsl, unquote, urlencode, urljoin, urlsplit, urlunsplit

from veil.addons.fetch.links import HEADERS, MAX_LINK, checked_link, look_at
from veil.core.errors import Problem
from veil.core.media_types import kind_of
from veil.core.zipping import safe_name
from veil.security.outbound import OutboundClient, OutboundError

MAX_PAGE = 3 * 1024**2
MAX_FILES = 200  # Of one page.
MAX_TRIES = 60  # Requests for one page.
MAX_PLAYERS = 3
Headers = Callable[[str], Mapping[str, str]]
Look = dict[str, Any]

_ARCHIVES = {".zip", ".7z", ".rar", ".tar", ".gz", ".tgz", ".xz", ".bz2", ".iso", ".img", ".apk", ".dmg", ".exe", ".msi", ".deb", ".rpm"}  # fmt: skip
_PAGES = {"", ".html", ".htm", ".xhtml", ".php"}
_LISTS = {".m3u8", ".mpd"}  # Films in small pieces. They are for a downloader of videos, not for this one.


class _NoPage(Exception):
    """The answer is something else than what was asked for."""


@dataclass(frozen=True)
class Service:
    """One way in which sites are built. ``files`` gives addresses from the answer, if it is data and not the file."""

    path: re.Pattern[str]
    target: Callable[[re.Match[str], str], str]  # The match and the address give the new path with its query.
    files: Callable[[Any], list[str]] | None = None
    lists: bool = False  # The new address is a page with a list of files.


def _peer_files(data: Any) -> list[str]:
    """The best version of a film. Newer servers have the files in the lists for players."""
    groups = [
        data.get("files") or [],
        *[item.get("files") or [] for item in data.get("streamingPlaylists") or []],
    ]
    for files in groups:
        best = max(files, key=lambda item: int((item.get("resolution") or {}).get("id") or 0), default=None)
        if best:
            return [str(best.get("fileDownloadUrl") or best["fileUrl"])]
    return []


def _attachments(data: Any) -> list[str]:
    return [str(item["url"]) for item in data.get("media_attachments") or [] if item.get("url")]


SERVICES: tuple[Service, ...] = (
    # A page of a film: a readable name, then the number of the film.
    Service(re.compile(r"/videos?/(?:[^/]*[_-])?([0-9a-fA-F]{16,40})/?"), lambda at, _url: f"/api/videos/{at[1].lower()}/download"),
    # A film on a server of a video federation.
    Service(re.compile(r"/(?:w|videos/watch|videos/embed)/([0-9A-Za-z-]{20,40})/?"), lambda at, _url: f"/api/v1/videos/{at[1]}", _peer_files),
    # A post in a social federation.
    Service(re.compile(r"/@[^/]+/(\d{8,24})/?"), lambda at, _url: f"/api/v1/statuses/{at[1]}", _attachments),
    # A file that somebody shared from a cloud of their own.
    Service(re.compile(r"((?:/index\.php)?/s/[0-9A-Za-z]{8,40})/?"), lambda at, _url: f"{at[1]}/download"),
    # A file that somebody shared from a drive on the internet.
    Service(re.compile(r"/file/d/([0-9A-Za-z_-]{16,80})(?:/\w*)?"), lambda at, _url: f"/uc?{urlencode({'export': 'download', 'id': at[1]})}"),
    # A file in the source code of a project.
    Service(re.compile(r"(/[^/]+/.+?)/blob/(.+)"), lambda at, _url: f"{at[1]}/raw/{at[2]}"),
    # Everything that belongs to one entry of an archive.
    Service(re.compile(r"/details/([\w.-]{1,120})/?"), lambda at, _url: f"/download/{at[1]}/", lists=True),
)  # fmt: skip


def guesses(url: str) -> list[tuple[str, Service | None]]:
    """Addresses on the same site at which the file of this page may be."""
    parts = urlsplit(url)
    found: list[tuple[str, Service | None]] = []
    query = parse_qsl(parts.query, keep_blank_values=True)
    if ("dl", "0") in query:  # A shared file whose page only shows it.
        rest = urlencode([(name, "1" if name == "dl" else value) for name, value in query])
        found.append((urlunsplit((*parts[:3], rest, "")), None))
    for service in SERVICES:
        if match := service.path.fullmatch(parts.path):
            path, _, rest = service.target(match, url).partition("?")
            found.append((urlunsplit((parts.scheme, parts.netloc, path, rest, "")), service))
    return found


class _Reader(HTMLParser):
    """Collects what a page says about its files."""

    def __init__(self) -> None:
        super().__init__()
        self.shown: list[str] = []  # What the page plays.
        self.offered: list[str] = []  # Links that say that they are downloads.
        self.linked: list[str] = []  # Links whose ending is one of a file.
        self.players: list[str] = []
        self.title = ""
        self.base = ""
        self._in = ""
        self._data = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        about = {name: value or "" for name, value in attrs}
        if tag == "meta":
            name, value = (about.get("property") or about.get("name") or "").lower(), about.get("content", "")
            if name in {"og:video", "og:video:url", "og:video:secure_url", "og:audio", "og:audio:url", "og:audio:secure_url", "twitter:player:stream"}:  # fmt: skip
                self.shown.append(value)
            elif name == "og:title" and value.strip():
                self.title = value
        elif tag in {"video", "audio", "source"}:
            self.shown.append(about.get("src", "") if tag != "source" or "srcset" not in about else "")
        elif tag == "a" and about.get("href"):
            ending = PurePosixPath(urlsplit(about["href"]).path).suffix.lower()
            if "download" in about:
                self.offered.append(about["href"])
            elif ending in _ARCHIVES or (
                ending not in _PAGES and kind_of(f"x{ending}") not in {None, "text", "code"}
            ):
                self.linked.append(about["href"])
        elif tag == "iframe" and about.get("src"):
            self.players.append(about["src"])
        elif tag == "base" and about.get("href") and not self.base:
            self.base = about["href"]
        if (tag == "title" and not self.title) or (tag == "script" and about.get("type", "").lower() == "application/ld+json"):  # fmt: skip
            self._in, self._data = tag, ""

    def handle_data(self, data: str) -> None:
        if self._in:
            self._data += data

    def handle_endtag(self, tag: str) -> None:
        if tag != self._in:
            return
        self._in = ""
        if tag == "title":
            self.title = self.title or self._data
            return
        try:
            self._described(json.loads(self._data), 0)
        except (ValueError, RecursionError):
            pass

    def _described(self, data: Any, depth: int) -> None:
        """Descriptions for search engines name the file of a film as ``contentUrl``."""
        if depth > 6:
            return
        if isinstance(data, dict) and isinstance(data.get("contentUrl"), str) and data.get("@type") != "ImageObject":  # fmt: skip
            self.shown.append(data["contentUrl"])
        for item in data.values() if isinstance(data, dict) else data if isinstance(data, list) else ():
            self._described(item, depth + 1)


class Finder:
    """Looks behind one link. Every request goes through the outbound client, with the login of the site if there is one."""

    def __init__(self, outbound: OutboundClient, headers: Headers = lambda url: {}) -> None:
        self._outbound = outbound
        self._headers = headers
        self._tries = 0
        self._login = False

    def look(self, url: str) -> list[Look]:
        """The files behind a link: usually one, several for a page with more, or the page itself if there is none."""
        first = self._look(url)
        if not first["page"] and not first["login"]:
            return [first]
        found = self._by_pattern(url) or ([] if first["login"] else self._by_reading(url))
        if not found:
            return [{**first, "login": first["login"] or self._login}]
        known: dict[str, Look] = {}
        for item in found:
            known.setdefault(item["url"], {**item, "from": url})
        return list(known.values())[:MAX_FILES]

    def _look(self, url: str, page: str = "") -> Look:
        self._tries += 1
        return look_at(self._outbound, url, lambda target: {**referer(page, target), **self._headers(target)})

    def _file(self, url: str, page: str) -> Look | None:
        """What is behind an address, if it is a file."""
        if self._tries >= MAX_TRIES or PurePosixPath(urlsplit(url).path).suffix.lower() in _LISTS:
            return None
        found = self._look(url, page)
        self._login = self._login or found["login"]
        return None if found["page"] or found["error"] else found

    def _by_pattern(self, url: str) -> list[Look]:
        for target, service in guesses(url):
            if service and service.lists:
                if found := self._by_reading(target):
                    return found
            elif service and service.files:
                try:
                    addresses = service.files(json.loads(self._read(target, {"application/json"})[1]))
                except (ValueError, TypeError, KeyError, AttributeError, OutboundError, _NoPage):
                    continue  # The site only looks alike.
                if found := [item for address in _checked(addresses, target) if (item := self._file(address, url))]:  # fmt: skip
                    return found
            elif item := self._file(target, url):
                return [item]
        return []

    def _read(self, url: str, types: set[str]) -> tuple[str, str]:
        """A page as text, and its address after all redirects."""
        self._tries += 1
        with self._outbound.open(url, headers=lambda target: {"User-Agent": HEADERS["User-Agent"], "Accept-Encoding": "gzip", **self._headers(target)},
                                 allow=lambda target: True, max_bytes=MAX_PAGE, plain=True) as answer:  # fmt: skip
            if answer.status != 200 or answer.media_type not in types:
                raise _NoPage
            return answer.url, answer.read_decoded(MAX_PAGE).decode("utf-8", "replace")

    def _by_reading(self, url: str, *, inside: bool = False) -> list[Look]:
        try:
            place, text = self._read(url, {"text/html", "application/xhtml+xml"})
        except (OutboundError, _NoPage):
            return []
        reader = _Reader()
        reader.feed(text)
        base = urljoin(place, reader.base) if reader.base else place
        for addresses in (_checked(reader.shown, base), _checked(reader.offered, base)):
            found = [item for address in addresses if (item := self._file(address, url))]
            if len(found) == 1 and not found[0]["named"]:
                found[0]["name"] = _titled(reader.title, found[0]["name"])
            if found:
                return found
        if not inside:
            for player in _checked(reader.players, base)[:MAX_PLAYERS]:
                if found := self._by_reading(player, inside=True):
                    return found
            # Nobody knows whether these links are what the person wants, so they choose. Their sizes are asked for later.
            return [
                {**_unseen(address), "maybe": True}
                for address in _checked(reader.linked, base)[:MAX_FILES]
                if urlsplit(address).hostname == urlsplit(base).hostname
            ]
        return []


def _unseen(url: str) -> Look:
    name = safe_name(unquote(urlsplit(url).path.rpartition("/")[2], errors="replace"), "file")
    return {"url": url, "name": name, "size": -1, "page": False, "error": "", "login": False, "named": False}


def _checked(addresses: list[str], base: str) -> list[str]:
    """Whole web addresses, each once. Everything else that a page may say is left out."""
    found: dict[str, None] = {}
    for address in addresses:
        if not address or len(address) > MAX_LINK:
            continue
        try:
            found[checked_link(urljoin(base, address.strip()).partition("#")[0])] = None
        except (Problem, ValueError):
            continue
    return list(found)


def _titled(title: str, name: str) -> str:
    """The title of the page says more than most names of files on servers."""
    ending = PurePosixPath(name).suffix
    words = safe_name(" ".join(title.split())[:120], "").strip(".- ")
    return f"{words}{ending}" if words else name


def referer(page: str, target: str) -> dict[str, str]:
    """Some servers only answer visitors of their page. Another host only learns the site, as from a browser."""
    if not page:
        return {}
    ours, theirs = urlsplit(page), urlsplit(target)
    if ours.scheme == "https" and theirs.scheme != "https":
        return {}
    same = (ours.scheme, ours.netloc) == (theirs.scheme, theirs.netloc)
    return {"Referer": urlunsplit((*ours[:4], "")) if same else f"{ours.scheme}://{ours.netloc}/"}
