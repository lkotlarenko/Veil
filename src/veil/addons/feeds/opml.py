# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Lists of feeds as all readers exchange them."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import Any
from xml.etree import ElementTree
from xml.etree.ElementTree import Element

from veil.addons.feeds.reading import web_address
from veil.core.errors import Problem
from veil.core.glances import one_line
from veil.core.xml import BadXml, read_xml

MAX_FILE = 4 * 1024**2


@dataclass(frozen=True)
class Listed:
    address: str
    title: str
    folder: str


def read_opml(data: bytes) -> list[Listed]:
    try:
        root = read_xml(data.lstrip())
    except BadXml as exc:
        raise Problem("This is no list of feeds. Export your feeds as OPML in the other reader.") from exc
    body = root.find("body")
    found = {one.address: one for one in _inside(body, "")} if root.tag == "opml" and body is not None else {}
    if not found:
        raise Problem("There are no feeds in this file.")
    return list(found.values())


def _inside(part: Element, folder: str) -> Iterator[Listed]:
    for one in part.findall("outline"):
        name = one_line(one.get("title") or one.get("text") or "")[:400]
        if address := web_address(one.get("xmlUrl")):
            yield Listed(address, name, folder)
        else:
            yield from _inside(one, folder or name)  # Veil has one level of folders.


def write_opml(feeds: Sequence[dict[str, Any]], folders: Sequence[dict[str, Any]]) -> bytes:
    root = ElementTree.Element("opml", version="2.0")
    ElementTree.SubElement(ElementTree.SubElement(root, "head"), "title").text = "Veil"
    body = ElementTree.SubElement(root, "body")
    places = {None: body, **{one["id"]: ElementTree.SubElement(body, "outline", text=_clean(one["name"]), title=_clean(one["name"])) for one in folders}}  # fmt: skip
    for feed in feeds:
        about = {"type": "rss", "text": _clean(feed["title"]), "title": _clean(feed["title"]), "xmlUrl": feed["address"]}  # fmt: skip
        ElementTree.SubElement(places[feed["folder"]], "outline", {**about, **({"htmlUrl": feed["site"]} if feed["site"] else {})})  # fmt: skip
    ElementTree.indent(root)
    written: bytes = ElementTree.tostring(root, encoding="utf-8")
    return b'<?xml version="1.0" encoding="UTF-8"?>\n' + written


def _clean(text: str) -> str:
    return one_line(text)
