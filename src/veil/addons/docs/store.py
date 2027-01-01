# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The documents in the database. Two devices may change the same one, so every change says which version it is based on.

A document has older versions: those that somebody gave a name, and some that Veil keeps by itself while somebody writes.
"""

from __future__ import annotations

import json
import threading
import time
import unicodedata
from collections.abc import Callable, Sequence
from typing import Any

from veil.addons.docs.formats.common import Look
from veil.addons.docs.pictures import PictureStore, dumped, shown_in
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.glances import one_line, shorten
from veil.core.i18n import number_text, t
from veil.core.text.blocks import Block, plain_text
from veil.core.text.checked import Checker, clean_text

MAX_DOCUMENTS = 5000
MAX_BLOCKS = 50_000
MAX_LETTERS = 1_500_000
MAX_ALL = 600_000_000
MAX_TITLE, MAX_FOLDER, MAX_NAME = 200, 60, 80
MAX_NAMED, MAX_OWN = 50, 12  # Versions of one document: with a name, and by itself.
BETWEEN = 20 * 60.0  # Veil keeps a version by itself at most this often.
MAX_WORDS = 10
EXCERPT = 180
PAGE = 60


def searchable(*texts: str) -> str:
    """Capital letters and different forms of the same letter make no difference."""
    return unicodedata.normalize("NFKC", "\n".join(texts)).casefold()


def line(value: object, most: int) -> str:
    if not isinstance(value, str):
        raise Problem("Veil could not read this request.")
    return one_line(clean_text(value, 4 * most))[:most].strip()


def number(value: object) -> int:
    """The number of a row, or one that nothing has."""
    if isinstance(value, str) and value.isascii() and value.isdigit() and len(value) < 16:
        return int(value)
    return value if isinstance(value, int) and not isinstance(value, bool) else -1


class DocumentStore:
    """All methods may be called by any thread."""

    def __init__(self, database: Database, pictures: PictureStore, changed: Callable[[], None]) -> None:
        self._database = database
        self._pictures = pictures
        self._changed = changed
        self._lock = threading.RLock()

    # --- Reading ---

    def find(self, search: str, folder: str, start: int, limit: int = PAGE) -> dict[str, Any]:
        """Documents and PDFs together, those with a pin first and then the newest."""
        where, values = ["1"], list[Any]()
        for word in searchable(search).split()[:MAX_WORDS]:
            where.append("instr(words, ?) > 0")
            values.append(word)
        if folder:
            where.append("folder = ?")
            values.append(folder)
        chosen = " AND ".join(where)
        every = (
            f"SELECT 'document' AS type, id, title, excerpt, folder, pinned, changed, version FROM docs_documents WHERE {chosen}"  # noqa: S608 - fixed texts
            f" UNION ALL SELECT 'paper', id, title, '', folder, pinned, changed, version FROM docs_papers WHERE {chosen}"
        )
        rows = self._database.read(f"{every} ORDER BY pinned DESC, changed DESC, type, id DESC LIMIT ? OFFSET ?", *values, *values, limit, max(0, start))  # fmt: skip
        total = self._database.read(f"SELECT COUNT(*) AS n FROM ({every})", *values, *values)[0]["n"]  # noqa: S608 - fixed texts
        return {"items": [{**dict(row), "pinned": bool(row["pinned"])} for row in rows], "total": total}

    def titles(self, search: str, start: int, limit: int) -> tuple[list[Any], int]:
        """Only documents, for other addons: the id, the title and the size of the newest ones, and how many there are."""
        words = searchable(search).split()[:MAX_WORDS]
        fits = " AND ".join(["1", *["instr(words, ?) > 0"] * len(words)])
        rows = self._database.read(
            f"SELECT id, title, LENGTH(words) AS size FROM docs_documents WHERE {fits} ORDER BY changed DESC, id DESC LIMIT ? OFFSET ?",  # noqa: S608 - fixed texts
            *words, limit, max(0, start),
        )  # fmt: skip
        return list(rows), int(
            self._database.read(f"SELECT COUNT(*) AS n FROM docs_documents WHERE {fits}", *words)[0]["n"]  # noqa: S608 - fixed texts
        )

    def folders(self) -> list[dict[str, Any]]:
        rows = self._database.read(
            "SELECT folder AS name, COUNT(*) AS count FROM (SELECT folder FROM docs_documents UNION ALL SELECT folder FROM docs_papers)"
            " WHERE folder != '' GROUP BY folder ORDER BY folder COLLATE NOCASE"
        )
        return [dict(row) for row in rows]

    def get(self, document: object) -> dict[str, Any]:
        rows = self._database.read("SELECT * FROM docs_documents WHERE id = ?", number(document))
        if not rows:
            raise Problem("This document no longer exists.", status=404, code="gone")
        row = dict(rows[0])
        row.pop("words")
        row |= {"blocks": json.loads(row.pop("body")), "look": json.loads(row["look"]), "pinned": bool(row["pinned"])}  # fmt: skip
        return row

    # --- Writing ---

    def save(self, data: dict[str, Any]) -> dict[str, Any]:
        """Make a document, or change the parts of one that are given."""
        new = self._checked(data)
        with self._lock, self._database.transaction():
            now = time.time()
            if data.get("id") is None:
                if self._database.read("SELECT COUNT(*) AS n FROM docs_documents")[0]["n"] >= MAX_DOCUMENTS:
                    raise Problem(t("Docs holds up to {most} documents. Delete some of them first.", most=number_text(MAX_DOCUMENTS)), status=507)  # fmt: skip
                old: dict[str, Any] = {"title": "", "blocks": [], "look": Look().public(), "folder": "", "pinned": False, "version": 0, "created": now, "changed": now}  # fmt: skip
                document = 0
            else:
                old = self.get(data["id"])
                document = old["id"]
                if data.get("version") != old["version"]:
                    raise Problem("This document was changed on another device.", status=409, code="changed")
            whole = {**old, **new}
            written = any(whole[name] != old[name] for name in ("title", "blocks", "look", "folder"))
            if document and whole["blocks"] != old["blocks"]:
                self._keep_by_itself(old, now)
            text = plain_text(whole["blocks"])
            body = dumped(whole["blocks"])
            self._check_room(len(body))
            values = (
                whole["title"], body, dumped(whole["look"]), whole["folder"], whole["pinned"], old["created"],
                now if written else old["changed"], old["version"] + 1, shorten(text[:1000], EXCERPT), searchable(whole["title"], whole["folder"], text),
            )  # fmt: skip
            if document:
                self._database.write(
                    "UPDATE docs_documents SET title = ?, body = ?, look = ?, folder = ?, pinned = ?, created = ?, changed = ?, version = ?, excerpt = ?, words = ? WHERE id = ?",
                    *values, document,
                )  # fmt: skip
            else:
                rows = self._database.read(
                    "INSERT INTO docs_documents (title, body, look, folder, pinned, created, changed, version, excerpt, words) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING id",
                    *values,
                )
                document = rows[0]["id"]
            self._link(document, whole["blocks"])
        self._changed()
        return self.get(document)

    def _checked(self, data: dict[str, Any]) -> dict[str, Any]:
        new: dict[str, Any] = {}
        for name, most in (("title", MAX_TITLE), ("folder", MAX_FOLDER)):
            if name in data:
                new[name] = line(data[name], most)
        if "blocks" in data:
            checker = Checker(lambda key: self._pictures.find(key) is not None, MAX_BLOCKS, MAX_LETTERS)
            new["blocks"] = checker.check(data["blocks"])
        if isinstance(data.get("look"), dict):
            new["look"] = Look.of(data["look"]).public()
        if "pinned" in data:
            new["pinned"] = data["pinned"] is True
        return new

    def _check_room(self, more: int) -> None:
        used = self._database.read(
            "SELECT (SELECT COALESCE(SUM(length(body)), 0) FROM docs_documents) + (SELECT COALESCE(SUM(length(body)), 0) FROM docs_versions) AS n"
        )
        if used[0]["n"] + more > MAX_ALL:
            raise Problem(
                "There is no more room for documents. Delete some of them, or old versions.", status=507
            )

    def _link(self, document: int, blocks: list[Block]) -> None:
        """Remember which pictures a document and its older versions show."""
        keys = shown_in(blocks)
        for row in self._database.read("SELECT body FROM docs_versions WHERE document = ? AND instr(body, '\"img\"') > 0", document):  # fmt: skip
            keys |= shown_in(json.loads(row["body"]))
        self._database.write("DELETE FROM docs_shown WHERE document = ?", document)
        for key in keys:
            self._database.write("INSERT INTO docs_shown (document, picture) VALUES (?, ?)", document, key)

    def remove(self, documents: Sequence[object]) -> None:
        with self._database.transaction():
            for document in documents:
                self._database.write("DELETE FROM docs_documents WHERE id = ?", number(document))
        self._changed()

    def copy(self, document: object) -> dict[str, Any]:
        old = self.get(document)
        title = t("Copy of {name}", name=old["title"] or t("Document"))[:MAX_TITLE]
        return self.save(
            {"title": title, "blocks": old["blocks"], "look": old["look"], "folder": old["folder"]}
        )

    # --- Older versions ---

    def versions(self, document: object) -> list[dict[str, Any]]:
        rows = self._database.read("SELECT id, name, created, length(body) AS size FROM docs_versions WHERE document = ? ORDER BY created DESC, id DESC", number(document))  # fmt: skip
        return [dict(row) for row in rows]

    def version(self, version: object) -> dict[str, Any]:
        rows = self._database.read("SELECT * FROM docs_versions WHERE id = ?", number(version))
        if not rows:
            raise Problem("This version no longer exists.", status=404, code="gone")
        row = dict(rows[0])
        blocks = json.loads(row.pop("body"))
        return {**row, "blocks": blocks, "look": json.loads(row["look"])}

    def _keep_by_itself(self, old: dict[str, Any], now: float) -> None:
        rows = self._database.read(
            "SELECT MAX(created) AS last FROM docs_versions WHERE document = ?", old["id"]
        )
        if not old["blocks"] or now - max(rows[0]["last"] or 0, old["created"]) < BETWEEN:
            return
        self._add_version(old, "", now)
        self._database.write(
            "DELETE FROM docs_versions WHERE document = ? AND name = '' AND id NOT IN (SELECT id FROM docs_versions WHERE document = ? AND name = '' ORDER BY created DESC, id DESC LIMIT ?)",
            old["id"], old["id"], MAX_OWN,
        )  # fmt: skip

    def _add_version(self, document: dict[str, Any], name: str, now: float) -> None:
        body = dumped(document["blocks"])
        self._check_room(len(body))
        self._database.write(
            "INSERT INTO docs_versions (document, name, title, body, look, created) VALUES (?, ?, ?, ?, ?, ?)",
            document["id"], name, document["title"], body, dumped(document["look"]), now,
        )  # fmt: skip

    def keep_version(self, document: object, name: object) -> None:
        words = line(name, MAX_NAME)
        if not words:
            raise Problem("Give this version a name first.")
        with self._lock, self._database.transaction():
            now = self.get(document)
            count = self._database.read("SELECT COUNT(*) AS n FROM docs_versions WHERE document = ? AND name != ''", now["id"])[0]["n"]  # fmt: skip
            if count >= MAX_NAMED:
                raise Problem(t("A document can have up to {most} versions with a name. Delete an old one first.", most=MAX_NAMED), status=507)  # fmt: skip
            self._add_version(now, words, time.time())
        self._changed()

    def go_back(self, version: object, based_on: object) -> dict[str, Any]:
        """Take an older version. What was there until now becomes a version, too, so nothing is lost."""
        with self._lock:
            old = self.version(version)
            now = self.get(old["document"])
            if based_on != now["version"]:
                raise Problem("This document was changed on another device.", status=409, code="changed")
            with self._database.transaction():
                if now["blocks"]:
                    self._add_version(now, "", time.time())
                return self.save({"id": now["id"], "version": now["version"], "title": old["title"], "blocks": old["blocks"], "look": old["look"]})  # fmt: skip

    def remove_version(self, version: object) -> int:
        with self._lock, self._database.transaction():
            old = self.version(version)
            self._database.write("DELETE FROM docs_versions WHERE id = ?", old["id"])
            self._link(old["document"], self.get(old["document"])["blocks"])
        self._changed()
        return int(old["document"])
