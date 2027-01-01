# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What somebody keeps in Seek: lenses, searches, results in collections, shortcuts and what was searched for."""

from __future__ import annotations

import json
import time
from collections.abc import Mapping
from typing import Any

from veil.addons.seek.schema import (
    MAX_HISTORY,
    MAX_LENSES,
    MAX_NAME,
    MAX_PINS,
    MAX_SAVED,
    MAX_SHORTCUTS,
)
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.glances import one_line
from veil.core.i18n import N, t
from veil.core.web.asking import Hit, Question
from veil.core.web.links import site_name, web_address
from veil.core.web.own_engines import QUERY
from veil.core.web.ranking import HIDE, RAISE

GONE = N("This is no longer there.")


def _name(value: object, usual: str = "") -> str:
    name = one_line(str(value or ""))[:MAX_NAME] or usual
    if not name:
        raise Problem("Enter a name.")
    return name


class Store:
    def __init__(self, database: Database) -> None:
        self._database = database

    def _count(self, table: str) -> int:
        return int(self._database.read(f"SELECT COUNT(*) AS n FROM {table}")[0]["n"])  # noqa: S608 - fixed names

    # --- Lenses: which engines are asked, and which websites count more ---

    def lenses(self) -> list[dict[str, Any]]:
        rows = self._database.read("SELECT * FROM seek_lenses ORDER BY name COLLATE NOCASE")
        return [{"id": row["id"], "name": row["name"], **json.loads(row["content"])} for row in rows]

    def lens(self, number: int) -> dict[str, Any] | None:
        return next((lens for lens in self.lenses() if lens["id"] == number), None)

    def save_lens(self, given: Mapping[str, Any]) -> int:
        number = given.get("id")
        name = _name(given.get("name"))

        def sites(part: str) -> list[str]:
            listed = given.get(part)
            found = [site_name(f"https://{str(site).strip().removeprefix('https://')}") for site in listed[:100]] if isinstance(listed, list) else []  # fmt: skip
            return sorted({site for site in found if "." in site})

        engines = given.get("engines")
        content = {
            "engines": [str(one)[:60] for one in engines[:40]] if isinstance(engines, list) else [],
            "raised": sites("raised"), "hidden": sites("hidden"), "language": str(given.get("language") or "")[:10],
        }  # fmt: skip
        if any(lens["name"].casefold() == name.casefold() and lens["id"] != number for lens in self.lenses()):
            raise Problem("There is a lens with this name already.")
        if type(number) is int and self.lens(number):
            self._database.write("UPDATE seek_lenses SET name = ?, content = ? WHERE id = ?", name, json.dumps(content), number)  # fmt: skip
            return number
        if self._count("seek_lenses") >= MAX_LENSES:
            raise Problem("There are too many lenses. Delete one first.")
        self._database.write(
            "INSERT INTO seek_lenses (name, content) VALUES (?, ?)", name, json.dumps(content)
        )
        return next(int(lens["id"]) for lens in self.lenses() if lens["name"] == name)

    def remove_lens(self, number: int) -> None:
        self._database.write("DELETE FROM seek_lenses WHERE id = ?", number)

    @staticmethod
    def rules_of(lens: Mapping[str, Any] | None) -> dict[str, int]:
        if lens is None:
            return {}
        return {**dict.fromkeys(lens["raised"], RAISE), **dict.fromkeys(lens["hidden"], HIDE)}

    # --- Saved searches ---

    def saved(self) -> list[dict[str, Any]]:
        rows = self._database.read("SELECT * FROM seek_saved ORDER BY name COLLATE NOCASE")
        return [{"id": row["id"], "name": row["name"], **json.loads(row["question"])} for row in rows]

    def save_search(self, name: object, question: Question, lens: int) -> None:
        if self._count("seek_saved") >= MAX_SAVED:
            raise Problem("There are too many saved searches. Delete some first.")
        asked = {"words": question.words, "kind": question.kind, "since": question.since, "lens": lens}
        self._database.write(
            "INSERT INTO seek_saved (name, question, added) VALUES (?, ?, ?) ON CONFLICT (question) DO UPDATE SET name = excluded.name",
            _name(name, question.words[:MAX_NAME]), json.dumps(asked, sort_keys=True), time.time(),
        )  # fmt: skip

    def remove_saved(self, number: int) -> None:
        self._database.write("DELETE FROM seek_saved WHERE id = ?", number)

    # --- Results in collections ---

    def collections(self) -> list[dict[str, Any]]:
        rows = self._database.read("SELECT collection, COUNT(*) AS n FROM seek_pins GROUP BY collection ORDER BY collection COLLATE NOCASE")  # fmt: skip
        return [{"name": row["collection"], "count": row["n"]} for row in rows]

    def pins(self, collection: str, start: int, limit: int = 60) -> dict[str, Any]:
        rows = self._database.read("SELECT * FROM seek_pins WHERE collection = ? ORDER BY id DESC LIMIT ? OFFSET ?", collection, limit, start)  # fmt: skip
        total = self._database.read("SELECT COUNT(*) AS n FROM seek_pins WHERE collection = ?", collection)[0]["n"]  # fmt: skip
        return {"items": [self._shown(row) for row in rows], "total": total}

    @staticmethod
    def _shown(row: Any) -> dict[str, Any]:
        return {"id": row["id"], "kind": row["kind"], "url": row["url"], "title": row["title"], "text": row["text"], "site": site_name(row["url"]), "preview": bool(row["preview"])}  # fmt: skip

    def pin(self, collection: object, hit: Hit, kind: str) -> str:
        if self._count("seek_pins") >= MAX_PINS:
            raise Problem("There are too many kept results. Delete some first.")
        name = _name(collection, t("Kept"))
        known = next((one["name"] for one in self.collections() if one["name"].casefold() == name.casefold()), name)  # fmt: skip
        self._database.write(
            "INSERT OR IGNORE INTO seek_pins (collection, kind, url, title, text, preview, picture, added) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            known, kind, hit.url, hit.title, hit.text, hit.preview, hit.picture, time.time(),
        )  # fmt: skip
        return str(known)

    def pinned(self, number: int) -> Any:
        rows = self._database.read("SELECT * FROM seek_pins WHERE id = ?", number)
        if not rows:
            raise Problem(GONE, status=404)
        return rows[0]

    def unpin(self, number: int) -> None:
        self._database.write("DELETE FROM seek_pins WHERE id = ?", number)

    def find_pins(self, words: str, limit: int) -> list[Any]:
        like = f"%{words.replace('!', '!!').replace('%', '!%').replace('_', '!_')}%"
        return self._database.read("SELECT * FROM seek_pins WHERE title LIKE ? ESCAPE '!' ORDER BY id DESC LIMIT ?", like, limit)  # fmt: skip

    def offered(self, words: str, pictures: bool, pages: bool, start: int, limit: int) -> tuple[list[Any], int]:  # fmt: skip
        """What was kept, for another tool: pictures, pages or both."""
        like = f"%{words.replace('!', '!!').replace('%', '!%').replace('_', '!_')}%"
        where = "title LIKE ? ESCAPE '!' AND ((kind = 'pictures' AND ?) OR (kind != 'pictures' AND ?))"
        rows = self._database.read(f"SELECT * FROM seek_pins WHERE {where} ORDER BY id DESC LIMIT ? OFFSET ?", like, pictures, pages, limit, start)  # noqa: S608 - fixed words  # fmt: skip
        return rows, self._database.read(f"SELECT COUNT(*) AS n FROM seek_pins WHERE {where}", like, pictures, pages)[0]["n"]  # noqa: S608 - fixed words  # fmt: skip

    # --- Shortcuts that open a website ---

    def shortcuts(self) -> list[dict[str, str]]:
        return [dict(row) for row in self._database.read("SELECT short, name, address FROM seek_shortcuts ORDER BY short")]  # fmt: skip

    def save_shortcut(self, short: object, name: object, address: object) -> None:
        sign = "".join(one for one in str(short or "").lower() if one.isalnum())[:12]
        typed = str(address or "").strip().replace("%s", QUERY).replace("{searchTerms}", QUERY)
        whole = web_address(typed.replace(QUERY, "0veil0")).replace("0veil0", QUERY)
        if not sign:
            raise Problem("Enter a short word for the shortcut, such as w.")
        if not whole or QUERY not in whole or QUERY in site_name(whole):
            raise Problem("Search for the word test on that website, copy the address, and replace the word test by {query}.")  # fmt: skip
        if self._count("seek_shortcuts") >= MAX_SHORTCUTS:
            raise Problem("There are too many shortcuts. Delete one first.")
        self._database.write("INSERT OR REPLACE INTO seek_shortcuts VALUES (?, ?, ?)", sign, _name(name, site_name(whole)), whole)  # fmt: skip

    def remove_shortcut(self, short: str) -> None:
        self._database.write("DELETE FROM seek_shortcuts WHERE short = ?", short)

    # --- What was searched for, only if somebody wants that ---

    def history(self, limit: int = 30) -> list[dict[str, Any]]:
        return [dict(row) for row in self._database.read("SELECT id, words, kind, added FROM seek_history ORDER BY added DESC, id DESC LIMIT ?", limit)]  # fmt: skip

    def remember(self, words: str, kind: str) -> None:
        self._database.write("INSERT INTO seek_history (words, kind, added) VALUES (?, ?, ?) ON CONFLICT (words, kind) DO UPDATE SET added = excluded.added", words, kind, time.time())  # fmt: skip
        self._database.write("DELETE FROM seek_history WHERE id NOT IN (SELECT id FROM seek_history ORDER BY added DESC LIMIT ?)", MAX_HISTORY)  # fmt: skip

    def forget(self, number: int = 0) -> None:
        if number:
            self._database.write("DELETE FROM seek_history WHERE id = ?", number)
        else:
            self._database.write("DELETE FROM seek_history")
