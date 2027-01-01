# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What somebody downloaded, to find it again or to load it once more. Everybody only sees their own."""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Mapping
from typing import Any

from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.i18n import N, t
from veil.security.outbound import page_address

MAX_HISTORY = 1000  # The oldest ones are forgotten.
MAX_PAGE = 50
SHOWN = ("all", "done", "failed")
GONE = N("This download is no longer in the history.")


class History:
    """``there`` tells whether a file that was saved in a folder is still in its place."""

    def __init__(self, database: Database, there: Callable[[int], bool]) -> None:
        self._database, self._there = database, there

    def add(self, order: Mapping[str, Any], row: Mapping[str, Any], place: str) -> None:
        """Remember one video. ``order`` is the work that would load it again, with exactly this video."""
        (item,) = order["items"]
        with self._database.transaction():
            self._database.write(
                "INSERT INTO downloader_history (moment, url, title, name, size, sound, state, note, place, saved, work)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                time.time(), item["url"], item["title"], row.get("name") or "", row.get("after") or 0,
                1 if order["choice"]["sound"] else 0, row["state"], row.get("note") or "", place,
                row.get("id"), json.dumps(order),
            )  # fmt: skip
            last = int(self._database.read("SELECT MAX(id) AS id FROM downloader_history")[0]["id"])
            self._database.write("DELETE FROM downloader_history WHERE id <= ?", last - MAX_HISTORY)

    def find(self, words: str, shown: str, start: int) -> dict[str, Any]:
        """A part of the history, newest first."""
        if shown not in SHOWN:
            shown = "all"
        wanted = words.casefold().split()
        rows = [
            row
            for row in self._database.read(
                "SELECT id, moment, url, title, name, size, sound, state, note, place, saved"
                " FROM downloader_history ORDER BY id DESC"
            )
            if (shown == "all" or row["state"] == shown)
            and all(word in f"{row['title']} {row['name']} {row['url']}".casefold() for word in wanted)
        ]
        return {
            "items": [self._public(row) for row in rows[start : start + MAX_PAGE]],
            "total": len(rows),
            "any": self.any(),
        }

    def any(self) -> bool:
        return bool(self._database.read("SELECT 1 FROM downloader_history LIMIT 1"))

    def _public(self, row: Any) -> dict[str, Any]:
        saved = row["saved"]
        return {
            "id": row["id"], "moment": row["moment"], "url": row["url"], "title": row["title"],
            "site": page_address(row["url"]).name, "name": row["name"], "size": row["size"],
            "sound": bool(row["sound"]), "state": row["state"], "note": t(row["note"]), "place": row["place"],
            "file": saved if saved is not None and self._there(saved) else None, "kept": saved is not None,
        }  # fmt: skip

    def order(self, number: int) -> dict[str, Any]:
        """Return the work that loads something again. It has to be checked like a new one."""
        rows = self._database.read("SELECT work FROM downloader_history WHERE id = ?", number)
        if not rows:
            raise Problem(GONE, status=404)
        found: dict[str, Any] = json.loads(rows[0]["work"])
        return found

    def remove(self, number: int) -> None:
        self._database.write("DELETE FROM downloader_history WHERE id = ?", number)

    def clear(self) -> None:
        self._database.write("DELETE FROM downloader_history")
