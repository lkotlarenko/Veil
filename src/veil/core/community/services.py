# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Everything that an addon by other people can ask Veil for. The larger parts are in ``extras.py``.

Its page and its program use the same functions. Each one checks the rights that the owner confirmed, and
trusts nothing it is given. Errors are texts for people, which the addon may show.
"""

from __future__ import annotations

import base64
import binascii
import json
import re
import threading
from collections.abc import Callable, Collection, Mapping
from typing import Any
from urllib.parse import urlsplit

from veil.core.community.extras import Extras, Places
from veil.core.contract import AddonContext
from veil.core.database import Database, Migration
from veil.core.errors import Problem
from veil.core.jobs import Job
from veil.core.learning import MAX_CARDS, StudyCard
from veil.core.manifest import Manifest
from veil.security.outbound import METHODS, OutboundError, page_address

DATA: Migration = (
    "CREATE TABLE community_data (addon TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL,"
    " PRIMARY KEY (addon, key)) WITHOUT ROWID",
)
MAX_KEYS = 1000
MAX_VALUE = 256 * 1024
MAX_DATA = 5 * 1024**2
MAX_ANSWER = 10 * 1024**2
MAX_QUESTION = 1024**2
MAX_HEADERS = 40
MAX_PIECE = 8 * 1024**2
REQUESTS = 4  # At the same time, for each addon.
TIMEOUT = 30.0
_KEY = re.compile(r"[\x21-\x7e]{1,200}")
_HEADER = re.compile(r"[A-Za-z0-9-]{1,80}")


class Data:
    """Small values that addons keep. Each addon only sees its own."""

    def __init__(self, database: Database) -> None:
        self._database = database

    def keys(self, addon: str, start: str = "") -> list[str]:
        rows = self._database.read("SELECT key FROM community_data WHERE addon = ? ORDER BY key", addon)
        return [row["key"] for row in rows if row["key"].startswith(start)]

    def all(self, addon: str, start: str = "") -> dict[str, Any]:
        """Everything whose name begins like that. All values of an addon together are never larger than MAX_DATA."""
        rows = self._database.read(
            "SELECT key, value FROM community_data WHERE addon = ? ORDER BY key", addon
        )
        return {row["key"]: json.loads(row["value"]) for row in rows if row["key"].startswith(start)}

    def get(self, addon: str, key: str) -> Any:
        rows = self._database.read("SELECT value FROM community_data WHERE addon = ? AND key = ?", addon, key)
        return json.loads(rows[0]["value"]) if rows else None

    def put(self, addon: str, key: object, value: Any) -> None:
        if not isinstance(key, str) or not _KEY.fullmatch(key):
            raise Problem("The name of a value has 1 to 200 usual characters, without spaces.")
        text = json.dumps(value, ensure_ascii=True, separators=(",", ":"))
        if len(text) > MAX_VALUE:
            raise Problem("This value is larger than 256 KB.")
        with self._database.transaction():
            others = self._database.read(
                "SELECT COUNT(*) AS n, COALESCE(SUM(LENGTH(value) + LENGTH(key)), 0) AS size FROM community_data"
                " WHERE addon = ? AND key != ?",
                addon, key,
            )[0]  # fmt: skip
            if others["n"] >= MAX_KEYS or others["size"] + len(text) + len(key) > MAX_DATA:
                raise Problem("This addon already keeps as much as it may. Delete something in it first.", status=507)  # fmt: skip
            self._database.write("INSERT OR REPLACE INTO community_data VALUES (?, ?, ?)", addon, key, text)

    def delete(self, addon: str, key: str) -> None:
        self._database.write("DELETE FROM community_data WHERE addon = ? AND key = ?", addon, key)

    def forget(self, addon: str) -> None:
        self._database.write("DELETE FROM community_data WHERE addon = ?", addon)

    def owners(self) -> set[str]:
        return {row["addon"] for row in self._database.read("SELECT DISTINCT addon FROM community_data")}


def to_bytes(value: object, limit: int) -> bytes:
    """Read bytes that travel as text."""
    if not isinstance(value, str) or len(value) > limit * 4 // 3 + 4:
        raise Problem("This is too much at once.", status=413)
    try:
        return base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise Problem("This is no valid data.") from exc


def to_text(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


class Services:
    """Answers the questions of one addon."""

    def __init__(self, addon: str, manifest: Manifest, context: AddonContext, places: Places,
                 steps: Callable[[], list[str]]) -> None:  # fmt: skip
        self._addon = addon
        self._rights = manifest.capabilities
        self._context = context
        self._data = places.data
        self._places = threading.BoundedSemaphore(REQUESTS)
        self._functions: dict[str, tuple[str, Callable[..., Any]]] = {
            "store.get": ("storage", self._get), "store.set": ("storage", self._set),
            "store.delete": ("storage", self._delete), "store.keys": ("storage", self._keys),
            "store.all": ("storage", self._all),
            "fetch": ("network", self._fetch), "cards.keepers": ("study_cards", self._keepers),
            "cards.keep": ("study_cards", self._cards), "files.read": ("input_files", self._read),
            **Extras(addon, manifest, context, places, steps, self._may_open).functions,
        }  # fmt: skip

    def answer(
        self, name: object, given: Mapping[str, Any], files: Collection[str], job: Job | None = None
    ) -> Any:
        """Do what the addon asks for. ``files`` are the references that the user handed to it."""
        known = self._functions.get(name) if isinstance(name, str) else None
        if known is None:
            raise Problem("Veil has no such service for addons.")
        right, function = known
        if right and not getattr(self._rights, right):
            raise Problem(f"This addon has no permission for “{right}”.", status=403)
        return function(given, files, job)

    # --- Values ---

    def _get(self, given: Mapping[str, Any], files: Collection[str], job: Job | None) -> Any:
        return self._data.get(self._addon, str(given.get("key"))[:200])

    def _set(self, given: Mapping[str, Any], files: Collection[str], job: Job | None) -> None:
        self._data.put(self._addon, given.get("key"), given.get("value"))

    def _delete(self, given: Mapping[str, Any], files: Collection[str], job: Job | None) -> None:
        self._data.delete(self._addon, str(given.get("key"))[:200])

    def _keys(self, given: Mapping[str, Any], files: Collection[str], job: Job | None) -> list[str]:
        return self._data.keys(self._addon, str(given.get("start") or "")[:200])

    def _all(self, given: Mapping[str, Any], files: Collection[str], job: Job | None) -> dict[str, Any]:
        return self._data.all(self._addon, str(given.get("start") or "")[:200])

    # --- Internet ---

    def _may_open(self, url: str) -> bool:
        try:
            return self._rights.reaches(page_address(url).host)
        except OutboundError:
            return False

    def _fetch(self, given: Mapping[str, Any], files: Collection[str], job: Job | None) -> dict[str, Any]:
        url, method, headers = given.get("url"), given.get("method") or "GET", given.get("headers") or {}
        body = to_bytes(given["body"], MAX_QUESTION) if given.get("body") else b""
        if not isinstance(url, str) or len(url) > 4000 or method not in METHODS:
            raise Problem("This request is not possible.")
        if (
            not isinstance(headers, dict) or len(headers) > MAX_HEADERS
            or any(not _HEADER.fullmatch(str(name)) or not isinstance(value, str) or len(value) > 4000 or not value.isprintable()
                   for name, value in headers.items())
        ):  # fmt: skip
            raise Problem("One of the headers of this request is not possible.")
        if not self._may_open(url):
            host = urlsplit(url).hostname or "this address"
            raise Problem(f"This addon has no permission to talk with {host}.", status=403)
        if not self._places.acquire(timeout=TIMEOUT):
            raise Problem("Too many requests at once. Please try again.", status=429)
        withdraw: Callable[[], None] | None = None
        try:
            with self._context.outbound.open(
                url, headers={"User-Agent": "Veil", "Accept-Encoding": "gzip", **headers}, allow=self._may_open, method=str(method),
                body=body, max_bytes=MAX_ANSWER, total_timeout=TIMEOUT,
            ) as response:  # fmt: skip
                if job:
                    withdraw = job.on_stop(response.abort)
                content = b"" if method == "HEAD" else response.read_decoded(MAX_ANSWER)
                kept = {name.lower(): value for name, value in list(response.headers.items())[:100] if "cookie" not in name.lower()}  # fmt: skip
                return {
                    "status": response.status,
                    "url": response.url,
                    "headers": kept,
                    "body": to_text(content),
                }
        except OutboundError as exc:
            if job:
                job.check()
            raise Problem(str(exc), status=502) from exc
        finally:
            if withdraw:
                withdraw()
            self._places.release()

    # --- Cards ---

    def _keepers(
        self, given: Mapping[str, Any], files: Collection[str], job: Job | None
    ) -> list[dict[str, str]]:
        return self._context.card_keepers()

    def _cards(self, given: Mapping[str, Any], files: Collection[str], job: Job | None) -> dict[str, int]:
        cards, keeper, deck = given.get("cards"), given.get("keeper"), given.get("deck")
        if (
            not isinstance(cards, list)
            or len(cards) > MAX_CARDS
            or not all(isinstance(card, dict) for card in cards)
        ):
            raise Problem(f"Give up to {MAX_CARDS} cards at once.")
        if not isinstance(keeper, str) or not isinstance(deck, str) or not deck.strip() or len(deck) > 200:
            raise Problem("Say to which addon the cards go, and into which deck.")
        made = []
        for card in cards:
            tags = card.get("tags") or []
            texts = [card.get(name) for name in ("key", "front", "back")]
            if not isinstance(tags, list) or any(not isinstance(text, str) for text in (*texts, *tags)):
                raise Problem("One of the cards is not complete.")
            picture = to_bytes(card["picture"], MAX_QUESTION) if card.get("picture") else b""
            made.append(StudyCard(texts[0], texts[1], texts[2], tuple(tags), picture))
        kept = self._context.keep_cards(keeper, deck.strip(), made)
        return {"added": kept.added, "changed": kept.changed, "same": kept.same, "own": kept.own}

    # --- Files that the user handed over ---

    def _read(self, given: Mapping[str, Any], files: Collection[str], job: Job | None) -> dict[str, Any]:
        ref, start, length = given.get("ref"), given.get("start") or 0, given.get("length") or MAX_PIECE
        if not isinstance(ref, str) or ref not in files:
            raise Problem("Nobody gave this file to the addon.", status=403)
        if type(start) is not int or type(length) is not int or start < 0 or not 0 < length <= MAX_PIECE:
            raise Problem("Read up to 8 MB at once.")
        file = self._context.inputs.open(ref)
        with file.path.open("rb") as source:
            source.seek(start)
            data = source.read(length)
        return {"name": file.name, "kind": file.kind, "size": file.size, "body": to_text(data)}
