# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Catalogs that the user adds: finding something in them, and reading from them. See opds.py for their pages."""

from __future__ import annotations

import base64
import hashlib
import json
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from veil.addons.folio import opds
from veil.addons.folio.chapters import Chapter
from veil.addons.folio.fetching import Fetcher
from veil.addons.folio.library import Library
from veil.addons.folio.names import parse
from veil.addons.folio.online import Page, Stop, Update
from veil.addons.folio.schema import MAX_FEEDS, MAX_NAME, MAX_PAGES, MAX_PLACES, MAX_WORK_CHAPTERS
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.i18n import N, t
from veil.core.jobs import Job

MAX_FEED = 8 * 1024**2
MAX_BOOK = 2 * 1024**3
MAX_FEED_PAGES = 100
BOOK_TIME = 3600.0
WIDTH = 2200
LIST = "list:"  # The key of a work that is a whole list of a catalog.
_WORDS = "words:"  # An address with a gap for words.
_ASK = "ask:"  # The address of a page that describes such an address.
NO_CATALOG = N("There is no catalog at this address. Look for the word “OPDS” in the help of the site.")


def feed_id(url: str) -> str:
    """The same address has the same id again, so its works are found again, too."""
    return hashlib.sha256(url.encode()).hexdigest()[:16]


def _origin(url: str) -> tuple[str, str | None]:
    parts = urlsplit(url)
    return parts.scheme, parts.hostname


class Feeds:
    def __init__(
        self, context: AddonContext, library: Library, clock: Callable[[], float] = time.time
    ) -> None:
        self._context = context
        self._database = context.database
        self._library = library
        self._clock = clock
        self._fetcher = Fetcher(context)

    # --- The list of catalogs ---

    def all(self) -> list[dict[str, Any]]:
        rows = self._database.read("SELECT id, name, url, user FROM folio_feeds ORDER BY name COLLATE NOCASE")
        return [
            {"id": row["id"], "name": row["name"], "host": urlsplit(row["url"]).hostname, "user": row["user"],
             "url": row["url"]} for row in rows
        ]  # fmt: skip

    def row(self, feed: str) -> Any:
        rows = self._database.read("SELECT * FROM folio_feeds WHERE id = ?", feed)
        if not rows:
            raise Problem("This catalog is not there any more.", status=404)
        return rows[0]

    def save(self, url: str, name: str, user: str, password: str | None) -> str:
        """Add a catalog, or change the one with this address. It is opened once to see whether it works."""
        url = url.strip()
        url = url if "://" in url else f"https://{url}"
        if url.startswith("http://") or not opds.complete(url, url):
            raise Problem("Folio opens catalogs on the internet. Their address begins with https://")
        feed = feed_id(url)
        known = self._database.read("SELECT id FROM folio_feeds WHERE id = ?", feed)
        if not known and len(self.all()) >= MAX_FEEDS:
            raise Problem(t("Folio can hold up to {most} catalogs.", most=MAX_FEEDS))
        secret = self._context.get_secret(f"feed-{feed}") if password is None else password
        found = self._read(url, _login(url, user, secret), None)
        title = " ".join((name or found.title or urlsplit(url).hostname or "").split())[:MAX_NAME]
        self._context.set_secret(f"feed-{feed}", secret if user else "")
        self._database.write(
            "INSERT INTO folio_feeds VALUES (?, ?, ?, ?, ?) ON CONFLICT (id) DO UPDATE SET name = excluded.name,"
            " user = excluded.user", feed, title, url, user[:200], self._clock(),
        )  # fmt: skip
        return feed

    def remove(self, feed: str) -> None:
        """Remove a catalog. Works in the library and downloaded chapters stay."""
        self._database.write("DELETE FROM folio_feeds WHERE id = ?", feed)
        self._context.set_secret(f"feed-{feed}", "")
        self._database.write(
            "DELETE FROM folio_works WHERE origin = ? AND kept = 0 AND NOT EXISTS"
            " (SELECT 1 FROM folio_chapters c WHERE c.work = folio_works.id AND c.file <> '')", f"feed:{feed}",
        )  # fmt: skip

    def source(self, feed: str) -> FeedSource | None:
        rows = self._database.read("SELECT * FROM folio_feeds WHERE id = ?", feed)
        return FeedSource(self, rows[0]) if rows else None

    # --- Reading ---

    def login(self, row: Any) -> Callable[[str], Mapping[str, str]]:
        return _login(
            row["url"], row["user"], self._context.get_secret(f"feed-{row['id']}") if row["user"] else ""
        )

    def _read(self, url: str, login: Callable[[str], Mapping[str, str]], job: Stop) -> opds.Feed:
        answer = self._fetcher.read(url, login, MAX_FEED, job)
        try:
            return opds.read_feed(answer.body, answer.url)
        except opds.BadFeed as exc:
            raise Problem(NO_CATALOG, status=502) from exc

    def _place(self, feed: str, address: str) -> str:
        """Remember an address and return its id."""
        place = hashlib.sha256(f"{feed}\0{address}".encode()).hexdigest()[:24]
        self._database.write(
            "INSERT INTO folio_places VALUES (?, ?, ?, ?) ON CONFLICT (id) DO UPDATE SET used = excluded.used",
            place, feed, address, self._clock(),
        )  # fmt: skip
        return place

    def _address(self, feed: str, place: str) -> str:
        rows = self._database.read("SELECT address FROM folio_places WHERE id = ? AND feed = ?", place, feed)
        if not rows:
            raise Problem(
                "This part of the catalog is not known any more. Start again from its first page.", status=404
            )
        return str(rows[0]["address"])

    def browse(self, feed: str, place: str, words: str) -> dict[str, Any]:
        """Open a part of a catalog. Its books are works that Folio remembers for a while."""
        row = self.row(feed)
        login = self.login(row)
        address = self._address(feed, place) if place else str(row["url"])
        if words:
            address = self._search_address(address, words, login)
        elif address.startswith((_WORDS, _ASK)):
            raise Problem("Write what you are looking for.")
        found = self._read(address, login, None)
        search = (
            f"{_WORDS}{found.search}"
            if found.search
            else f"{_ASK}{found.search_page}"
            if found.search_page
            else ""
        )
        readable = [book for book in found.books if book.readable]
        with self._database.transaction():
            works = [self._visit(feed, book) for book in readable]
            result = {
                "name": row["name"], "title": found.title or row["name"],
                "folders": [
                    {"to": self._place(feed, folder.address), "title": folder.title, "about": folder.about,
                     "count": folder.count} for folder in found.folders
                ],
                "next": self._place(feed, found.next) if found.next else "",
                "search": self._place(feed, search) if search else "",
                "here": self._place(feed, found.address), "other": len(found.books) - len(readable),
            }  # fmt: skip
            self._database.write(
                "DELETE FROM folio_places WHERE id IN (SELECT id FROM folio_places ORDER BY used DESC LIMIT -1 OFFSET ?)",
                MAX_PLACES,
            )
            self._library.forget_visited()
            rows = [self._library.row(work) for work in works]
        return {**result, "works": self._library.public(rows)}

    def _search_address(self, address: str, words: str, login: Callable[[str], Mapping[str, str]]) -> str:
        if address.startswith(_ASK):
            answer = self._fetcher.read(address.removeprefix(_ASK), login, MAX_FEED)
            try:
                address = _WORDS + opds.read_search_page(answer.body, answer.url)
            except opds.BadFeed as exc:
                raise Problem("The search of this catalog does not work with Folio.", status=502) from exc
        if not address.startswith(_WORDS):
            raise Problem("This catalog has no search.")
        filled = opds.fill_in(address.removeprefix(_WORDS), words)
        if not opds.complete(filled, filled):
            raise Problem("The search of this catalog does not work with Folio.", status=502)
        return filled

    def _visit(self, feed: str, book: opds.Book) -> int:
        """Remember a single book as a work with one chapter."""
        work = self._library.work(f"feed:{feed}", book.key, book.title, kept=False)
        self._library.describe(work, _details(book))
        self._library.update_chapters(work, [_chapter(book, alone=True)], ordered=True)
        return work

    def keep_list(self, feed: str, place: str, job: Stop = None) -> int:
        """Put a whole list into the library as one series."""
        address = self._address(feed, place)
        row = self.row(feed)
        update = self.read_list(address, self.login(row), job)
        work = self._library.work(f"feed:{feed}", f"{LIST}{address}", str(update.details["title"]))
        self._library.keep(work, True)
        self._library.describe(work, update.details)
        self._library.update_chapters(work, update.chapters, ordered=update.ordered)
        return work

    def read_list(self, address: str, login: Callable[[str], Mapping[str, str]], job: Stop) -> Update:
        """Read a list with all of its pages."""
        title, books, seen = "", list[opds.Book](), set[str]()
        while (
            address and address not in seen and len(seen) < MAX_FEED_PAGES and len(books) < MAX_WORK_CHAPTERS
        ):
            seen.add(address)
            feed = self._read(address, login, job)
            title = title or feed.title
            books += [book for book in feed.books if book.readable]
            address = feed.next
            if job:
                job.check()
        if not books:
            raise Problem("There is nothing in this list that Folio can open.")
        details = {**_details(books[0]), "title": title or books[0].title, "about": "", "link": ""}
        return Update(details, [_chapter(book) for book in books])

    @property
    def fetcher(self) -> Fetcher:
        return self._fetcher


def _login(url: str, user: str, password: str) -> Callable[[str], Mapping[str, str]]:
    """The name and password only go to the site of the catalog itself, also after a redirect."""
    token = base64.b64encode(f"{user}:{password}".encode()).decode()

    def headers(address: str) -> Mapping[str, str]:
        usual = {"User-Agent": "Veil", "Accept": "*/*", "Accept-Encoding": "gzip"}
        return (
            {**usual, "Authorization": f"Basic {token}"}
            if user and _origin(address) == _origin(url)
            else usual
        )

    return headers


def _details(book: opds.Book) -> dict[str, Any]:
    return {
        "title": book.title, "people": book.people, "tags": book.tags, "about": book.about,
        "cover": book.cover, "link": book.link,
    }  # fmt: skip


def _chapter(book: opds.Book, alone: bool = False) -> Chapter:
    name = parse(book.title)
    ways = {
        "file": book.file,
        "kind": book.kind,
        "stream": book.stream,
        "manifest": book.manifest,
        "count": book.pages,
    }
    return Chapter(
        key=book.key, title="" if alone else name.title if name.number is not None else book.title, language=book.language, published=book.published,
        number=None if alone else book.number if book.number is not None else name.number,
        volume=None if alone else name.volume, pages=book.pages, link=book.link,
        extra=json.dumps({key: value for key, value in ways.items() if value}),
    )  # fmt: skip


class FeedSource:
    """Works from one catalog."""

    def __init__(self, feeds: Feeds, row: Any) -> None:
        self._feeds = feeds
        self._login = feeds.login(row)
        self.name = str(row["name"])

    def update(self, work: Any, job: Stop) -> Update | None:
        if not work["key"].startswith(LIST):
            return None  # A single book does not get new chapters.
        return self._feeds.read_list(work["key"].removeprefix(LIST), self._login, job)

    @staticmethod
    def _ways(chapter: Any) -> dict[str, Any]:
        found = json.loads(chapter["extra"] or "{}")
        return found if isinstance(found, dict) else {}

    def pages(self, chapter: Any, job: Stop) -> list[Page]:
        ways = self._ways(chapter)
        if ways.get("stream") and ways.get("count"):
            count = min(int(ways["count"]), MAX_PAGES)
            return [Page(opds.page_of(ways["stream"], at, WIDTH)) for at in range(count)]
        if ways.get("manifest"):
            answer = self._feeds.fetcher.read(ways["manifest"], self._login, MAX_FEED, job)
            try:
                return [Page(address) for address in opds.read_manifest(answer.body, answer.url)[:MAX_PAGES]]
            except opds.BadFeed as exc:
                raise Problem("This book has no pages that Folio can show.", status=502) from exc
        raise Problem("This catalog only has whole files. Download the chapter first, then you can read it.",
                      status=409, code="download_first")  # fmt: skip

    def picture(self, chapter: Any, page: Page, path: Path, job: Stop) -> None:
        self._feeds.fetcher.picture(page.url, self._login, path, job)

    def cover(self, work: Any, path: Path) -> None:
        self._feeds.fetcher.picture(work["cover"], self._login, path)

    def file(self, chapter: Any) -> str:
        ways = self._ways(chapter)
        return str(ways["kind"]) if ways.get("file") and ways.get("kind") in {"zip", "pdf"} else ""

    def save(self, chapter: Any, path: Path, job: Job) -> None:
        address = str(self._ways(chapter)["file"])
        self._feeds.fetcher.save(
            address, lambda url: {**self._login(url), "Accept-Encoding": "identity"}, path, MAX_BOOK,
            job=job, timeout=BOOK_TIME, check=lambda head: head.startswith((b"PK\x03\x04", b"%PDF-")),
        )  # fmt: skip
