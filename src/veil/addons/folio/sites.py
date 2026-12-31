# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Reading from sites with extensions: looking around, chapters, and their pages."""

from __future__ import annotations

import hashlib
import json
import shutil
import threading
import zipfile
import zlib
from collections import OrderedDict
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from veil.addons.folio import packages
from veil.addons.folio.chapters import Chapter
from veil.addons.folio.engine import STUCK, Outcome
from veil.addons.folio.extensions import Extensions
from veil.addons.folio.fetching import MAX_PICTURE
from veil.addons.folio.library import Library
from veil.addons.folio.online import Page, Stop, Update
from veil.addons.folio.schema import MAX_PAGES, MAX_WORK_CHAPTERS, MODES
from veil.core.amounts import is_number
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.job import Job
from veil.core.media.cache import PictureCache
from veil.core.media_types import picture_type
from veil.security.files import private_folder

MAX_KEY = 4000
MAX_REQUESTS = 5000
MAX_MADE = 256 * 1024**2  # Pages that extensions made themselves.
MAX_ENTRIES = 300
MAX_SECTIONS = 40
MAX_NOTE = 200_000
MAX_ARCHIVE = 256 * 1024**2
KEPT_ARCHIVES = 3
_STATES = ("", "ongoing", "completed", "cancelled", "hiatus")
_MODES = ("", "ltr", "rtl", "strip", "strip")


class Sites:
    def __init__(self, context: AddonContext, library: Library, extensions: Extensions) -> None:
        self._context = context
        self._library = library
        self.extensions = extensions
        self.made = PictureCache(context.cache / "made", MAX_MADE)
        self._requests: OrderedDict[tuple[str, str], dict[str, Any]] = OrderedDict()
        self._lock = threading.Lock()
        self._unpacking = threading.Lock()

    # --- Looking around ---

    def about(self, extension: str) -> dict[str, Any]:
        """What a site offers. An extension may have to ask the site for it."""
        row = self.extensions.row(extension)
        about = json.loads(row["about"])
        return {
            "id": row["id"], "name": row["name"], "version": row["version"], "url": about["url"],
            "languages": about["languages"], "rating": about["rating"], "home": "get_home" in about["can"],
            "search": "get_search_manga_list" in about["can"], "hides_filters": about["hides_filters"],
            "listings": self.extensions.listings(extension, about), "filters": self.extensions.filters(extension, about),
            "settings": bool(about["settings"] or about["choose"] or about["urls"] or "get_settings" in about["can"]),
        }  # fmt: skip

    def browse(self, extension: str, wanted: Mapping[str, Any], job: Job | None = None, most: int = MAX_ENTRIES) -> dict[str, Any]:  # fmt: skip
        """Return the works of a search or a list of a site, up to ``most``."""
        row = self.extensions.row(extension)
        about = json.loads(row["about"])
        number = wanted.get("page")
        page = number if type(number) is int and 0 < number < 100_000 else 1
        words = str(wanted.get("words") or "")[:300].strip()
        if wanted.get("listing"):
            for listing in self.extensions.listings(extension, about):
                if listing["id"] == wanted["listing"]:
                    found = self._ask(extension, {"do": "list", "listing": listing, "page": page})
                    return self._shown(extension, found)
            raise Problem("This list no longer exists.", status=404)
        linked = words.startswith("https://") and "handle_deep_link" in about["can"]
        if linked and (work := self._by_address(extension, words)):
            return {"works": self._library.public([self._library.row(work)]), "more": False}
        filters = _values(self.extensions.filters(extension, about), wanted.get("filters"))
        return self._shown(
            extension,
            self._ask(extension, {"do": "search", "words": words, "page": page, "filters": filters}, job),
            most,
        )

    def _ask(self, extension: str, task: Mapping[str, Any], job: Job | None = None) -> dict[str, Any]:
        found = self.extensions.run(extension, task, job=job).result
        if not isinstance(found, dict):
            raise Problem(STUCK, status=502)
        self._remember(extension, found.get("covers"))
        return found

    def _shown(self, extension: str, found: Mapping[str, Any], most: int = MAX_ENTRIES) -> dict[str, Any]:
        entries = _entries(found.get("entries"))
        works = self._visit(extension, entries[:most])
        return {"works": works, "more": bool(works) and (found.get("more") is True or len(entries) > most)}

    def _visit(self, extension: str, entries: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
        """Remember works for a while, and describe them for the page."""
        with self._context.database.transaction():
            ids = []
            for entry in entries:
                details = _details(entry)
                work = self._library.work(f"ext:{extension}", entry["key"], details["title"], kept=False)
                self._library.describe(work, details)
                ids.append(work)
            self._library.forget_visited()
            rows = [self._library.row(work) for work in dict.fromkeys(ids)]
        return self._library.public(rows)

    def home(self, extension: str) -> list[dict[str, Any]]:
        """The start page of a site, in parts that the page knows how to show."""
        found = self._ask(extension, {"do": "home"})
        parts = found.get("components")
        listings = {item["id"] for item in self.about(extension)["listings"]}
        shown = []
        for part in parts[:MAX_SECTIONS] if isinstance(parts, list) else []:
            section = self._section(extension, part, listings)
            if section["works"] or section["links"]:
                shown.append(section)
        return shown

    def _section(self, extension: str, part: Mapping[str, Any], listings: set[str]) -> dict[str, Any]:
        value = part["value"]
        entries: list[Any] = []
        links: list[dict[str, Any]] = []
        for item in value.get("entries") or []:
            entries.append(item.get("manga", item) if isinstance(item, dict) else None)
        for item in value.get("links") or []:
            target = item.get("value") or {}
            title = packages.text(item.get("title"))
            if target.get("type") == "manga":
                entries.append(target["manga"])
            elif target.get("type") == "listing" and str(target["listing"]["id"]) in listings:
                links.append({"title": title, "listing": str(target["listing"]["id"])})
            elif target.get("type") == "url" and (address := packages.web_address(target["url"])):
                links.append({"title": title, "url": address})
        for item in (value.get("filters") or [])[:50]:
            chosen = _loose(item.get("values"))
            if chosen:
                links.append({"title": packages.text(item.get("title")), "filters": chosen})
        listing = value.get("listing")
        return {
            "title": packages.text(part.get("title")), "text": packages.text(part.get("subtitle")),
            "works": self._visit(extension, _entries(entries)), "links": [link for link in links if link["title"]][:100],
            "listing": str(listing["id"]) if isinstance(listing, dict) and str(listing["id"]) in listings else "",
            "numbered": value.get("ranking") is True,
        }  # fmt: skip

    def _by_address(self, extension: str, address: str) -> int:
        """Return the work that a web address belongs to, or 0."""
        found = self.extensions.run(extension, {"do": "link", "url": address}).result
        key = found.get("work") if isinstance(found, dict) else None
        if not isinstance(key, str) or not 0 < len(key) <= MAX_KEY:
            return 0
        work = self._library.work(f"ext:{extension}", key, "", kept=False)
        row = self._library.row(work)
        if update := ExtensionSource(self, extension, "").update(row, None):
            self._library.describe(work, update.details)
            self._library.update_chapters(work, update.chapters, ordered=update.ordered)
        return work

    # --- Requests for pictures ---

    def _remember(self, extension: str, covers: object) -> None:
        if not isinstance(covers, dict):
            return
        with self._lock:
            for url, request in covers.items():
                self._requests[extension, url] = request
                self._requests.move_to_end((extension, url))
            while len(self._requests) > MAX_REQUESTS:
                self._requests.popitem(last=False)

    def request_for(self, extension: str, url: str, can: Sequence[str]) -> dict[str, Any]:
        """Return how the extension wants a cover to be asked for."""
        with self._lock:
            known = self._requests.get((extension, url))
        if known is None and "get_image_request" in can:
            self._remember(
                extension, self.extensions.run(extension, {"do": "requests", "urls": [url]}).result
            )
            with self._lock:
                known = self._requests.get((extension, url))
        return known or {"url": url, "headers": {}}

    @contextmanager
    def archive(self, extension: str, url: str, headers: Mapping[str, str], job: Stop) -> Iterator[Path]:
        """Lend an archive with several pages in it. The last ones stay for the next pages."""
        folder = private_folder(self._context.cache / "archives")
        path = folder / hashlib.sha256(f"{extension}\0{url}".encode()).hexdigest()
        with self._unpacking:
            if path.is_file():
                path.touch()
            else:
                for old in sorted(folder.iterdir(), key=lambda file: file.stat().st_mtime)[
                    : -KEPT_ARCHIVES + 1
                ]:
                    old.unlink(missing_ok=True)
                part = folder / f"{path.name}.part"
                try:
                    self.extensions.visitor(extension).file(url, headers, part, MAX_ARCHIVE, job)
                    part.replace(path)
                finally:
                    part.unlink(missing_ok=True)
            yield path

    def source(self, extension: str) -> ExtensionSource | None:
        row = self.extensions.find(extension)
        return ExtensionSource(self, extension, row["name"]) if row else None


def _entries(value: object) -> list[dict[str, Any]]:
    """Return the works that can be used. Their keys are what the extension calls them."""
    found = (
        [item for item in value[:MAX_ENTRIES] if isinstance(item, dict)] if isinstance(value, list) else []
    )
    return [item for item in found if isinstance(item.get("key"), str) and 0 < len(item["key"]) <= MAX_KEY]


def _one(names: Sequence[str], value: object) -> str:
    return names[value] if type(value) is int and 0 <= value < len(names) else ""


def _details(work: Mapping[str, Any]) -> dict[str, Any]:
    people = [
        packages.text(name, 200) for name in [*(work.get("authors") or []), *(work.get("artists") or [])]
    ]
    rating = work.get("rating")
    cover = work.get("cover")
    return {
        "title": packages.text(work.get("title"), 500), "about": packages.text(work.get("about"), 10_000),
        "people": list(dict.fromkeys(filter(None, people))), "tags": [tag for tag in (packages.text(tag, 100) for tag in work.get("tags") or []) if tag],
        "state": _one(_STATES, work.get("status")), "mode": _one(_MODES, work.get("viewer")),
        "rating": rating if rating in {1, 2, 3} else 0, "link": packages.web_address(work.get("url")),
        "cover": cover if isinstance(cover, str) and len(cover) <= 4000 else "",
    }  # fmt: skip


def _whole(value: object) -> float:
    return float(value) if isinstance(value, int | float) and 0 < value < 1e11 else 0.0


def _chapter(chapter: Mapping[str, Any]) -> Chapter:
    def number(name: str) -> float | None:
        value = chapter.get(name)
        # The numbers come with less precision than Python has, so 10.1 arrives as 10.100000381.
        return round(float(value), 3) if isinstance(value, int | float) and 0 <= value < 1e6 else None

    return Chapter(
        key=chapter["key"], title=packages.text(chapter.get("title"), 500), number=number("number"), volume=number("volume"),
        language=(packages.languages(chapter.get("language")) or [""])[0],
        team=", ".join(filter(None, (packages.text(name, 100) for name in chapter.get("teams") or [])))[:200],
        published=_whole(chapter.get("published")), link=packages.web_address(chapter.get("url")), locked=chapter.get("locked") is True,
    )  # fmt: skip


def _values(filters: Sequence[Mapping[str, Any]], chosen: object) -> list[dict[str, Any]]:
    """Bring what somebody chose into the form for extensions. Only what the extension offers is possible."""
    picked = (
        {item.get("id"): item for item in chosen if isinstance(item, dict)}
        if isinstance(chosen, list)
        else {}
    )
    found: list[dict[str, Any]] = []
    for item in filters:
        kind, mine = item["type"], picked.get(item["id"], {})
        base = {"type": kind, "id": item["id"]}
        if kind == "text":
            if value := packages.text(mine.get("value")):
                found.append({**base, "value": value})
        elif kind == "sort":
            index, ascending = mine.get("index", item["index"]), mine.get("ascending", item["ascending"])
            if type(index) is int and 0 <= index < len(item["options"]) and (mine or item["chosen"]):
                found.append({**base, "index": index, "ascending": ascending is True})
        elif kind == "check":
            value = mine.get("value", item["value"])
            if value == 1 or (value == -1 and item["excludes"]):
                found.append({**base, "value": value})
        elif kind == "select":
            value = mine.get("value", item["value"])
            known = [option["id"] for option in item["options"]]
            if value in known and value != known[0]:
                found.append({**base, "value": value})
        elif kind == "multi-select":
            ids = {option["id"] for option in item["options"]}
            sides = [
                [name for name in mine.get(side, item[side]) or [] if isinstance(name, str) and name in ids][
                    :500
                ]
                for side in ("included", "excluded")
            ]
            if not item["excludes"]:
                sides[1] = []
            if any(sides):
                found.append({**base, "included": sides[0], "excluded": sides[1]})
        elif kind == "range":
            ends = [mine.get(side) for side in ("from", "to")]
            numbers = [float(end) if is_number(end) else None for end in ends]
            if any(number is not None for number in numbers):
                found.append({**base, "from": numbers[0], "to": numbers[1]})
    return found


def _loose(values: object) -> list[dict[str, Any]]:
    """Filters that an extension proposes itself. They are checked again when somebody uses them."""
    return [dict(item) for item in values[:50] if isinstance(item, dict)] if isinstance(values, list) else []


class ExtensionSource:
    """Works from one site."""

    def __init__(self, sites: Sites, extension: str, name: str) -> None:
        self._sites = sites
        self._id = extension
        self.name = name

    def _run(self, task: Mapping[str, Any], more: Sequence[bytes] = (), job: Stop = None) -> Outcome:
        return self._sites.extensions.run(self._id, task, more, job)

    @property
    def _can(self) -> list[str]:
        return list(json.loads(self._sites.extensions.row(self._id)["about"])["can"])

    @staticmethod
    def _work(work: Any) -> dict[str, Any]:
        return {
            "key": work["key"], "title": work["title"], "cover": work["cover"] or None, "artists": None,
            "authors": json.loads(work["people"]) or None, "about": work["about"] or None, "url": work["link"] or None,
            "tags": json.loads(work["tags"]) or None, "status": _STATES.index(work["state"]) if work["state"] in _STATES else 0,
            "rating": work["rating"], "viewer": {"ltr": 1, "rtl": 2, "strip": 4}.get(work["mode"], 0) if work["mode"] in MODES else 0,
            "strategy": 0, "next": None, "chapters": None,
        }  # fmt: skip

    def update(self, work: Any, job: Stop) -> Update | None:
        found = self._sites._ask(
            self._id, {"do": "update", "work": self._work(work), "details": True, "chapters": True}, job
        )
        chapters = [
            _chapter(item) for item in (found.get("chapters") or [])[:MAX_WORK_CHAPTERS]
            if isinstance(item, dict) and isinstance(item.get("key"), str) and 0 < len(item["key"]) <= MAX_KEY
        ]  # fmt: skip
        return Update(_details(found), chapters[::-1], ordered=True)  # Extensions have the newest first.

    def pages(self, chapter: Any, job: Stop) -> list[Page]:
        library = self._sites._library
        wanted = {
            "key": chapter["key"], "title": chapter["title"] or None, "number": chapter["number"], "volume": chapter["volume"],
            "published": int(chapter["published"]) or None, "teams": [chapter["team"]] if chapter["team"] else None,
            "url": chapter["link"] or None, "language": chapter["language"] or None, "thumbnail": None, "locked": bool(chapter["locked"]),
        }  # fmt: skip
        work = self._work(library.row(chapter["work"]))
        found = self._run({"do": "pages", "work": work, "chapter": wanted, "most": MAX_PAGES}, job=job)
        pages: list[Page] = []
        for item in found.result if isinstance(found.result, list) else []:
            if "image" in item:
                data = found.parts[item["image"]]
                name = hashlib.sha256(data).hexdigest()
                self._sites.made.write(self._sites.made.place(name), data)
                pages.append(Page(f"made:{name}", {"made": name}))
            elif "text" in item:
                if note := packages.text(item["text"], MAX_NOTE):
                    pages.append(Page("", {"text": note}))
            elif "zip" in item:
                pages.append(
                    Page(f"{item['zip']}#{item['path']}", {"zip": item["zip"], "path": item["path"]})
                )
            else:
                pages.append(Page(item["url"], {"headers": item["headers"], "context": item.get("context")}))
        return pages

    def picture(self, chapter: Any, page: Page, path: Path, job: Stop) -> None:
        if made := page.data.get("made"):
            source = self._sites.made.place(made)
            if not source.is_file():
                raise Problem("This page is no longer here. Close the chapter and open it again.", status=404)
            shutil.copyfile(source, path)
            return
        if "text" in page.data:
            raise Problem("This page is a text and no picture.")
        if "zip" in page.data:
            self._from_archive(page, path, job)
            return
        visitor = self._sites.extensions.visitor(self._id)
        visitor.picture(page.url, page.data["headers"], path, job)
        self._sites.extensions.keep_cookies(self._id)
        if "process_page_image" in self._can:
            self._process("page", page, path, job)

    def _process(self, what: str, page: Page, path: Path, job: Stop) -> None:
        response = {"code": 200, "headers": {}, "request": {"url": page.url, "headers": page.data["headers"]}}
        task = {"do": what, "response": response, "context": page.data.get("context")}
        (data,) = self._run(task, [path.read_bytes()], job).parts
        path.write_bytes(data)

    def _from_archive(self, page: Page, path: Path, job: Stop) -> None:
        with self._sites.archive(self._id, page.data["zip"], {}, job) as file:
            try:
                with zipfile.ZipFile(file) as archive:
                    entry = archive.getinfo(page.data["path"])
                    good = entry.compress_type in {zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED}
                    data = b""
                    if good and entry.file_size <= MAX_PICTURE:
                        with archive.open(entry) as packed:
                            data = packed.read(MAX_PICTURE)
            except (
                zipfile.BadZipFile,
                zlib.error,
                KeyError,
                EOFError,
                OSError,
                RuntimeError,
                ValueError,
            ) as exc:
                raise Problem("The site sent a damaged chapter.", status=502) from exc
        if not picture_type(data[:16]):
            raise Problem("The site did not send a picture.", status=502)
        path.write_bytes(data)

    def cover(self, work: Any, path: Path) -> None:
        url, can = work["cover"], self._can
        if not packages.web_address(url):
            raise Problem("There is no cover.", status=404)
        request = self._sites.request_for(self._id, url, can)
        self._sites.extensions.visitor(self._id).picture(request["url"], request["headers"], path, None)
        self._sites.extensions.keep_cookies(self._id)
        if "process_cover_image" in can:
            self._process("cover", Page(request["url"], {"headers": request["headers"]}), path, None)

    def file(self, chapter: Any) -> str:
        return ""  # Extensions always have single pages.

    def save(self, chapter: Any, path: Path, job: Job) -> None:
        raise Problem("This chapter is not a file.")
