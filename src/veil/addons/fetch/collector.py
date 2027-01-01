# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The link collector: links wait here in batches, are looked at, and can be changed before they get on the list."""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any
from urllib.parse import urlsplit

from veil.addons.fetch.links import MAX_LINKS, Link, checked_name, checked_sum
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.i18n import in_this_language, number_text, t
from veil.core.job import UNFINISHED, Job
from veil.core.media_types import kind_of
from veil.core.unpacking import archive_ending

LOOKING = 8  # Links that are looked at at the same time.
MAX_BATCHES = 20
MAX_WAITING = 2000  # Links of all batches together.
TELL_EVERY = 0.7  # Seconds between two news for the open pages.
# A link that nobody looked at yet, a file, a web page, and what the server does not give out.
NEW, READY, PAGE, REFUSED = "new", "ready", "page", "refused"
Look = Callable[[str], list[dict[str, Any]]]


def _public(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"], "url": row["url"], "from": row["page"], "name": row["name"], "size": row["size"], "checksum": row["checksum"],
        "state": row["state"], "page": row["state"] == PAGE, "error": row["note"], "login": bool(row["login"]), "maybe": bool(row["maybe"]),
        "chosen": bool(row["chosen"]), "host": urlsplit(row["page"] or row["url"]).netloc.removeprefix("www."),
        "kind": kind_of(row["name"]) or "", "archive": bool(archive_ending(row["name"])), "plain": row["url"].lower().startswith("http:"),
    }  # fmt: skip


class Collector:
    """Every change is written at once. Thus a batch is still there after Veil was restarted or a page was closed."""

    def __init__(self, context: AddonContext, changed: Callable[[], None]) -> None:
        self._context = context
        self._database = context.database
        self._changed = changed
        self._jobs: dict[int, str] = {}  # The search that runs for a batch.

    # --- Reading ---

    def all(self) -> list[dict[str, Any]]:
        links: dict[int, list[dict[str, Any]]] = {}
        for row in self._database.read("SELECT * FROM fetch_links ORDER BY batch, place, id"):
            links.setdefault(row["batch"], []).append(_public(row))
        return [
            {"id": row["id"], "name": row["name"], "job": self._job(row["id"]), "links": links.get(row["id"], [])}
            for row in self._database.read("SELECT id, name FROM fetch_batches ORDER BY id DESC")
        ]  # fmt: skip

    def _job(self, batch: int) -> str:
        job = self._context.job(self._jobs.get(batch, ""))
        return job.id if job is not None and job.state in UNFINISHED else ""

    def name_of(self, batch: int) -> str:
        rows = self._database.read("SELECT name FROM fetch_batches WHERE id = ?", batch)
        if not rows:
            raise Problem("This batch is not there any more.", status=404)
        return str(rows[0]["name"])

    def chosen(self, batch: int) -> list[dict[str, Any]]:
        return [
            _public(row)
            for row in self._database.read(
                "SELECT * FROM fetch_links WHERE batch = ? AND chosen = 1 AND state IN (?, ?) ORDER BY place, id",
                batch, READY, PAGE,
            )
        ]  # fmt: skip

    # --- Changes by people ---

    def add(self, links: Sequence[Link]) -> int:
        """Begin a new batch with these links."""
        with self._database.transaction():
            count = self._database.read("SELECT COUNT(*) AS n FROM fetch_links")[0]["n"]
            batches = self._database.read("SELECT COUNT(*) AS n FROM fetch_batches")[0]["n"]
            if count + len(links) > MAX_WAITING or batches >= MAX_BATCHES:
                raise Problem("The link collector is full. Start or remove some batches first.", status=409)
            self._database.write(
                "INSERT INTO fetch_batches (name, created) VALUES (?, ?)", _name(links), time.time()
            )
            batch = int(self._database.read("SELECT last_insert_rowid() AS id")[0]["id"])
            for place, link in enumerate(links):
                self._insert(batch, place, link.url, link.checksum, {"url": link.url, "name": link.url}, NEW)
        self._changed()
        return batch

    def _insert(
        self, batch: int, place: int, asked: str, checksum: str, file: Mapping[str, Any], state: str
    ) -> None:
        maybe = bool(file.get("maybe"))
        self._database.write(
            "INSERT INTO fetch_links (batch, place, asked, url, page, name, size, checksum, state, note, login, maybe, chosen)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            batch, place, asked, file["url"], file.get("from") or "", file["name"], file.get("size", -1), checksum, state,
            file.get("error") or "", int(bool(file.get("login"))), int(maybe), int(state in {NEW, READY} and not maybe),
        )  # fmt: skip

    def change(self, batch: int, data: Mapping[str, Any]) -> None:
        """Give a batch another name, choose files, or change one of them."""
        self.name_of(batch)
        ids = data.get("ids")
        if ids is not None and (
            not isinstance(ids, list)
            or len(ids) > MAX_WAITING
            or not all(isinstance(one, int) and 0 <= one < 2**62 for one in ids)
        ):
            raise Problem("Choose at least one file.")
        with self._database.transaction():
            if isinstance(data.get("name"), str) and ids is None:
                name = " ".join(data["name"].split())[:100]
                if not name:
                    raise Problem("Give it a name.")
                self._database.write("UPDATE fetch_batches SET name = ? WHERE id = ?", name, batch)
            for one in ids or ():
                if isinstance(data.get("chosen"), bool):
                    self._set(batch, one, "chosen", int(data["chosen"]))
                if "name" in data:
                    self._set(batch, one, "name", checked_name(data["name"]))
                if "checksum" in data:
                    self._set(batch, one, "checksum", checked_sum(data["checksum"]))
        self._changed()

    def _set(self, batch: int, link: int, column: str, value: str | int) -> None:
        """The name of the column is written in the program, never by anybody else."""
        self._database.write(f"UPDATE fetch_links SET {column} = ? WHERE id = ? AND batch = ?", value, link, batch)  # fmt: skip  # noqa: S608

    def stop(self, batch: int) -> None:
        """End the search. The links stay, and can be looked at later."""
        if job := self._job(batch):
            self._context.stop_job(job)

    def remove(self, batch: int) -> None:
        self.stop(batch)
        self._database.write("DELETE FROM fetch_batches WHERE id = ?", batch)
        self._changed()

    def started(self, batch: int) -> None:
        """Its files are on the list. Only those that still wait for a login stay here."""
        with self._database.transaction():
            self._database.write("DELETE FROM fetch_links WHERE batch = ? AND login = 0", batch)
            self._database.write(
                "DELETE FROM fetch_batches WHERE id = ? AND NOT EXISTS (SELECT 1 FROM fetch_links WHERE batch = fetch_batches.id)",
                batch,
            )
        self._changed()

    # --- Looking at the links ---

    def look(self, batch: int, title: str, ids: Sequence[int] | None = None) -> Job:
        """Look at the links that are new or were refused, or at these. What is known of them is forgotten."""
        self.name_of(batch)
        if self._job(batch):
            raise Problem("Fetch is looking at these links already.", status=409)
        with self._database.transaction():
            rows = self._database.read("SELECT * FROM fetch_links WHERE batch = ? ORDER BY place, id", batch)
            again = {
                row["asked"]: row
                for row in rows
                if (row["id"] in ids if ids is not None else row["state"] in {NEW, REFUSED})
            }
            if not again:
                raise Problem("There is nothing more to look at.")
            for asked, row in again.items():
                # Other files of the same page that are known already stay as they are.
                self._database.write(
                    "DELETE FROM fetch_links WHERE batch = ? AND asked = ? AND (id = ? OR state IN (?, ?))",
                    batch, asked, row["id"], NEW, REFUSED,
                )  # fmt: skip
                self._insert(batch, row["place"], asked, row["checksum"], {"url": asked, "name": asked}, NEW)
        job = self._context.submit("look", {"batch": batch}, title=title, total=len(again))
        self._jobs[batch] = job.id
        self._changed()
        return job

    def run(self, job: Job, batch: int, behind: Look) -> dict[str, Any]:
        rows = self._database.read(
            "SELECT * FROM fetch_links WHERE batch = ? AND state = ? ORDER BY place, id", batch, NEW
        )
        if not rows:
            return {"batch": batch, "links": [], "more": 0}
        pool = ThreadPoolExecutor(min(LOOKING, len(rows)), "fetch-look")
        more, told = 0, time.monotonic()
        try:
            waiting = {pool.submit(in_this_language(behind), row["asked"]): row for row in rows}
            for done, future in enumerate(as_completed(waiting), 1):
                job.check()
                files = future.result()
                more += self._found(batch, waiting[future], files)
                job.progress(done, current=str(files[0]["name"]))
                if time.monotonic() - told > TELL_EVERY:
                    told = time.monotonic()
                    self._changed()
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
            self._jobs.pop(batch, None)
            self._changed()
        rows = self._database.read("SELECT * FROM fetch_links WHERE batch = ? ORDER BY place, id", batch)
        return {"batch": batch, "links": [_public(row) for row in rows], "more": more}

    def _found(self, batch: int, row: Any, files: Sequence[Mapping[str, Any]]) -> int:
        """Put what is behind a link in its place. Several pages can have the same file. Return how many were too many."""
        left = 0
        with self._database.transaction():
            there = self._database.read(
                "SELECT id, chosen, name, asked FROM fetch_links WHERE id = ?", row["id"]
            )
            if not there:
                return 0  # It was removed in the meantime.
            self._database.write("DELETE FROM fetch_links WHERE id = ?", row["id"])
            known = {one["url"]: (one["id"], one["place"]) for one in self._database.read("SELECT id, url, place FROM fetch_links WHERE batch = ? AND state <> ?", batch, NEW)}  # fmt: skip
            count = self._database.read("SELECT COUNT(*) AS n FROM fetch_links WHERE batch = ?", batch)[0][
                "n"
            ]
            for file in files:
                if same := known.get(file["url"]):
                    # It belongs to the first link that leads to it, whichever answer came first.
                    if same[1] > row["place"]:
                        self._database.write(
                            "UPDATE fetch_links SET place = ?, asked = ?, page = ? WHERE id = ?",
                            row["place"], row["asked"], file.get("from") or "", same[0],
                        )  # fmt: skip
                    continue
                if count >= MAX_LINKS:
                    left += 1
                    continue
                known[file["url"]] = (0, row["place"])
                count += 1
                state = REFUSED if file["error"] else PAGE if file["page"] else READY
                # A checksum belongs to one file.
                checksum = row["checksum"] if len(files) == 1 else ""
                self._insert(batch, row["place"], row["asked"], checksum, file, state)
        return left


def _name(links: Sequence[Link]) -> str:
    """What a batch is called until somebody says something better: the website, if all links lead to one."""
    hosts = {urlsplit(link.url).netloc.removeprefix("www.") for link in links}
    return next(iter(hosts))[:100] if len(hosts) == 1 else t("Batch of {count} links", count=number_text(len(links)))  # fmt: skip
