# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""EPUB: a ZIP file with web pages. Nothing is ever unpacked to the disk, and names inside of it are only texts."""

from __future__ import annotations

import posixpath
import zipfile
import zlib
from collections.abc import Callable
from typing import BinaryIO
from urllib.parse import unquote
from xml.etree.ElementTree import Element

from veil.addons.books.formats.common import (  # fmt: skip
    MAX_PART,
    MAX_PICTURE,
    MAX_SECTIONS,
    MAX_TEXT,
    About,
    Book,
    Section,
    number_of,
    year_of,
)
from veil.core.media.picture_worker import Refused
from veil.core.text.css import Sheet
from veil.core.text.html_reader import HtmlReader, as_html
from veil.core.text.plain_reader import decode
from veil.core.xml import BadXml, read_xml

MAX_ENTRIES = 20_000
MAX_SHEETS = 20
OUTSIDE = ("http:", "https:", "mailto:")
# Fonts that are only mixed up are no protection: the text is there without them.
MIXED_FONTS = ("http://www.idpf.org/2008/embedding", "http://ns.adobe.com/pdf/enc#RC")


def local(element: Element) -> str:
    """The name of an element without its namespace."""
    return element.tag.rpartition("}")[2] if isinstance(element.tag, str) else ""


def found(root: Element, name: str) -> list[Element]:
    return [element for element in root.iter() if local(element) == name]


def text_of(element: Element | None) -> str:
    return "" if element is None else "".join(element.itertext()).strip()


class Epub:
    def __init__(self, file: BinaryIO) -> None:
        try:
            self._archive = zipfile.ZipFile(file)
        except (zipfile.BadZipFile, ValueError) as exc:
            raise Refused("broken") from exc
        entries = self._archive.infolist()
        if len(entries) > MAX_ENTRIES:
            raise Refused("crowded")
        self._entries = {entry.filename.replace("\\", "/"): entry for entry in entries}
        self._small = {name.lower(): name for name in self._entries}
        self._left = MAX_TEXT
        self._sheets: dict[str, str] = {}

    def _find(self, name: str) -> zipfile.ZipInfo | None:
        """Some books do not care about capital letters."""
        return self._entries.get(name) or self._entries.get(self._small.get(name.lower(), ""))

    def part(self, name: str, limit: int = MAX_PART) -> bytes | None:
        """Read one part. What it announces about its size is not trusted."""
        entry = self._find(name)
        if entry is None:
            return None
        if entry.flag_bits & 1:
            raise Refused("locked")
        if entry.compress_type not in {zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED}:
            raise Refused("packed")
        try:
            with self._archive.open(entry) as part:
                data = part.read(limit + 1)
        except (zipfile.BadZipFile, zlib.error, EOFError, OSError) as exc:
            raise Refused("broken") from exc
        if len(data) > limit:
            raise Refused("large")
        return data

    def _text(self, name: str) -> bytes | None:
        data = self.part(name)
        self._left -= len(data or b"")
        if self._left < 0:
            raise Refused("large")
        return data

    def _tree(self, name: str) -> Element | None:
        data = self._text(name)
        if data is None:
            return None
        try:
            return read_xml(data, may_name_type=True)
        except BadXml:
            return None

    def _check_protection(self, needed: set[str]) -> None:
        """A shop locks the texts of a book. Veil does not get around that, and says so."""
        listing = self._tree("META-INF/encryption.xml")
        for entry in found(listing, "EncryptedData") if listing is not None else ():
            method = next(
                (item.get("Algorithm", "") for item in entry if local(item) == "EncryptionMethod"), ""
            )
            names = {unquote(item.get("URI", "")).lstrip("/") for item in found(entry, "CipherReference")}
            if method not in MIXED_FONTS and names & needed:
                raise Refused("protected")

    def read(self) -> Book:
        box = self._tree("META-INF/container.xml")
        roots = [item.get("full-path", "") for item in found(box, "rootfile")] if box is not None else []
        name = next((root for root in roots if self._find(root)), "") or next((entry for entry in self._entries if entry.lower().endswith(".opf")), "")  # fmt: skip
        package = self._tree(name) if name else None
        if package is None:
            raise Refused("broken")
        folder = posixpath.dirname(name)

        def full(address: str) -> str:
            return posixpath.normpath(posixpath.join(folder, unquote(address.partition("#")[0]))).lstrip("/")

        items = {item.get("id", ""): item for item in found(package, "item")}
        order = [full(items[ref.get("idref", "")].get("href", "")) for ref in found(package, "itemref") if ref.get("idref", "") in items][:MAX_SECTIONS]  # fmt: skip
        if not order:
            raise Refused("empty")
        self._check_protection(set(order) | {name})
        about = self._about(package)
        book = Book(about, pictures=lambda key: self.part(key, MAX_PICTURE) or b"")
        book.cover = self._cover(package, items, full)
        for file in dict.fromkeys(order):
            data = self._text(file)
            if data is None:
                continue
            section = self._section(file, data)
            if section.blocks:
                book.sections.append(section)
        book.contents = self._contents(package, items, full)
        return book

    def _section(self, file: str, data: bytes) -> Section:
        folder = posixpath.dirname(file)
        text = decode(data)

        def full(address: str) -> str:
            path, mark, name = address.partition("#")
            path = posixpath.normpath(posixpath.join(folder, unquote(path))).lstrip("/") if path else file
            return f"{path}{mark}{unquote(name)}"

        def picture(address: str) -> str:
            if ":" in address.partition("/")[0]:
                return ""  # On the internet, or inside of the address itself.
            name = full(address.partition("#")[0])
            return name if self._find(name) else ""

        def link(address: str) -> str:
            if address.lower().startswith(OUTSIDE):
                return address[:2000]
            return "" if ":" in address.partition("/")[0].partition("#")[0] else full(address)

        sheet = Sheet()
        head = text[: text.find("<body")] if "<body" in text else ""
        for address in self._linked(head):
            name = full(address)
            if name not in self._sheets and len(self._sheets) < 200:
                self._sheets[name] = decode(self._text(name) or b"")
            sheet.read(self._sheets.get(name, ""))
        begin = head.find("<style")
        if begin >= 0:
            sheet.read(head[head.find(">", begin) + 1 : head.find("</style", begin)])
        told = HtmlReader(picture, link, sheet).read(as_html(text))
        return Section(told.blocks, file, told.title)

    @staticmethod
    def _linked(head: str) -> list[str]:
        from veil.core.markup import tokens

        return [attributes["href"] for kind, name, attributes in tokens(head) if kind == "start" and name == "link" and "stylesheet" in attributes.get("rel", "") and attributes.get("href")][:MAX_SHEETS]  # fmt: skip

    def _about(self, package: Element) -> About:
        def first(name: str) -> str:
            return next((text for item in found(package, name) if (text := text_of(item))), "")

        metas = found(package, "meta")
        named = {item.get("name", ""): item.get("content", "") for item in metas if item.get("name")}
        about = About(
            title=first("title"), language=first("language"), publisher=first("publisher"), year=year_of(first("date")),
            series=named.get("calibre:series", ""), place=number_of(named.get("calibre:series_index", "")),
        )  # fmt: skip
        # Others wrote it, too, but only authors are named on the cover.
        roles = {item.get("refines", "").lstrip("#"): text_of(item) for item in metas if item.get("property") == "role"}  # fmt: skip
        makers = [(text_of(item), next((value for key, value in item.attrib.items() if key.endswith("role")), "") or roles.get(item.get("id", ""), "")) for item in found(package, "creator")]  # fmt: skip
        about.authors = [name for name, role in makers if role in {"", "aut"}] or [name for name, _ in makers]
        for item in metas:
            if item.get("property") == "belongs-to-collection" and not about.series:
                about.series = text_of(item)
                number = next((text_of(more) for more in metas if more.get("property") == "group-position" and more.get("refines") == f"#{item.get('id')}"), "")  # fmt: skip
                about.place = number_of(number)
        if text := first("description"):
            from veil.core.text.blocks import plain_text

            about.about = plain_text(HtmlReader(lambda _: "", lambda _: "").read(text).blocks)
        return about

    def _cover(self, package: Element, items: dict[str, Element], full: Callable[[str], str]) -> str:
        chosen = next((item for item in items.values() if "cover-image" in item.get("properties", "").split()), None)  # fmt: skip
        if chosen is None:
            key = next((item.get("content", "") for item in found(package, "meta") if item.get("name") == "cover"), "")  # fmt: skip
            chosen = items.get(key)
        if chosen is None or not chosen.get("media-type", "").startswith("image/"):
            chosen = next((item for key, item in items.items() if "cover" in key.lower() and item.get("media-type", "").startswith("image/")), None)  # fmt: skip
        return full(chosen.get("href", "")) if chosen is not None else ""

    def _contents(
        self, package: Element, items: dict[str, Element], full: Callable[[str], str]
    ) -> list[tuple[int, str, str]]:
        """Return the contents from the new way to write them, or from the old one."""
        page = next((item for item in items.values() if "nav" in item.get("properties", "").split()), None)
        if page is not None:
            file = full(page.get("href", ""))
            tree = self._tree(file)
            if tree is not None:
                lists = found(tree, "nav")
                main = next((item for item in lists if any(key.endswith("type") and "toc" in value for key, value in item.attrib.items())), lists[0] if lists else None)  # fmt: skip
                if main is not None and (entries := self._list(main, posixpath.dirname(file), -1)):
                    return entries
        spine = next(iter(found(package, "spine")), None)
        old = items.get(spine.get("toc", "")) if spine is not None else None
        old = old if old is not None else next((item for item in items.values() if item.get("media-type") == "application/x-dtbncx+xml"), None)  # fmt: skip
        if old is None:
            return []
        file = full(old.get("href", ""))
        tree = self._tree(file)
        entries = []
        if tree is not None:
            points = next(iter(found(tree, "navMap")), None)
            waiting = [(0, item) for item in reversed(list(points if points is not None else ())) if local(item) == "navPoint"]  # fmt: skip
            while waiting:
                depth, point = waiting.pop()
                label = next((item for item in point if local(item) == "navLabel"), None)
                target = next((item.get("src", "") for item in point if local(item) == "content"), "")
                entries.append((depth, text_of(label), self._joined(posixpath.dirname(file), target)))
                waiting += [(depth + 1, item) for item in reversed(list(point)) if local(item) == "navPoint"]
        return entries

    @staticmethod
    def _joined(folder: str, address: str) -> str:
        path, mark, name = address.partition("#")
        return f"{posixpath.normpath(posixpath.join(folder, unquote(path))).lstrip('/')}{mark}{unquote(name)}"

    def _list(self, element: Element, folder: str, depth: int) -> list[tuple[int, str, str]]:
        entries = []
        for item in element:
            name = local(item)
            if name in {"a", "span"} and depth >= 0:
                entries.append((depth, text_of(item), self._joined(folder, item.get("href", "")) if item.get("href") else ""))  # fmt: skip
            elif name in {"ol", "ul", "li"}:
                entries += self._list(item, folder, depth + (name in {"ol", "ul"}))
        return entries
