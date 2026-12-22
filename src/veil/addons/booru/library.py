# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What the user keeps for each source: saved posts, pinned searches, avoided tags."""

from __future__ import annotations

import json
from collections.abc import Iterable
from typing import Any

from veil.addons.booru.definition import SourceDefinition, normalize_search_tags
from veil.core.database import Database, Migration
from veil.core.errors import Problem

MIGRATION: Migration = (
    "CREATE TABLE booru_saved (source TEXT NOT NULL, url TEXT NOT NULL, item TEXT NOT NULL,"
    " created REAL NOT NULL, PRIMARY KEY (source, url)) WITHOUT ROWID",
    "CREATE TABLE booru_pinned (source TEXT NOT NULL, tags TEXT NOT NULL, created REAL NOT NULL,"
    " PRIMARY KEY (source, tags)) WITHOUT ROWID",
    "CREATE TABLE booru_avoid (source TEXT PRIMARY KEY, tags TEXT NOT NULL) WITHOUT ROWID",
)
MAX_SAVED = 1000
MAX_PINNED = 50
MAX_TAGS = 200


class Library:
    def __init__(self, database: Database) -> None:
        self._database = database

    # --- Saved posts ---

    @staticmethod
    def _clean(definition: SourceDefinition, item: object) -> dict[str, Any] | None:
        """Keep only known fields with safe values. The rest of an item is not trusted."""
        if not isinstance(item, dict) or not isinstance(item.get("url"), str):
            return None
        url = item["url"][:4096]
        if not definition.is_allowed_media(url):
            return None
        clean: dict[str, Any] = {"url": url, "source": definition.id}
        for name in ("id", "mime"):
            if isinstance(item.get(name), (str, int)):
                clean[name] = str(item[name])[:100]
        thumb = item.get("thumb_url")
        if isinstance(thumb, str) and definition.is_allowed_thumbnail(thumb[:4096]):
            clean["thumb_url"] = thumb[:4096]
        for name in ("tags", "search_tags"):
            if isinstance(item.get(name), list):
                clean[name] = [str(tag)[:200] for tag in item[name][:MAX_TAGS]]
        candidates = item.get("url_candidates")
        if isinstance(candidates, list):
            clean["url_candidates"] = [
                entry
                for entry in candidates[:10]
                if isinstance(entry, str) and definition.is_allowed_media(entry)
            ]
        return clean

    def saved(self, source: str) -> list[dict[str, Any]]:
        rows = self._database.read(
            "SELECT item FROM booru_saved WHERE source = ? ORDER BY created DESC", source
        )
        return [json.loads(row["item"]) for row in rows]

    def save(self, definition: SourceDefinition, items: Iterable[object]) -> int:
        """Save posts of one source and return how many are new."""
        clean = [item for item in (self._clean(definition, item) for item in items) if item]
        if not clean:
            raise Problem("This post cannot be saved.")
        with self._database.transaction():
            times = self._database.next_times("booru_saved", len(clean))
            added = sum(
                self._database.write(
                    "INSERT OR IGNORE INTO booru_saved VALUES (?, ?, ?, ?)",
                    definition.id, item["url"], json.dumps(item), created,
                )
                for item, created in zip(clean, times, strict=True)
            )  # fmt: skip
            count = self._database.read(
                "SELECT COUNT(*) AS n FROM booru_saved WHERE source = ?", definition.id
            )[0]["n"]
            if count > MAX_SAVED:
                raise Problem(f"You can save up to {MAX_SAVED} posts of each source.")
        return added

    def unsave(self, source: str, urls: Iterable[object]) -> None:
        with self._database.transaction():
            for url in urls:
                self._database.write("DELETE FROM booru_saved WHERE source = ? AND url = ?", source, str(url))

    # --- Searches ---

    def pinned(self, source: str) -> list[list[str]]:
        rows = self._database.read(
            "SELECT tags FROM booru_pinned WHERE source = ? ORDER BY created DESC", source
        )
        return [row["tags"].split(" ") for row in rows]

    def pin(self, source: str, tags: str) -> None:
        text = " ".join(normalize_search_tags(tags)[:MAX_TAGS])
        if not text:
            raise Problem("Enter a tag first.")
        if len(self.pinned(source)) >= MAX_PINNED:
            raise Problem(f"You can pin up to {MAX_PINNED} searches of each source.")
        with self._database.transaction():
            (created,) = self._database.next_times("booru_pinned")
            self._database.write("INSERT OR IGNORE INTO booru_pinned VALUES (?, ?, ?)", source, text, created)

    def unpin(self, source: str, tags: str) -> None:
        text = " ".join(normalize_search_tags(tags)[:MAX_TAGS])
        self._database.write("DELETE FROM booru_pinned WHERE source = ? AND tags = ?", source, text)

    def avoided(self, source: str) -> list[str]:
        rows = self._database.read("SELECT tags FROM booru_avoid WHERE source = ?", source)
        return rows[0]["tags"].split(" ") if rows else []

    def avoid(self, source: str, tags: list[str]) -> None:
        if tags:
            self._database.write(
                "INSERT OR REPLACE INTO booru_avoid VALUES (?, ?)", source, " ".join(tags[:MAX_TAGS])
            )
        else:
            self._database.write("DELETE FROM booru_avoid WHERE source = ?", source)

    def forget(self, source: str) -> None:
        """Delete everything about a source."""
        with self._database.transaction():
            for table in ("booru_saved", "booru_pinned", "booru_avoid"):
                self._database.write(f"DELETE FROM {table} WHERE source = ?", source)  # noqa: S608

    def everything(self, source: str) -> dict[str, Any]:
        return {"saved": self.saved(source), "pinned": self.pinned(source), "avoid": self.avoided(source)}
