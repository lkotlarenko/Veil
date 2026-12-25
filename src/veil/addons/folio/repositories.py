# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Lists of extensions that the user adds. Veil comes with none, and never opens one by itself."""

from __future__ import annotations

import hashlib
import json
import threading
import time
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlsplit

from veil.addons.folio.fetching import Fetcher
from veil.addons.folio.packages import MAX_PACKAGE, RATINGS, fitting, is_id, languages, text
from veil.addons.folio.schema import MAX_NAME, MAX_REPOSITORIES
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.i18n import N, in_this_language, t
from veil.core.jobs import Job

INDEX = "index.min.json"
MAX_INDEX = 8 * 1024**2
MAX_OFFERS = 5000
KEEP = 10 * 60.0
PLAIN: Mapping[str, str] = {"User-Agent": "Veil", "Accept": "*/*", "Accept-Encoding": "gzip"}
NO_REPOSITORY = N("There is no list of extensions at this address. Check it, or ask where you got it.")
OLD_REPOSITORY = N("This list is for an old version of Aidoku, and Folio cannot use it.")


def repository_id(url: str) -> str:
    return hashlib.sha256(url.encode()).hexdigest()[:16]


def index_address(url: str) -> str:
    """Return the address of the list itself. People often only know the address of its folder."""
    url = url.strip()
    url = url if "://" in url else f"https://{url}"
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or "@" in parts.netloc or len(url) > 2000:
        raise Problem("Enter the address of a repository. It begins with https://")
    if parts.path.endswith(".json"):
        return parts._replace(fragment="").geturl()
    return parts._replace(path=f"{parts.path.rstrip('/')}/{INDEX}", query="", fragment="").geturl()


def read_index(data: bytes, url: str) -> tuple[str, list[dict[str, Any]]]:
    """Return the name of a repository and what it offers."""
    try:
        found = json.loads(data)
    except (ValueError, RecursionError) as exc:
        raise Problem(NO_REPOSITORY, status=502) from exc
    if isinstance(found, list):
        raise Problem(OLD_REPOSITORY)
    sources = found.get("sources") if isinstance(found, dict) else None
    if not isinstance(sources, list):
        raise Problem(NO_REPOSITORY, status=502)
    offers = []
    for item in sources[:MAX_OFFERS]:
        if not isinstance(item, dict) or not is_id(item.get("id")) or type(item.get("version")) is not int:
            continue
        name, address = text(item.get("name"), 100), item.get("downloadURL")
        if not name or not isinstance(address, str):
            continue
        icon, rating = item.get("iconURL"), item.get("contentRating")
        offers.append({
            "id": item["id"], "name": name, "version": item["version"], "file": urljoin(url, address[:2000]),
            "icon": urljoin(url, icon[:2000]) if isinstance(icon, str) else "", "languages": languages(item.get("languages")),
            "rating": rating if rating in RATINGS else 0, "other_names": [text(part, 100) for part in item.get("altNames") or []][:20]
            if isinstance(item.get("altNames"), list) else [], "problem": fitting(item),
        })  # fmt: skip
    return text(found.get("name"), MAX_NAME), offers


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
