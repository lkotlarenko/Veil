# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Lists of extensions that the user adds. Veil comes with none, and never opens one by itself."""

from __future__ import annotations

import hashlib
import json
import re
import threading
import time
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from urllib.parse import quote, urljoin, urlsplit

from veil.addons.folio.fetching import Fetcher
from veil.addons.folio.packages import MAX_PACKAGE, RATINGS, fitting, is_id, languages, text
from veil.addons.folio.schema import MAX_NAME, MAX_REPOSITORIES
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.i18n import N, in_this_language, t
from veil.core.job import Job

INDEX = "index.min.json"
MAX_INDEX = 8 * 1024**2
MAX_OFFERS = 5000
KEEP = 10 * 60.0
_FILE = re.compile(r"[A-Za-z0-9][\w .+()-]{0,199}")
_FOREIGN = {
    "apk",
    "pkg",
    "sourceCodeUrl",
    "site",
}  # Entries of lists for programs in Kotlin, Dart or JavaScript.
PLAIN: Mapping[str, str] = {"User-Agent": "Veil", "Accept": "*/*", "Accept-Encoding": "gzip"}
NO_REPOSITORY = N("There is no list of extensions at this address. Check it, or ask where you got it.")
NO_ADDRESS = N("Enter the address of a repository. It begins with https://")
OTHER_LIST = N(
    "This list is for another kind of extension, which Folio cannot run. Folio needs a list for Aidoku or Rakuyomi."
)


def repository_id(url: str) -> str:
    return hashlib.sha256(url.encode()).hexdigest()[:16]


def index_address(url: str) -> str:
    """Return the address of the list itself. People often only know the address of its folder."""
    url = url.strip()
    url = url if "://" in url else f"https://{url}"
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or "@" in parts.netloc or len(url) > 2000:
        raise Problem(NO_ADDRESS)
    if parts.path.endswith(".json"):
        return parts._replace(fragment="").geturl()
    return parts._replace(path=f"{parts.path.rstrip('/')}/{INDEX}", query="", fragment="").geturl()


def addresses(typed: str) -> list[str]:
    """Return the addresses in a pasted text: one or more of them, or the settings of Rakuyomi."""
    typed = typed.strip()
    if typed.startswith(("{", "[")):
        try:
            found = json.loads(typed)
        except (ValueError, RecursionError) as exc:
            raise Problem(NO_ADDRESS) from exc
        lists = found.get("source_lists") if isinstance(found, dict) else found
        entries = lists if isinstance(lists, list) else []
        urls = [item.get("url") if isinstance(item, dict) else item for item in entries]
    else:
        urls = list(typed.split())
    kept = list(dict.fromkeys(url.strip() for url in urls if isinstance(url, str) and url.strip()))
    if not kept:
        raise Problem(NO_ADDRESS)
    return kept[:MAX_REPOSITORIES]


def read_index(data: bytes, url: str) -> tuple[str, list[dict[str, Any]]]:
    """Return the name of a repository and what it offers."""
    try:
        found = json.loads(data)
    except (ValueError, RecursionError) as exc:
        raise Problem(NO_REPOSITORY, status=502) from exc
    # Lists for Rakuyomi, and older ones for Aidoku, are only the entries, without a name.
    sources = found.get("sources") if isinstance(found, dict) else found
    if not isinstance(sources, list):
        raise Problem(NO_REPOSITORY, status=502)
    offers = []
    for item in sources[:MAX_OFFERS]:
        if not isinstance(item, dict) or not is_id(item.get("id")) or type(item.get("version")) is not int:
            continue
        name, address = text(item.get("name"), 100), _place(item, "downloadURL", "file", "sources")
        if not name or not address:
            continue
        icon, rating = _place(item, "iconURL", "icon", "icons"), item.get("contentRating", item.get("nsfw"))
        offers.append({
            "id": item["id"], "name": name, "version": item["version"], "file": urljoin(url, address),
            "icon": urljoin(url, icon) if icon else "", "languages": languages(item.get("languages") or item.get("lang")),
            "rating": rating if rating in RATINGS else 0, "other_names": [text(part, 100) for part in item.get("altNames") or []][:20]
            if isinstance(item.get("altNames"), list) else [], "problem": fitting(item),
        })  # fmt: skip
    if not offers and any(isinstance(item, dict) and _FOREIGN & item.keys() for item in sources[:MAX_OFFERS]):
        raise Problem(OTHER_LIST)
    return text(found.get("name"), MAX_NAME) if isinstance(found, dict) else "", offers


def _place(item: Mapping[str, Any], address: str, file: str, folder: str) -> str:
    """Return where a file is, seen from the list. Older lists only have its name, in a folder that everybody knows."""
    if isinstance(found := item.get(address), str):
        return found[:2000]
    name = item.get(file)
    return f"{folder}/{quote(name)}" if isinstance(name, str) and _FILE.fullmatch(name) else ""


class Repositories:
    def __init__(self, context: AddonContext, clock: Callable[[], float] = time.time) -> None:
        self._database = context.database
        self._fetcher = Fetcher(context)
        self._clock = clock
        self._lock = threading.Lock()
        self._known: dict[str, tuple[float, list[dict[str, Any]]]] = {}

    def all(self) -> list[dict[str, Any]]:
        rows = self._database.read("SELECT * FROM folio_repositories ORDER BY name COLLATE NOCASE")
        return [{"id": row["id"], "name": row["name"], "url": row["url"], "host": urlsplit(row["url"]).hostname} for row in rows]  # fmt: skip

    def add_all(self, typed: str) -> dict[str, Any]:
        """Add every address in a text. One that does not work stops none of the others."""
        urls = addresses(typed)
        added: list[str] = []
        problems: list[dict[str, str]] = []
        for url in urls:
            try:
                added.append(self.add(url))
            except Problem as exc:
                if len(urls) == 1:
                    raise
                problems.append({"name": url[:200], "text": str(exc)})
        return {"id": added[0] if added else "", "added": len(added), "problems": problems}

    def add(self, url: str) -> str:
        url = index_address(url)
        name, offers = self._read(url)
        repository = repository_id(url)
        self.remember(url, name)
        with self._lock:
            self._known[repository] = time.monotonic(), offers
        return repository

    def remember(self, url: str, name: str) -> None:
        """Add an address without opening it."""
        if len(self.all()) >= MAX_REPOSITORIES:
            raise Problem(t("Folio can hold up to {most} repositories.", most=MAX_REPOSITORIES))
        self._database.write(
            "INSERT INTO folio_repositories VALUES (?, ?, ?, ?) ON CONFLICT (id) DO UPDATE SET name = excluded.name",
            repository_id(url), name or urlsplit(url).hostname or "Repository", url, self._clock(),
        )  # fmt: skip

    def remove(self, repository: str) -> None:
        """Remove a repository. Extensions that came from it stay."""
        self._database.write("DELETE FROM folio_repositories WHERE id = ?", repository)
        with self._lock:
            self._known.pop(repository, None)

    def _read(self, url: str) -> tuple[str, list[dict[str, Any]]]:
        answer = self._fetcher.read(url, PLAIN, MAX_INDEX)
        return read_index(answer.body, answer.url)

    def offers(self, *, fresh: bool = False) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
        """Return everything that all repositories offer, and which of them did not answer."""
        rows = self.all()

        def ask(row: dict[str, Any]) -> tuple[list[dict[str, Any]], str]:
            with self._lock:
                known = self._known.get(row["id"])
            if known and not fresh and time.monotonic() - known[0] < KEEP:
                return known[1], ""
            try:
                _name, offers = self._read(row["url"])
            except Problem as exc:
                return known[1] if known else [], str(exc)
            with self._lock:
                self._known[row["id"]] = time.monotonic(), offers
            return offers, ""

        found: list[dict[str, Any]] = []
        problems: list[dict[str, str]] = []
        if rows:
            with ThreadPoolExecutor(4, "folio-list") as pool:
                for row, (offers, problem) in zip(rows, pool.map(in_this_language(ask), rows), strict=True):
                    found += [{**offer, "repository": row["id"]} for offer in offers]
                    if problem:
                        problems.append({"name": row["name"], "text": problem})
        return found, problems

    def offer(self, repository: str, extension: str) -> dict[str, Any]:
        for offer in self.offers()[0]:
            if (offer["repository"], offer["id"]) == (repository, extension):
                return offer
        raise Problem("This extension is not in its repository any more.", status=404)

    def save(self, address: str, path: Path, limit: int = MAX_PACKAGE, job: Job | None = None) -> None:
        """Save a file of a repository as it is."""
        self._fetcher.save(
            address, {**PLAIN, "Accept-Encoding": "identity"}, path, limit, job=job, timeout=120.0
        )

    def picture(self, address: str, path: Path) -> None:
        self._fetcher.picture(address, PLAIN, path)
