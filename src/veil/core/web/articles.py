# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Finds the text of an article in a web page, without the menus and lists around it."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from veil.core.markup import tokens
from veil.core.text.blocks import plain_text
from veil.core.text.html_reader import HtmlReader
from veil.core.web.links import web_address

_EMPTY = {"br", "hr", "img", "input", "link", "meta", "col", "wbr", "area", "base", "embed", "source", "track", "param"}  # fmt: skip
_LEFT_OUT = {"nav", "footer", "aside", "form", "script", "style", "noscript", "template", "iframe", "button", "dialog", "svg", "select", "textarea"}  # fmt: skip
_KEPT = ("href", "src", "alt", "width", "height", "colspan", "rowspan", "start", "align", "data-src")
_HOLDERS = {"article", "main", "section", "div", "td", "body"}
_TEXT = {"p", "pre", "blockquote", "li", "h2", "h3", "figcaption"}
_UNLIKELY = ("comment", "sidebar", "related", "share", "social", "newsletter", "promo", "advert", "cookie", "breadcrumb", "pagination")  # fmt: skip
MAX_DEPTH = 300
ENOUGH = 250  # Characters. An element with less text is no article.


@dataclass
class _Part:
    tag: str
    begins: int  # Where its content begins among the pieces.
    score: float = 0
    texts: int = 0
    linked: int = 0


def _escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def main_part(html: str) -> str:
    """Return the HTML of the element that holds most of the running text. It is as little to be trusted as before."""
    pieces: list[str] = []
    path: list[_Part] = []
    best = (0.0, 0, 0)
    hidden, inside = "", 0
    for kind, name, attributes in tokens(html):
        if hidden:
            inside += (kind == "start" and name == hidden) - (kind == "end" and name == hidden)
            hidden = hidden if inside else ""
            continue
        if kind == "text":
            pieces.append(_escape(name))
            if (size := len(name.strip())) and path:
                _count(path, size)
            continue
        if kind == "start":
            about = f"{attributes.get('class', '')} {attributes.get('id', '')}".lower()
            unlikely = name in {"div", "section", "ul"} and any(word in about for word in _UNLIKELY)
            if name in _LEFT_OUT or unlikely or "hidden" in attributes:
                hidden, inside = name, 1
                continue
            if (
                name == "img"
                and not attributes.get("src", "").startswith("http")
                and attributes.get("data-src")
            ):
                attributes = {**attributes, "src": attributes["data-src"]}  # Loaded by a script otherwise.
            kept = "".join(f' {key}="{_escape(attributes[key])}"' for key in _KEPT if key in attributes)
            pieces.append(f"<{name}{kept}>")
            if name not in _EMPTY and len(path) < MAX_DEPTH:
                path.append(_Part(name, len(pieces)))
            continue
        at = next((index for index in range(len(path) - 1, -1, -1) if path[index].tag == name), -1)
        if at < 0:
            continue
        for part in reversed(path[at:]):
            best = max(best, _weigh(part, len(pieces)))
        del path[at:]
        pieces.append(f"</{name}>")
    for part in path:
        best = max(best, _weigh(part, len(pieces)))
    _, begins, ends = best
    return "".join(pieces[begins:ends] if ends else pieces)


def _count(path: list[_Part], size: int) -> None:
    """A text speaks for the element around its paragraph, and a little for the ones further out."""
    linked = any(part.tag == "a" for part in path[-4:])
    holder = next((index for index in range(len(path) - 1, -1, -1) if path[index].tag in _HOLDERS), -1)
    running = any(part.tag in _TEXT for part in path[holder + 1 :])
    share = 1.0
    for part in reversed(path[: holder + 1]):
        if part.tag in _HOLDERS:
            part.texts += size
            part.linked += size if linked else 0
            part.score += share * size * (1.0 if running else 0.2) * (0 if linked else 1)
            share *= 0.85


def _weigh(part: _Part, ends: int) -> tuple[float, int, int]:
    if part.tag not in _HOLDERS or part.texts < ENOUGH:
        return 0.0, 0, 0
    factor = {"article": 1.6, "main": 1.3, "body": 0.7}.get(part.tag, 1.0)
    return part.score * factor * (1 - part.linked / part.texts), part.begins, ends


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


_CHARSET = re.compile(rb"<meta[^>]{0,300}charset\s*=\s*[\"']?\s*([A-Za-z0-9_-]{2,30})", re.IGNORECASE)


def decoded(data: bytes, charset: str) -> str:
    """The text of a web page, in the way of writing that it names."""
    named = _CHARSET.search(data[:4096])
    for name in (charset, named[1].decode() if named else "", "utf-8"):
        try:
            if name:
                return data.decode(name)
        except (LookupError, UnicodeDecodeError):
            continue
    return data.decode("utf-8", "replace")
