# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Jobs that bring books into the library: reading what files say about themselves, and taking copies."""

from __future__ import annotations

import math
import time
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from veil.addons.folio.books import Books
from veil.addons.folio.library import Library
from veil.addons.folio.names import parse
from veil.addons.folio.schema import MAX_NAME, MAX_TITLE
from veil.addons.folio.store import BookStore
from veil.core.batch import Batch
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.i18n import in_this_language, t
from veil.core.inputs import InputFile
from veil.core.jobs import Job

PARALLEL = 3
PART = 60
KINDS = {".cbz": "zip", ".pdf": "pdf"}
# What ComicInfo.xml says about the age of readers. The rest is unknown.
RATINGS = {
    "everyone": 1, "everyone 10+": 1, "g": 1, "kids to adults": 1, "early childhood": 1, "pg": 1, "teen": 1,
    "m": 2, "ma15+": 2, "mature 17+": 2, "adults only 18+": 3, "r18+": 3, "x18+": 3,
}  # fmt: skip


def number_in(text: object) -> float | None:
    """Read a number that a file claims to have."""
    try:
        value = float(str(text).replace(",", "."))
    except ValueError:
        return None
    return value if math.isfinite(value) and 0 <= value < 100_000 else None


def split(*texts: object) -> list[str]:
    names = [name.strip() for text in texts for name in str(text or "").replace(";", ",").split(",")]
    return list(dict.fromkeys(name for name in names if name))


def details_of_work(details: Mapping[str, str], single: bool) -> dict[str, Any]:
    """Translate what a file says about its series."""
    manga = details.get("manga", "").casefold()
    link = details.get("link", "").split(" ")[0]
    return {
        "title": details.get("series") or (details.get("title") if single else ""),
        "people": split(details.get("writers"), details.get("artists")),
        "tags": split(details.get("genres"), details.get("tags")),
        "about": details.get("about", ""),
        "mode": "rtl" if manga == "yesandrighttoleft" else "ltr" if manga == "no" else "",
        "link": link if link.startswith("https://") and len(link) < 2000 else "",
        "rating": RATINGS.get(details.get("rating", "").casefold(), 0),
    }


class Taker:
    def __init__(self, context: AddonContext, library: Library, books: Books, store: BookStore) -> None:
        self._context = context
        self._database = context.database
        self._library = library
        self._books = books
        self._store = store

    # --- What files say ---

    def unknown(self) -> int:
        return int(
            self._database.read("SELECT COUNT(*) AS n FROM folio_chapters WHERE known = 0 AND gone = 0")[0][
                "n"
            ]
        )

    def learn(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        """Open every new file once: how many pages it has, and what it says about its series."""
        done, total = 0, self.unknown()
        job.progress(done=0, total=total)
        with ThreadPoolExecutor(PARALLEL, "folio") as pool:
            last = 0
            while rows := self._database.read(
                "SELECT id FROM folio_chapters WHERE known = 0 AND gone = 0 AND id > ? ORDER BY id LIMIT ?",
                last,
                PART,
            ):
                last = rows[-1]["id"]
                for _ in pool.map(
                    in_this_language(lambda chapter: self._learn(job, chapter)), [row["id"] for row in rows]
                ):
                    done += 1
                    job.progress(done=done, total=max(total, done))
                job.check()
                self._context.tell_pages()
        return {"files": done}

    def _learn(self, job: Job, chapter: int) -> None:
        if job.stopping:
            return
        try:
            row = self._library.chapter(chapter)
            path, kind = self._books.locate(row)
            found = self._books.look(path, kind, job=job)
        except Problem as exc:
            self._database.write(
                "UPDATE folio_chapters SET known = 1, problem = ? WHERE id = ?", str(exc), chapter
            )
            return
        self.describe(row, found)

    def describe(self, row: Any, found: Mapping[str, Any]) -> None:
        details = {str(name): str(value) for name, value in dict(found["details"]).items()}
        single = row["place"] == 0
        number, volume = number_in(details.get("number")), number_in(details.get("volume"))
        with self._database.transaction():
            self._database.write(
                "UPDATE folio_chapters SET known = 1, problem = '', pages = ?, front = ?, title = ?,"
                " number = COALESCE(?, number), volume = COALESCE(?, volume), language = ? WHERE id = ?",
                found["pages"], max(0, int(found["cover"])), (details.get("title") or row["title"])[:MAX_TITLE],
                # Many programs write the year of the volume there.
                number, volume if volume is not None and volume < 1000 else None,
                details.get("language", "")[:20], row["id"],
            )  # fmt: skip
            if single and details:
                alone = (
                    len(
                        self._database.read(
                            "SELECT id FROM folio_chapters WHERE work = ? LIMIT 2", row["work"]
                        )
                    )
                    == 1
                )
                self._library.describe(row["work"], details_of_work(details, alone))
            if (number, volume) != (None, None):
                self._library.put_in_order(row["work"])

    # --- Files that the user hands over ---

    def take(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        """Copy comics into Folio. The originals stay where they are."""
        batch, works = Batch(job), set[int]()
        job.progress(done=0, total=len(params["refs"]))

        def add(ref: str) -> None:
            file = self._context.inputs.open(ref)
            works.add(self._take(job, file))
            if ref.startswith("upload:"):
                self._context.inputs.remove(ref)

        for ref, name in params["refs"]:
            batch.count(name, lambda ref=ref: add(ref))  # type: ignore[misc]
        self._context.tell_pages()
        if batch.failed == len(params["refs"]):
            raise Problem(batch.failures[0]["error"])
        return {**batch.result(), "work": works.pop() if len(works) == 1 else 0}

    def _take(self, job: Job, file: InputFile) -> int:
        kind = KINDS.get(Path(file.name).suffix.lower())
        if kind is None:
            raise Problem(t("“{name}” is not a comic that Folio can open.", name=file.name))
        self._store.check_room(file.size)
        found = self._books.look(file.path, kind, job=job)
        name = parse(Path(file.name).stem)
        series = str(found["details"].get("series") or name.series or Path(file.name).stem)[: MAX_NAME * 2]
        stored = self._store.add(file.path, kind, job.check)
        try:
            with self._database.transaction():
                now = time.time()
                work = self._library.work("own", series.casefold(), series, now)
                known = self._database.read(
                    "SELECT id, file FROM folio_chapters WHERE work = ? AND key = ?", work, file.name
                )
                if known:  # The same file again: a better copy. What was read stays.
                    self._database.write(
                        "UPDATE folio_chapters SET file = ?, size = ?, modified = ?, gone = 0 WHERE id = ?",
                        stored, file.size, now, known[0]["id"],
                    )  # fmt: skip
                else:
                    self._database.write(
                        "INSERT INTO folio_chapters (work, key, title, number, volume, kind, size, modified, file, added)"
                        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        work, file.name, name.title, name.number, name.volume, kind, file.size, now, stored, now,
                    )  # fmt: skip
                self._database.write("UPDATE folio_works SET changed = ? WHERE id = ?", now, work)
                self._library.put_in_order(work)
        except BaseException:
            self._store.remove([stored])
            raise
        if known and known[0]["file"]:
            self._store.remove([known[0]["file"]])
        row = self._database.read(
            "SELECT id FROM folio_chapters WHERE work = ? AND key = ?", work, file.name
        )[0]
        self.describe(self._library.chapter(row["id"]), found)
        return work
