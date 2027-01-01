# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Search engines that somebody added with their address. Veil ships none of them.

A website shows its results as a page for people, as a feed, or it is a wiki. Veil only asks for what the person would see, too.
It never solves the riddles with which a website keeps programs away, and never pretends to be a browser. It leaves such a site alone.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qsl, quote, urlencode, urljoin, urlsplit
from xml.etree.ElementTree import Element

from veil.core.glances import one_line
from veil.core.i18n import N, t
from veil.core.markup import tokens
from veil.core.web.articles import decoded
from veil.core.web.asking import (
    CHALLENGE,
    NOTHING,
    PAUSE,
    PICTURES,
    EngineProblem,
    Hit,
    Hits,
    Known,
    Question,
    moment_of,
)
from veil.core.web.links import site_name, web_address
from veil.core.xml import BadXml, read_xml
from veil.security.outbound import OutboundClient, OutboundError

PAGE, FEED, WIKI = "page", "feed", "wiki"
FORMS = {PAGE: N("Website with results"), FEED: N("Results as a feed"), WIKI: N("Wiki")}
QUERY, NUMBER = "{query}", "{page}"
MAX_ANSWER = 3 * 1024**2
LONG_REST, SHORT_REST = 900.0, 120.0
_BLOCKS = {"p", "div", "li", "td", "tr", "section", "article", "h1", "h2", "h3", "h4", "ul", "ol", "table", "br", "main", "dl", "dd", "dt"}  # fmt: skip
_HEADINGS = {"h1", "h2", "h3", "h4"}
_EMPTY = {"br", "hr", "img", "input", "link", "meta", "col", "wbr", "area", "base", "embed", "source", "track", "param"}  # fmt: skip
_ASIDE = {"nav", "footer", "header", "form", "script", "style", "noscript", "template", "svg", "select", "button"}  # fmt: skip
_PAID = re.compile(r"(?:^|[\s_-])(?:ads?|advert\w*|sponsor\w*|promoted)(?:$|[\s_-])", re.IGNORECASE)
_RIDDLE = re.compile(r"captcha|challenge-form|cf-challenge|anomaly-modal|are you a (?:human|robot)|unusual traffic", re.IGNORECASE)  # fmt: skip


class OwnEngine:
    def __init__(self, known: Known, outbound: OutboundClient) -> None:
        self._known, self._outbound = known, outbound

    def ask(self, question: Question, patience: float) -> list[Hit]:
        address = self._address(question)
        site = site_name(address)
        data, url, charset = self._load(address, patience, lambda target: site_name(target) == site)
        text = decoded(data, charset)
        found = {PAGE: results_in_page, FEED: results_in_feed, WIKI: results_of_wiki}[self._known.form](
            text, url
        )
        if not found and self._known.form == PAGE and _RIDDLE.search(text):
            raise EngineProblem(CHALLENGE, LONG_REST)
        return found

    def _address(self, question: Question) -> str:
        known = self._known
        if known.form == WIKI:
            return wiki_address(known.address, question)
        address = known.address.replace(QUERY, quote(question.words, safe=""))
        if NUMBER in address:
            return address.replace(NUMBER, str(question.page))
        if question.page > 1:
            raise EngineProblem(N("This search engine has only one page."))
        return address

    def _load(self, address: str, patience: float, allow: Callable[[str], bool]) -> tuple[bytes, str, str]:
        try:
            with self._outbound.open(
                address, headers={"User-Agent": "Veil", "Accept": "text/html,application/json,application/rss+xml,*/*;q=0.5", "Accept-Encoding": "gzip"},
                allow=allow, max_bytes=MAX_ANSWER, idle_timeout=patience, total_timeout=patience, connect_deadline=patience,
            ) as response:  # fmt: skip
                if response.status in {401, 403, 429, 503, 202}:
                    raise EngineProblem(CHALLENGE if response.status in {202, 403} else PAUSE, LONG_REST)
                if response.status != 200:
                    raise EngineProblem(t("The search engine answered with an error ({status}).", status=response.status), SHORT_REST)  # fmt: skip
                return response.read_decoded(MAX_ANSWER), response.url, response.headers.get_content_charset("") or ""  # fmt: skip
        except OutboundError as exc:
            raise EngineProblem(str(exc), SHORT_REST) from None


# --- Wikis: every one that uses MediaWiki has the same interface ---


def wiki_address(address: str, question: Question) -> str:
    """``address`` is that of ``api.php``."""
    start = 20 * (question.page - 1)
    if question.kind == PICTURES:
        asked = {"action": "query", "generator": "search", "gsrsearch": question.words, "gsrnamespace": "6", "gsrlimit": "30", "gsroffset": str(start),
                 "prop": "imageinfo", "iiprop": "url|size|mime", "iiurlwidth": "400"}  # fmt: skip
    else:
        asked = {"action": "query", "list": "search", "srsearch": question.words, "srlimit": "20", "sroffset": str(start), "srprop": "snippet|timestamp",
                 "meta": "siteinfo", "siprop": "general"}  # fmt: skip
    return f"{address}?{urlencode({**asked, 'format': 'json', 'formatversion': '2', 'utf8': '1'})}"


def results_of_wiki(text: str, url: str) -> list[Hit]:
    hits = Hits()
    try:
        answer = json.loads(text)
        query: dict[str, Any] = answer.get("query") or {}
        if isinstance(pages := query.get("pages"), list):
            for page in sorted(pages, key=lambda one: one.get("index", 0)):
                for info in page.get("imageinfo") or ():
                    if str(info.get("mime", "")).startswith("image/"):
                        name = str(page.get("title", "")).partition(":")[2].rpartition(".")[0]
                        hits.add(info.get("descriptionurl"), name, preview=info.get("thumburl") or info.get("url"), picture=info.get("url"),
                                 width=info.get("width"), height=info.get("height"))  # fmt: skip
            return hits.found
        general = query.get("general") or {}
        place = urljoin(url, str(general.get("articlepath") or "/wiki/$1"))
        name = str(general.get("sitename") or "")
        for item in query.get("search") or ():
            title = str(item["title"])
            words = " ".join(
                part for kind, part, _ in tokens(str(item.get("snippet") or "")) if kind == "text"
            )
            hits.add(place.replace("$1", quote(title.replace(" ", "_"), safe="/:(),")), f"{title} – {name}" if name else title, words)  # fmt: skip
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        raise EngineProblem(N("This is no wiki that Veil can search.")) from None
    return hits.found


# --- Feeds ---


def results_in_feed(text: str, url: str) -> list[Hit]:
    try:
        root = read_xml(re.sub(r"^\s*<\?xml[^>]*\?>", "", text).encode("utf-8", "replace"))
    except BadXml:
        raise EngineProblem(NOTHING) from None
    hits = Hits()

    def part(item: Element, name: str) -> str:
        found = next((one for one in item if one.tag.rpartition("}")[2] == name), None)
        if found is None:
            return ""
        return found.get("href") or "".join(found.itertext())

    for item in root.iter():
        if item.tag.rpartition("}")[2] in {"item", "entry"}:
            about = part(item, "description") or part(item, "summary") or part(item, "content")
            plain = " ".join(words for kind, words, _ in tokens(about) if kind == "text")
            moment = moment_of(part(item, "published") or part(item, "updated"))
            hits.add(web_address(part(item, "link"), url), part(item, "title"), plain, moment=moment)
    return hits.found


# --- Pages for people ---


@dataclass
class _Link:
    url: str
    place: tuple[str, ...]  # The elements around it. Results of the same list have the same ones.
    words: list[str] = field(default_factory=list)
    headed: bool = False
    after: list[str] = field(default_factory=list)


def _target(address: str, url: str) -> str:
    """Where a link leads. Many engines send people over a page of their own first, which only counts them."""
    full = web_address(address, url)
    if full and site_name(full) == site_name(url):
        for _, value in parse_qsl(urlsplit(full).query, max_num_fields=50, errors="replace"):
            if value.startswith(("https://", "http://")) and site_name(value) != site_name(url):
                return web_address(value)
        return ""
    return full


def results_in_page(text: str, url: str) -> list[Hit]:
    """Find the list of results: the links to other websites that all stand in the same place and have a title."""
    links: list[_Link] = []
    path: list[tuple[str, str]] = []
    skipped, depth = "", 0
    inside: _Link | None = None
    for kind, name, attributes in tokens(text):
        if skipped:
            depth += (kind == "start" and name == skipped) - (kind == "end" and name == skipped)
            skipped = skipped if depth else ""
            continue
        if kind == "text":
            if inside is not None:
                inside.words.append(name)
            elif links and name.strip():
                links[-1].after[-1:] = [(links[-1].after[-1] if links[-1].after else "") + name]
            continue
        if name in _BLOCKS and inside is None and links:
            links[-1].after.append("")
        if kind == "start":
            about = f"{attributes.get('class', '')} {attributes.get('id', '')}"
            if name in _ASIDE or _PAID.search(about):
                if name not in _EMPTY:
                    skipped, depth = name, 1
                continue
            if name == "a":
                inside = None
                if target := _target(attributes.get("href", ""), url):
                    around = tuple(f"{tag}.{first}" for tag, first in path[-4:])
                    inside = _Link(target, (*around, attributes.get("class", "").split(" ")[0]), headed=any(tag in _HEADINGS for tag, _ in path[-3:]))  # fmt: skip
                    links.append(inside)
            elif name in _HEADINGS and inside is not None:
                inside.headed = True
            if name not in _EMPTY and len(path) < 300:
                path.append((name, attributes.get("class", "").split(" ")[0]))
            continue
        if name == "a":
            inside = None
        at = next((index for index in range(len(path) - 1, -1, -1) if path[index][0] == name), -1)
        if at >= 0:
            del path[at:]
    return _list_of(links)


def _list_of(links: list[_Link]) -> list[Hit]:
    places: defaultdict[tuple[str, ...], list[_Link]] = defaultdict(list)
    for link in links:
        if len(one_line(" ".join(link.words))) >= 3:
            places[link.place].append(link)

    def weight(group: list[_Link]) -> float:
        words = sum(min(60, len(one_line(" ".join(link.words)))) for link in group) / len(group)
        return len({link.url for link in group}) * (3.0 if group[0].headed else 1.0) * words

    if not places:
        return []
    chosen = max(places.values(), key=weight)
    hits, seen = Hits(), set()
    results = {id(link) for link in chosen}
    for index, link in enumerate(links):
        if id(link) not in results or link.url in seen:
            continue
        seen.add(link.url)
        pieces: list[str] = []
        for other in links[index:]:
            if other is not link and id(other) in results:
                break
            if other is not link:
                pieces.append(" ".join(other.words))
            pieces += other.after
        text = max((one_line(piece) for piece in pieces), key=len, default="")
        hits.add(link.url, " ".join(link.words), text if len(text) >= 30 else "")
    return hits.found
