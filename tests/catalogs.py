# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A made-up site with catalogs in both versions of OPDS."""

from __future__ import annotations

import base64
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from tests.comics import UPRIGHT, cbz, pdf
from tests.files import picture
from tests.helpers import Answer, FakeWeb, Seen

HOST = "books.example"
ROOT = f"https://{HOST}/opds"
LOGIN = "Basic " + base64.b64encode(b"reader:pass").decode()
_NAMES = (
    'xmlns="http://www.w3.org/2005/Atom" xmlns:pse="http://vaemendis.net/opds-pse/ns"'
    ' xmlns:dc="http://purl.org/dc/terms/"'
)
BUY = "http://opds-spec.org/acquisition"


def link(rel: str, href: str, media_type: str = "", more: str = "") -> str:
    return f'<link rel="{rel}" href="{href}" type="{media_type}" {more}/>'


def folder(title: str, href: str) -> str:
    kind = "application/atom+xml;profile=opds-catalog"
    return f"<entry><title>{title}</title><id>{href}</id>{link('subsection', href, kind)}<content>All of it</content></entry>"


def book(number: int, *links: str) -> str:
    return (
        f"<entry><title>Moon Garden {number}</title><id>urn:moon:{number}</id><author><name>A. Writer</name></author>"
        f"<dc:language>en</dc:language><dc:issued>2024-02-0{number}</dc:issued>"
        f"<summary type='html'>&lt;p&gt;Part {number} &amp;amp; more&lt;/p&gt;&lt;script&gt;x()&lt;/script&gt;</summary>"
        f"{link('http://opds-spec.org/image/thumbnail', f'/cover/{number}.png', 'image/png')}{''.join(links)}</entry>"
    )


def feed(title: str, *parts: str) -> bytes:
    return f'<?xml version="1.0" encoding="utf-8"?><feed {_NAMES}><title>{title}</title>{"".join(parts)}</feed>'.encode()


def stream(number: int, count: int = 3) -> str:
    more = f'pse:count="{count}"'
    return link(
        "http://vaemendis.net/opds-pse/stream",
        f"/stream/{number}/{{pageNumber}}?w={{maxWidth}}",
        "image/jpeg",
        more,
    )


def file(number: int, media_type: str = "application/vnd.comicbook+zip") -> str:
    return link(BUY, f"/file/{number}.cbz", media_type)


class Catalog:
    """Set ``books`` to change what the site has. ``locked`` asks for a name and password."""

    def __init__(self, web: FakeWeb, folder_for_files: Path) -> None:
        self.web = web
        self.books: Sequence[int] = (1, 2, 3)
        self.locked = False
        self.asked: list[str] = []
        self._files = folder_for_files
        web.pages[HOST] = self.answer

    def answer(self, seen: Seen) -> Answer:
        self.asked.append(seen.path)
        if self.locked and seen.headers.get("Authorization") != LOGIN:
            return Answer(401, {"WWW-Authenticate": "Basic"})
        parts = urlsplit(seen.path)
        page = {name: values[0] for name, values in parse_qs(parts.query).items()}
        path = parts.path
        if path == "/opds":
            return Answer(body=feed(
                "Test Library", folder("All series", "/series"), folder("Files only", "/files"),
                link("search", "/describe", "application/opensearchdescription+xml"),
            ))  # fmt: skip
        if path == "/describe":
            return Answer(body=(
                b'<OpenSearchDescription xmlns="http://a9.com/-/spec/opensearch/1.1/">'
                b'<Url type="application/atom+xml" template="/find?q={searchTerms}"/></OpenSearchDescription>'
            ))  # fmt: skip
        if path == "/find":
            found = [number for number in self.books if page["q"] in f"moon garden {number}"]
            return Answer(
                body=feed(f"Results for {page['q']}", *(book(number, stream(number)) for number in found))
            )
        if path == "/series":  # Two on each page.
            start = int(page.get("from", 0))
            more = (
                link("next", f"/series?from={start + 2}", "application/atom+xml")
                if start + 2 < len(self.books)
                else ""
            )
            shown = self.books[start : start + 2]
            return Answer(
                body=feed(
                    "Moon Garden", more, *(book(number, stream(number), file(number)) for number in shown)
                )
            )
        if path == "/files":
            return Answer(body=feed(
                "Files", book(1, file(1)), book(2, link(BUY, "/file/2.pdf", "application/pdf")),
                book(3, link(BUY, "/file/3.epub", "application/epub+zip")),
                book(4, link(f"{BUY}/buy", "/shop/4", "text/html")),
            ))  # fmt: skip
        if path.startswith("/cover/"):
            return Answer(200, {"Content-Type": "image/png"}, picture(int(Path(path).stem), *UPRIGHT))
        if path.startswith("/stream/"):
            _, _, number, at = path.split("/")
            return Answer(200, {"Content-Type": "image/png"}, picture(int(number) * 10 + int(at), *UPRIGHT))
        if path.startswith("/file/"):
            made = (
                pdf(self._files / "b.pdf", 2)
                if path.endswith(".pdf")
                else cbz(self._files / "b.cbz", [UPRIGHT] * 4)
            )
            return Answer(200, {"Content-Type": "application/octet-stream"}, made.read_bytes())
        return Answer(404)


def json_feed() -> dict[str, Any]:
    """A catalog in version 2.0."""
    return {
        "metadata": {"title": {"en": "New Library", "de": "Neue Bibliothek"}},
        "links": [
            {"rel": "self", "href": "/v2", "type": "application/opds+json"},
            {"rel": "search", "href": "/v2/find{?query,author}", "type": "application/opds+json", "templated": True},
            {"rel": ["next"], "href": "/v2?page=2"},
        ],
        "navigation": [{"title": "Everything", "href": "all", "type": "application/opds+json"}],
        "groups": [
            {"metadata": {"title": "Picked"}, "links": [{"rel": "self", "href": "/v2/picked"}], "publications": []}
        ],
        "publications": [{
            "metadata": {
                "title": "Moon Garden 4", "identifier": "urn:moon:4", "author": [{"name": "A. Writer"}, "B. Artist"],
                "belongsTo": {"series": {"name": "Moon Garden", "position": 4}}, "numberOfPages": 2,
                "subject": [{"name": "Night"}, "Quiet"], "language": ["en"], "published": "2024-03-01T10:00:00Z",
            },
            "links": [
                {"rel": "self", "href": "/v2/4", "type": "application/divina+json"},
                {"rel": "http://opds-spec.org/acquisition", "href": "/file/4.cbz", "type": "application/vnd.comicbook+zip"},
            ],
            "images": [{"href": "/cover/5.png", "width": 900}, {"href": "/cover/4.png", "width": 200}],
        }],
    }  # fmt: skip


def manifest() -> bytes:
    return json.dumps({"metadata": {"title": "Moon Garden 4"}, "readingOrder": [
        {"href": "/stream/4/0", "type": "image/png"}, {"href": "/stream/4/1", "type": "image/png"},
    ]}).encode()  # fmt: skip
