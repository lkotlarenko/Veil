# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Reads the pages of OPDS catalogs: 1.2 is a kind of news feed in XML, and 2.0 is JSON.

Nothing here talks to the internet. Addresses in a page are made complete, and only https:// ones stay.
"""

from __future__ import annotations

import html
import json
import math
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote, urljoin, urlsplit
from xml.etree.ElementTree import Element

from veil.core.i18n import t
from veil.core.xml import BadXml, read_xml

ATOM = "{http://www.w3.org/2005/Atom}"
DC = ("{http://purl.org/dc/terms/}", "{http://purl.org/dc/elements/1.1/}")
STREAM = "{http://vaemendis.net/opds-pse/ns}"
SEARCH = "{http://a9.com/-/spec/opensearch/1.1/}"
ACQUISITION = "http://opds-spec.org/acquisition"
FREE = {ACQUISITION, f"{ACQUISITION}/open-access", "download", "http://opds-spec.org/acquisition/open-access"}
FILES = {
    "application/vnd.comicbook+zip": "zip", "application/x-cbz": "zip", "application/vnd.comicbook-cbz": "zip",
    "application/pdf": "pdf",
}  # fmt: skip
UNCLEAR = {"", "application/zip", "application/x-zip-compressed", "application/octet-stream"}
ENDINGS = {"cbz": "zip", "pdf": "pdf"}
FEED_TYPES = ("application/atom+xml", "application/opds+json")
MAX_ITEMS = 1000
MAX_ADDRESS = 4000
MAX_TEXT = 10_000
_TAG = re.compile(r"<[^<>]{0,2000}>")


class BadFeed(ValueError):
    """This page is no catalog."""


@dataclass(frozen=True)
class Folder:
    title: str
    address: str
    about: str = ""
    count: int = 0


@dataclass(frozen=True)
class Book:
    """``file`` can be saved. ``stream`` gives single pages, and ``manifest`` a list of them."""

    key: str
    title: str
    people: tuple[str, ...] = ()
    about: str = ""
    tags: tuple[str, ...] = ()
    language: str = ""
    published: float = 0.0
    number: float | None = None
    cover: str = ""
    link: str = ""
    file: str = ""
    kind: str = ""
    stream: str = ""
    pages: int = 0
    manifest: str = ""

    @property
    def readable(self) -> bool:
        return bool(self.file or (self.stream and self.pages) or self.manifest)


@dataclass
class Feed:
    address: str
    title: str = ""
    folders: list[Folder] = field(default_factory=list)
    books: list[Book] = field(default_factory=list)
    next: str = ""
    # An address with a gap for words, or that of a page that describes one.
    search: str = ""
    search_page: str = ""


def complete(base: str, address: object) -> str:
    """Make an address complete. Return nothing if Veil would not open it."""
    if not isinstance(address, str) or not 0 < len(address.strip()) <= MAX_ADDRESS:
        return ""
    try:
        found = urljoin(base, address.strip().replace(" ", "%20"))
        parts = urlsplit(found)
        port = parts.port
    except ValueError:
        return ""
    if parts.scheme == "http" and port is None:
        found = "https" + found[4:]  # Veil never asks without encryption.
    elif parts.scheme != "https" or port not in {None, 443}:
        return ""
    return found if parts.hostname and found.isprintable() else ""


def plain(text: object, limit: int = MAX_TEXT) -> str:
    """Return a text without markup."""
    if not isinstance(text, str):
        return ""
    text = re.sub(r"(?i)<(br|/p|/div|/li)[^<>]{0,200}>", "\n", text[: limit * 4])
    text = html.unescape(_TAG.sub("", text)).replace("\r", "")
    text = "".join(sign for sign in text if sign == "\n" or sign.isprintable())
    return re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t]+", " ", text)).strip()[:limit]


def when(text: object) -> float:
    if not isinstance(text, str):
        return 0.0
    try:
        found = datetime.fromisoformat(text.strip()[:40])
        return max(0.0, (found if found.tzinfo else found.replace(tzinfo=UTC)).timestamp())
    except (ValueError, OverflowError):
        return 0.0


def _whole(value: object) -> int:
    try:
        return max(0, min(int(str(value)), 100_000))
    except ValueError:
        return 0


def _kind(media_type: str, address: str) -> str:
    """Return how Folio opens a file, or nothing. A type that says nothing leaves it to the ending."""
    name = media_type.split(";")[0].strip().lower()
    if name in UNCLEAR:
        return ENDINGS.get(urlsplit(address).path.lower().rpartition(".")[2], "")
    return FILES.get(name, "")


def read_feed(data: bytes, address: str) -> Feed:
    start = data[:64].lstrip(b"\xef\xbb\xbf \t\r\n")
    if start.startswith(b"{"):
        try:
            found = json.loads(data)
        except (ValueError, RecursionError) as exc:
            raise BadFeed from exc
        if not isinstance(found, dict) or not isinstance(found.get("metadata"), dict):
            raise BadFeed
        return _Json(address).feed(found)
    try:
        root = read_xml(data)
    except BadXml as exc:
        raise BadFeed from exc
    if root.tag == f"{ATOM}entry":
        feed = Feed(address, plain(root.findtext(f"{ATOM}title"), 300))
        _add_entry(feed, root)
        return feed
    if root.tag != f"{ATOM}feed":
        raise BadFeed
    return _atom(root, address)


# --- 1.2 ---


def _atom(root: Element, address: str) -> Feed:
    feed = Feed(address, plain(root.findtext(f"{ATOM}title"), 300))
    for link in root.iterfind(f"{ATOM}link"):
        rel, media_type = link.get("rel", ""), link.get("type", "")
        target = complete(address, link.get("href"))
        if rel == "next":
            feed.next = target
        elif rel == "search":
            if "{searchTerms" in target:
                feed.search = target
            elif "opensearchdescription" in media_type:
                feed.search_page = target
    for entry in list(root.iterfind(f"{ATOM}entry"))[:MAX_ITEMS]:
        _add_entry(feed, entry)
    return feed


def _first(entry: Element, *names: str) -> str:
    return next((text for name in names if (text := entry.findtext(name))), "")


def _add_entry(feed: Feed, entry: Element) -> None:
    title = plain(entry.findtext(f"{ATOM}title"), 500) or t("Untitled")
    about = plain(_text(entry, f"{ATOM}summary") or _text(entry, f"{ATOM}content"))
    found: dict[str, Any] = {}
    folder, large = "", ""
    for link in entry.iterfind(f"{ATOM}link"):
        rel, media_type = link.get("rel", ""), link.get("type", "")
        address = complete(feed.address, link.get("href"))
        if not address:
            continue
        if rel == "http://vaemendis.net/opds-pse/stream":
            found.update(stream=address, pages=_whole(link.get(f"{STREAM}count")))
        elif rel in FREE or (rel == "" and _kind(media_type, address)):
            kind = _kind(media_type, address)
            if kind and found.get("kind") != "zip":
                found.update(file=address, kind=kind)
            found.setdefault("book", True)
        elif rel.startswith(ACQUISITION):
            found.setdefault("book", True)
        elif rel in {"http://opds-spec.org/image/thumbnail", "http://opds-spec.org/thumbnail"}:
            found["cover"] = address
        elif rel in {"http://opds-spec.org/image", "http://opds-spec.org/cover"}:
            large = address
        elif media_type.startswith(FEED_TYPES) and "type=entry" not in media_type:
            folder = folder or address
        elif rel == "alternate" and media_type.startswith("text/html"):
            found["link"] = address
    if folder and not found.pop("book", False) and "stream" not in found:
        count = next((_whole(link.get("{http://purl.org/syndication/thread/1.0}count"))
                      for link in entry.iterfind(f"{ATOM}link")), 0)  # fmt: skip
        feed.folders.append(Folder(title, folder, about[:500], count))
        return
    found.pop("book", None)
    if not found:
        return
    found["cover"] = found.get("cover") or large
    people = [plain(name.text, 200) for name in entry.iterfind(f"{ATOM}author/{ATOM}name")]
    tags = [plain(part.get("label") or part.get("term"), 100) for part in entry.iterfind(f"{ATOM}category")]
    published = _first(
        entry, *(f"{name}{part}" for name in DC for part in ("issued", "date")), f"{ATOM}published"
    )
    feed.books.append(Book(
        key=(entry.findtext(f"{ATOM}id") or found.get("file") or title).strip()[:1000], title=title, about=about,
        people=tuple(filter(None, people))[:50], tags=tuple(filter(None, tags))[:100],
        language=plain(_first(entry, *(f"{name}language" for name in DC)), 20), published=when(published), **found,
    ))  # fmt: skip


def _text(entry: Element, name: str) -> str:
    """Return the text of an element, also if it contains markup."""
    part = entry.find(name)
    return "".join(part.itertext()) if part is not None else ""


# --- 2.0 ---


class _Json:
    def __init__(self, address: str) -> None:
        self._address = address

    def feed(self, page: Mapping[str, Any]) -> Feed:
        feed = Feed(self._address, self._title(page["metadata"]))
        for link in self._list(page, "links"):
            rels = self._rels(link)
            if "next" in rels:
                feed.next = complete(self._address, link.get("href"))
            if "search" in rels and "{" in str(link.get("href")):
                feed.search = complete(self._address, link["href"])
        self._add(feed, page)
        for group in self._list(page, "groups"):
            title = self._title(group.get("metadata"))
            links = [complete(self._address, link.get("href")) for link in self._list(group, "links")
                     if "self" in self._rels(link)]  # fmt: skip
            if title and links and links[0]:
                feed.folders.append(Folder(title, links[0]))
            self._add(feed, group)
        feed.folders, feed.books = feed.folders[:MAX_ITEMS], feed.books[:MAX_ITEMS]
        return feed

    @staticmethod
    def _list(data: Any, name: str) -> list[dict[str, Any]]:
        found = data.get(name) if isinstance(data, dict) else None
        found = found if isinstance(found, list) else [found] if isinstance(found, dict) else []
        return [item for item in found[: MAX_ITEMS * 2] if isinstance(item, dict)]

    @staticmethod
    def _rels(link: Mapping[str, Any]) -> list[str]:
        rel = link.get("rel")
        return [str(item) for item in rel] if isinstance(rel, list) else [str(rel or "")]

    @staticmethod
    def _title(data: Any) -> str:
        """A title is a text, or one text for each language."""
        title = data.get("title") if isinstance(data, dict) else ""
        if isinstance(title, dict):
            title = title.get("en") or next(iter(title.values()), "")
        return plain(title, 500)

    @staticmethod
    def _names(value: Any) -> Iterable[str]:
        for item in value if isinstance(value, list) else [value]:
            name = item.get("name") if isinstance(item, dict) else item
            if isinstance(name, dict):
                name = next(iter(name.values()), "")
            if text := plain(name, 200):
                yield text

    def _add(self, feed: Feed, part: Mapping[str, Any]) -> None:
        for link in self._list(part, "navigation"):
            if address := complete(self._address, link.get("href")):
                feed.folders.append(Folder(self._title(link) or t("Untitled"), address))
        for publication in self._list(part, "publications"):
            if book := self._book(publication):
                feed.books.append(book)

    def _book(self, publication: Mapping[str, Any]) -> Book | None:
        about = publication.get("metadata")
        if not isinstance(about, dict):
            return None
        found: dict[str, Any] = {}
        own = ""
        for link in self._list(publication, "links"):
            address = complete(self._address, link.get("href"))
            media_type, rels = str(link.get("type") or ""), self._rels(link)
            if not address:
                continue
            if "self" in rels:
                own = address
            if media_type.startswith(("application/divina+json", "application/webpub+json")):
                if "divina" in media_type or "divina" in str(about.get("conformsTo")):
                    found["manifest"] = address
            elif FREE & set(rels) and (kind := _kind(media_type, address)):
                if found.get("kind") != "zip":
                    found.update(file=address, kind=kind)
            elif "alternate" in rels and media_type.startswith("text/html"):
                found["link"] = address
        images = [(_whole(image.get("width")) or 10_000, address) for image in self._list(publication, "images")
                  if (address := complete(self._address, image.get("href")))]  # fmt: skip
        series = next(iter(self._list(about.get("belongsTo"), "series")), {})
        title = self._title(about) or t("Untitled")
        people = [
            name
            for role in ("author", "artist", "penciler", "illustrator")
            for name in self._names(about.get(role))
        ]
        language = about.get("language")
        return Book(
            key=str(about.get("identifier") or own or found.get("file") or title)[:1000], title=title,
            people=tuple(dict.fromkeys(people))[:50], about=plain(about.get("description")),
            tags=tuple(self._names(about.get("subject")))[:100],
            language=plain(language[0] if isinstance(language, list) and language else language, 20),
            published=when(about.get("published")), number=position(series.get("position")),
            cover=min(images)[1] if images else "", pages=_whole(about.get("numberOfPages") or 0), **found,
        )  # fmt: skip


def position(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        return None
    return float(value) if 0 <= value < 100_000 else None


def read_manifest(data: bytes, address: str) -> list[str]:
    """Return the addresses of all pages of a publication that consists of pictures."""
    try:
        found = json.loads(data)
    except (ValueError, RecursionError) as exc:
        raise BadFeed from exc
    pages = _Json._list(found, "readingOrder")
    if not pages or any(not str(page.get("type") or "image/").startswith("image/") for page in pages):
        raise BadFeed
    addresses = [complete(address, page.get("href")) for page in pages]
    if not all(addresses):
        raise BadFeed
    return addresses


# --- Searching ---


def read_search_page(data: bytes, address: str) -> str:
    """Return the address with a gap that an OpenSearch description names."""
    try:
        root = read_xml(data)
    except BadXml as exc:
        raise BadFeed from exc
    for link in root.iterfind(f"{SEARCH}Url"):
        template = link.get("template", "")
        if link.get("type", "").startswith("application/atom+xml") and "{searchTerms" in template:
            return complete(address, template)
    raise BadFeed


def fill_in(template: str, words: str) -> str:
    """Put words into the gap of an address."""
    value = quote(words, safe="")

    def fill(match: re.Match[str]) -> str:
        operator, names = match[1], [name.rstrip("*?") for name in match[2].split(",")]
        if operator in {"?", "&"}:  # {?query,author}
            name = next((name for name in names if name in {"query", "searchTerms", "q", "search"}), names[0])
            return f"{operator}{name}={value}"
        return value if names[0] in {"searchTerms", "query", "q", "search"} else ""

    return re.sub(r"\{([?&]?)([\w:.,*?]{1,200})\}", fill, template)


def page_of(template: str, at: int, width: int) -> str:
    """Return the address of one page of a stream."""
    return template.replace("{pageNumber}", str(at)).replace("{maxWidth}", str(width))
