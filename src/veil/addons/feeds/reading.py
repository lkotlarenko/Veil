# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Reads RSS, Atom and JSON feeds, and the web pages that name one. All of it comes from strangers."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from html.entities import html5
from typing import Any
from urllib.parse import urljoin, urlsplit
from xml.etree.ElementTree import Element

from veil.core.glances import one_line
from veil.core.markup import tokens
from veil.core.text.blocks import plain_text
from veil.core.text.html_reader import HtmlReader
from veil.core.xml import BadXml, read_xml

MAX_ENTRIES = 1000  # A feed with more is read up to here.
MAX_ADDRESS, MAX_HTML, MAX_FILES = 2000, 2 * 1024**2, 20
MAX_LINE = 400
_ATOM = "{http://www.w3.org/2005/Atom}"
_RSS1 = "{http://purl.org/rss/1.0/}"
_RDF = "{http://www.w3.org/1999/02/22-rdf-syntax-ns#}RDF"
_DUBLIN = "{http://purl.org/dc/elements/1.1/}"
_CONTENT = "{http://purl.org/rss/1.0/modules/content/}encoded"
_MEDIA = "{http://search.yahoo.com/mrss/}"
_ITUNES = "{http://www.itunes.com/dtds/podcast-1.0.dtd}"
_XHTML = "{http://www.w3.org/1999/xhtml}"
_TYPES = {"application/rss+xml", "application/atom+xml", "application/feed+json", "application/rdf+xml"}
# Names that only HTML knows, and signs that XML does not allow. Many feeds have them.
_NAMED = re.compile(rb"&([A-Za-z][A-Za-z0-9]{1,30});")
_ODD = re.compile(rb"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_OWN_NAMES = {b"amp", b"lt", b"gt", b"quot", b"apos"}
_NO_SPACE = re.compile(r"[\s\x00-\x1f\x7f]")


class BadFeed(ValueError):
    """There is no feed in this answer."""


@dataclass(frozen=True)
class Attached:
    """A file that belongs to an article, such as the sound of a podcast."""

    address: str
    type: str
    size: int


@dataclass(frozen=True)
class Entry:
    key: str
    title: str
    author: str
    link: str
    html: str
    published: float
    files: tuple[Attached, ...] = ()


@dataclass(frozen=True)
class Feed:
    title: str
    site: str
    icon: str
    entries: list[Entry] = field(default_factory=list)


def web_address(value: object, base: str = "") -> str:
    """A complete address that begins with https://, or nothing."""
    if not isinstance(value, str) or not value.strip():
        return ""
    try:
        address = urljoin(base, value.strip())
        parts = urlsplit(address)
        if parts.scheme == "http":  # Nearly all of these can be reached securely, too.
            address = f"https{address[4:]}"
            parts = urlsplit(address)
        good = (
            parts.scheme == "https" and parts.hostname and not parts.username and len(address) <= MAX_ADDRESS
        )
    except ValueError:
        return ""
    return address if good and not _NO_SPACE.search(address) else ""


def line_of(html: str) -> str:
    """One line without any tags, such as a title."""
    return one_line("".join(text if kind == "text" else " " for kind, text, _ in tokens(html[: MAX_LINE * 20])))[:MAX_LINE]  # fmt: skip


def moment(value: object) -> float:
    """Read a date in one of the ways that feeds write it. 0 means that there is none."""
    if not isinstance(value, str) or not value.strip():
        return 0
    for read in (datetime.fromisoformat, parsedate_to_datetime):
        try:
            found = read(value.strip()[:100])
            return max(0.0, min((found if found.tzinfo else found.replace(tzinfo=UTC)).timestamp(), 4e9))
        except (ValueError, TypeError, OverflowError, IndexError):
            continue
    return 0


def _size(value: object) -> int:
    text = str(value or "")
    return int(text) if text.isascii() and text.isdigit() and len(text) < 13 else 0


def _key(*parts: str) -> str:
    return hashlib.sha256("\0".join(parts).encode("utf-8", "surrogatepass")).hexdigest()[:32]


# --- XML ---


def _text(part: Element, *names: str) -> str:
    """The first of these parts that says something, also if it consists of pieces."""
    for name in names:
        found = part.find(name)
        if found is not None and (text := "".join(found.itertext()).strip()):
            return text
    return ""


def _markup(part: Element | None) -> str:
    """Atom may hold real elements instead of a text. They become a text again, and are checked like every other."""
    if part is None:
        return ""
    if part.get("type") != "xhtml":
        text = "".join(part.itertext())
        return text if part.get("type") in {"html", "text/html"} else _escape(text)

    def write(one: Element) -> Iterator[str]:
        name = one.tag.removeprefix(_XHTML) if isinstance(one.tag, str) else ""
        attributes = "".join(f' {key}="{_escape(value)}"' for key, value in one.attrib.items() if key.isidentifier())  # fmt: skip
        yield f"<{name}{attributes}>" if name.isalnum() else ""
        yield _escape(one.text or "")
        for child in one:
            yield from write(child)
            yield _escape(child.tail or "")
        yield f"</{name}>" if name.isalnum() and name not in {"br", "img", "hr"} else ""

    return "".join(write(part))


def _escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def _links(item: Element, relation: str) -> Iterator[Element]:
    return (link for link in item.findall(f"{_ATOM}link") if (link.get("rel") or "alternate") == relation)


def _base(part: Element, base: str) -> str:
    return web_address(part.get("{http://www.w3.org/XML/1998/namespace}base"), base) or base


def _files(item: Element, base: str) -> Iterator[Attached]:
    known: set[str] = set()
    places = [*item.findall("enclosure"), *_links(item, "enclosure"), *item.findall(f"{_MEDIA}content"), *item.findall(f"{_MEDIA}group/{_MEDIA}content")]  # fmt: skip
    for one in places:
        address = web_address(one.get("url") or one.get("href"), base)
        if address and address not in known and len(known) < MAX_FILES:
            known.add(address)
            kind = (
                (one.get("type") or (f"{one.get('medium')}/*" if one.get("medium") else "")).strip().lower()
            )
            yield Attached(address, kind[:100], _size(one.get("length") or one.get("fileSize")))


def _from_xml(data: bytes, base: str) -> Feed:
    try:
        root = read_xml(_mended(data), may_name_type=True)
    except BadXml as exc:
        raise BadFeed from exc
    if root.tag == "rss" and (channel := root.find("channel")) is not None:
        return _rss(channel, channel.findall("item") or root.findall("item"), "", base)
    if root.tag == _RDF and (channel := root.find(f"{_RSS1}channel")) is not None:
        return _rss(channel, root.findall(f"{_RSS1}item"), _RSS1, base)
    if root.tag == f"{_ATOM}feed":
        return _atom(root, base)
    raise BadFeed


def _mended(data: bytes) -> bytes:
    """Repair what many feeds do wrong and browsers forgive."""
    data = data.removeprefix(b"\xef\xbb\xbf").lstrip()

    def name(found: re.Match[bytes]) -> bytes:
        letters = html5.get(f"{found[1].decode()};")
        return found[0] if found[1] in _OWN_NAMES or letters is None else "".join(f"&#{ord(one)};" for one in letters).encode()  # fmt: skip

    data = _NAMED.sub(name, data)
    return _ODD.sub(b"", data) if not data.startswith((b"\xff\xfe", b"\xfe\xff")) else data  # fmt: skip


def _rss(channel: Element, items: list[Element], space: str, base: str) -> Feed:
    base = _base(channel, base)
    site = web_address(_text(channel, f"{space}link"), base)
    entries = []
    for item in items[:MAX_ENTRIES]:
        here = _base(item, site or base)
        guid, link = _text(item, "guid"), web_address(_text(item, f"{space}link"), here)
        named = item.find("guid")
        if not link and guid and (named is None or named.get("isPermaLink") != "false"):
            link = web_address(guid, "")
        title = line_of(_text(item, f"{space}title"))
        html = _text(item, _CONTENT, f"{space}description", f"{_ITUNES}summary", f"{_MEDIA}description")
        published = moment(_text(item, "pubDate", f"{_DUBLIN}date", f"{_ATOM}published", f"{_ATOM}updated"))
        entries.append(Entry(_key(guid or link or f"{title}\0{html[:2000]}"), title, line_of(_text(item, f"{_DUBLIN}creator", f"{_ITUNES}author", "author")),
                             link, html[:MAX_HTML], published, tuple(_files(item, here))))  # fmt: skip
    icon = _text(channel, "image/url") or next((image.get("href", "") for image in channel.findall(f"{_ITUNES}image")), "")  # fmt: skip
    return Feed(line_of(_text(channel, f"{space}title")), site, web_address(icon, base), entries)


def _atom(root: Element, base: str) -> Feed:
    base = _base(root, base)
    site = next((web_address(link.get("href"), base) for link in _links(root, "alternate")), "")
    entries = []
    for item in root.findall(f"{_ATOM}entry")[:MAX_ENTRIES]:
        here = _base(item, base)
        guid = _text(item, f"{_ATOM}id")
        link = next((web_address(one.get("href"), here) for one in _links(item, "alternate")), "")
        title_part, content = item.find(f"{_ATOM}title"), item.find(f"{_ATOM}content")
        title = line_of(_markup(title_part))
        html = _markup(content) if content is not None and not content.get("src") else ""
        html = (
            html
            or _markup(item.find(f"{_ATOM}summary"))
            or _escape(_text(item, f"{_MEDIA}group/{_MEDIA}description"))
        )
        published = moment(_text(item, f"{_ATOM}published", f"{_ATOM}updated"))
        author = line_of(_escape(_text(item, f"{_ATOM}author/{_ATOM}name")))
        entries.append(Entry(_key(guid or link or f"{title}\0{html[:2000]}"), title, author, link, html[:MAX_HTML], published, tuple(_files(item, here))))  # fmt: skip
    return Feed(line_of(_markup(root.find(f"{_ATOM}title"))), site, web_address(_text(root, f"{_ATOM}icon", f"{_ATOM}logo"), base), entries)  # fmt: skip


# --- JSON ---


def _from_json(data: bytes, base: str) -> Feed:
    try:
        told = json.loads(data)
    except (ValueError, RecursionError) as exc:
        raise BadFeed from exc
    if not isinstance(told, dict) or "jsonfeed.org/version" not in str(told.get("version")) or not isinstance(told.get("items"), list):  # fmt: skip
        raise BadFeed

    def text(part: dict[str, Any], *names: str) -> str:
        return next(
            (part[name] for name in names if isinstance(part.get(name), str) and part[name].strip()), ""
        )

    site = web_address(text(told, "home_page_url"), base)
    entries = []
    for item in told["items"][:MAX_ENTRIES]:
        if not isinstance(item, dict):
            continue
        link = web_address(text(item, "url", "external_url"), site or base)
        html = text(item, "content_html") or "".join(f"<p>{_escape(part)}</p>" for part in text(item, "content_text", "summary").split("\n\n")[:5000])  # fmt: skip
        authors = item.get("authors") if isinstance(item.get("authors"), list) else [item.get("author")]
        names = [text(one, "name") for one in authors or [] if isinstance(one, dict)]
        attached = item.get("attachments") if isinstance(item.get("attachments"), list) else []
        files = [Attached(address, text(one, "mime_type").lower()[:100], _size(one.get("size_in_bytes")))
                 for one in (attached or [])[:MAX_FILES] if isinstance(one, dict) and (address := web_address(text(one, "url"), base))]  # fmt: skip
        title = line_of(_escape(text(item, "title")))
        guid = str(item.get("id") or "")[:MAX_ADDRESS]
        entries.append(Entry(_key(guid or link or f"{title}\0{html[:2000]}"), title, line_of(_escape(", ".join(filter(None, names)))), link, html[:MAX_HTML],
                             moment(text(item, "date_published", "date_modified")), tuple(files)))  # fmt: skip
    return Feed(line_of(_escape(text(told, "title"))), site, web_address(text(told, "icon", "favicon"), base), entries)  # fmt: skip


def read_feed(data: bytes, base: str) -> Feed:
    """Return what a feed says. ``base`` is its address."""
    return (
        _from_json(data, base) if data.lstrip(b"\xef\xbb\xbf \t\r\n")[:1] == b"{" else _from_xml(data, base)
    )


def feeds_in_page(data: bytes, base: str) -> list[tuple[str, str]]:
    """The addresses and names of the feeds that a web page names."""
    found: dict[str, str] = {}
    for kind, name, attributes in tokens(data[:MAX_HTML].decode("utf-8", "replace")):
        if kind != "start":
            continue
        if name == "base":
            base = web_address(attributes.get("href"), base) or base
        if name == "link" and "alternate" in attributes.get("rel", "").lower().split() and attributes.get("type", "").split(";")[0].strip().lower() in _TYPES:  # fmt: skip
            address = web_address(attributes.get("href"), base)
            if address and len(found) < 20:
                found.setdefault(address, one_line(attributes.get("title", ""))[:200])
    return list(found.items())


# --- Articles ---


@dataclass(frozen=True)
class Article:
    """The text as blocks, which cannot hold anything that runs. Pictures are numbers in the list ``pictures``."""

    blocks: list[dict[str, Any]]
    pictures: list[str]
    words: str


def read_article(html: str, base: str, *, trackers: bool = False) -> Article:
    pictures: dict[str, int] = {}

    def picture(address: str) -> str:
        full = web_address(address, base)
        if not full or (full not in pictures and len(pictures) >= 200):
            return ""
        return str(pictures.setdefault(full, len(pictures)))

    def link(address: str) -> str:
        return (
            address
            if address.lower().startswith("mailto:") and len(address) < 300
            else web_address(address, base)
        )

    told = HtmlReader(picture, link, names=False, tiny=trackers).read(html)
    return Article(told.blocks, list(pictures), plain_text(told.blocks))
