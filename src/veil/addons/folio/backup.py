# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Saves the library as one JSON file, and takes over such a file or a backup of Aidoku.

A backup has everything that somebody did in Folio, but no books and no passwords. Restoring only adds:
what was read here stays read, and notes and statuses that are here already win.
"""

from __future__ import annotations

import json
import math
import re
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from veil.addons.folio import opds
from veil.addons.folio.chapters import Chapter
from veil.addons.folio.feeds import feed_id
from veil.addons.folio.library import Library
from veil.addons.folio.repositories import Repositories, index_address
from veil.addons.folio.schema import (
    MAX_ABOUT,
    MAX_FEEDS,
    MAX_NAME,
    MAX_NOTE,
    MAX_NOTES,
    MAX_PAGES,
    MAX_REPOSITORIES,
    MAX_SHELVES,
    MAX_WORK_CHAPTERS,
    MODES,
    STATES,
    STATUSES,
)
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.i18n import N, t
from veil.core.jobs import Job
from veil.core.process import ProcessError

MEMORY = 2 * 1024**3
TIMEOUT = 300.0
MAX_LINE = 64 * 1024**2
MAX_KEY = 4000
PROBLEMS = {
    "damaged": N("This backup is damaged. Try another one."),
    "large": N("This backup is too large."),
    "other": N("This is not a backup of Folio or Aidoku."),
    "newer": N("This backup was made by a newer version of Veil. Update Veil first."),
}
_ORIGIN = re.compile(r"own|folder|feed:[0-9a-f]{16}|ext:[\w.-]{1,100}")
_WORK = ("key", "title", "about", "state", "rating", "mode", "link", "cover", "extra", "status", "notes", "chosen_mode",
         "added", "opened", "changed")  # fmt: skip
_CHAPTER = (
    "key",
    "title",
    "number",
    "volume",
    "language",
    "team",
    "published",
    "link",
    "extra",
    "pages",
    "page",
    "opened",
)


class Backup:
    def __init__(
        self, context: AddonContext, library: Library, folders: Callable[[], dict[int, Path]],
        repositories: Repositories,
    ) -> None:  # fmt: skip
        self._context = context
        self._database = context.database
        self._library = library
        self._folders = folders
        self._repositories = repositories

    # --- Saving ---

    def save(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        works = self._database.read(
            "SELECT * FROM folio_works w WHERE kept = 1 OR opened > 0 OR notes <> '' OR EXISTS (SELECT 1 FROM folio_marks m"
            " JOIN folio_chapters c ON c.id = m.chapter WHERE c.work = w.id) ORDER BY id"
        )
        job.progress(done=0, total=len(works))
        name = t("Folio {strftime}.json", strftime=time.strftime("%Y-%m-%d"))
        folders = {
            str(row["id"]): Path(row["path"]).name
            for row in self._database.read("SELECT * FROM folio_folders")
        }
        head = {
            "format": "veil-folio", "version": 1, "created": time.time(),
            "shelves": [row["name"] for row in self._database.read("SELECT name FROM folio_shelves ORDER BY place, id")],
            "feeds": [dict(row) for row in self._database.read("SELECT name, url, user FROM folio_feeds ORDER BY name")],
            "repositories": [{"name": item["name"], "url": item["url"]} for item in self._repositories.all()],
        }  # fmt: skip
        with (job.folder / name).open("x", encoding="utf-8") as file:
            file.write(json.dumps(head, ensure_ascii=False)[:-1] + ', "works": [')
            for done, work in enumerate(works, start=1):
                text = json.dumps(self._describe(work, folders), ensure_ascii=False)
                job.check(len(text))
                file.write(("" if done == 1 else ",") + "\n" + text)
                job.progress(done=done)
            file.write("\n]}\n")
        job.file = name
        return {"works": len(works), "name": name}

    def _describe(self, work: Any, folders: Mapping[str, str]) -> dict[str, Any]:
        found: dict[str, Any] = {name: work[name] for name in _WORK if work[name] or name == "key"}
        found.update(origin=work["origin"], kept=bool(work["kept"]))
        if work["origin"] == "folder":
            # The place of a folder on this computer stays private. Its name is enough to find it again.
            number, _, rest = work["key"].partition("/")
            found.update(key=rest, folder=folders.get(number, ""))
        for name in ("people", "tags"):
            found[name] = json.loads(work[name])
        found["shelves"] = [row["name"] for row in self._database.read(
            "SELECT s.name FROM folio_shelves s JOIN folio_shelved h ON h.shelf = s.id WHERE h.work = ?", work["id"]
        )]  # fmt: skip
        marks: dict[int, list[dict[str, Any]]] = {}
        for mark in self._database.read(
            "SELECT m.* FROM folio_marks m JOIN folio_chapters c ON c.id = m.chapter WHERE c.work = ?",
            work["id"],
        ):
            marks.setdefault(mark["chapter"], []).append(
                {name: mark[name] for name in ("page", "note", "created")}
            )
        found["chapters"] = [
            {**{name: row[name] for name in _CHAPTER if row[name] or name == "key"}, "read": bool(row["read"]),
             **({"marks": marks[row["id"]]} if row["id"] in marks else {})}
            for row in self._database.read("SELECT * FROM folio_chapters WHERE work = ? ORDER BY place", work["id"])
        ]  # fmt: skip
        return found

    # --- Restoring ---

    def restore(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        file = self._context.inputs.open(params["ref"])
        lines = job.folder / "lines.jsonl"
        last = b""
        with lines.open("xb") as output:

            def hear(data: bytes) -> None:
                nonlocal last
                output.write(data)
                last = (last + data)[-200:]

            try:
                self._context.run_script(
                    job, "backup_reader.py", json.dumps({"path": str(file.path)}).encode() + b"\n",
                    timeout=TIMEOUT, watch=hear, memory=MEMORY,
                )  # fmt: skip
            except ProcessError as exc:
                job.check()
                raise Problem(PROBLEMS["large"]) from exc
        try:
            end = json.loads(last.splitlines()[-1])
        except (IndexError, ValueError):
            end = {}
        if end.get("finished") is not True:
            raise Problem(PROBLEMS.get(str(end.get("problem")), PROBLEMS["damaged"]))
        count, missing = 0, set[str]()
        folders = {path.name: number for number, path in self._folders().items()}
        with lines.open("rb") as stream:
            while line := stream.readline(MAX_LINE):
                job.check()
                part = json.loads(line)
                if isinstance(work := part.get("work"), dict):
                    if work.get("origin") == "folder":
                        name = _text(work.get("folder"), MAX_KEY)
                        if name not in folders:
                            missing.add(name)
                            continue
                        work["key"] = f"{folders[name]}/{_text(work.get('key'), MAX_KEY)}"
                    count += self._take(work)
                    job.progress(done=count, current=_text(work.get("title"), 200))
                else:
                    self._take_head(part)
        if file.ref.startswith("upload:"):
            self._context.inputs.remove(file.ref)
        self._context.tell_pages()
        sources = self._database.read(
            "SELECT DISTINCT substr(origin, 5) AS id FROM folio_works WHERE kept = 1 AND origin LIKE 'ext:%'"
        )
        return {
            "works": count,
            "missing": sorted(missing)[:20],
            "extensions": [row["id"] for row in sources][:50],
        }

    def _take_head(self, part: dict[str, Any]) -> None:
        for name in _list(part.get("shelves"), MAX_SHELVES):
            self._shelf(name)
        for feed in _list(part.get("feeds"), MAX_FEEDS):
            if not isinstance(feed, dict):
                continue
            url = _text(feed.get("url"), MAX_KEY)
            count = self._database.read("SELECT COUNT(*) AS n FROM folio_feeds")[0]["n"]
            if url.startswith("https://") and opds.complete(url, url) == url and count < MAX_FEEDS:
                self._database.write(
                    "INSERT OR IGNORE INTO folio_feeds VALUES (?, ?, ?, ?, ?)", feed_id(url),
                    _text(feed.get("name"), MAX_NAME) or "Catalog", url, _text(feed.get("user"), 200), time.time(),
                )  # fmt: skip

        known = {item["url"] for item in self._repositories.all()}
        for item in _list(part.get("repositories"), MAX_REPOSITORIES):
            # Aidoku only has the addresses. Nothing is opened here, and extensions stay switched off.
            found, title = (item.get("url"), item.get("name")) if isinstance(item, dict) else (item, "")
            try:
                address = index_address(_text(found, MAX_KEY))
                if address not in known:
                    self._repositories.remember(address, _text(title, MAX_NAME))
                    known.add(address)
            except (Problem, ValueError):
                continue

    def _shelf(self, name: object) -> int:
        """Return the id of the shelf with this name, or 0 if there cannot be one."""
        text = " ".join(_text(name, MAX_NAME).split())
        for row in self._database.read("SELECT id, name FROM folio_shelves"):
            if row["name"].casefold() == text.casefold():
                return int(row["id"])
        try:
            return self._library.save_shelf(text)
        except Problem:
            return 0

    def _take(self, data: dict[str, Any]) -> int:
        """Add one work, or complete the one that is here. Return 1 if it was taken."""
        origin, key = _text(data.get("origin"), 120), _text(data.get("key"), MAX_KEY)
        if not _ORIGIN.fullmatch(origin) or not key:
            return 0
        online = origin not in {"own", "folder"}
        with self._database.transaction():
            known = self._database.read(
                "SELECT id FROM folio_works WHERE origin = ? AND key = ?", origin, key
            )
            kept = data.get("kept") is not False
            work = self._library.work(
                origin, key, _text(data.get("title"), 500), _moment(data.get("added")) or None, kept=kept
            )
            if not known:
                self._library.describe(work, {
                    **{name: _text(data.get(name), limit) for name, limit in
                       (("title", 500), ("about", MAX_ABOUT), ("extra", 20_000), ("link", 2000), ("cover", 4000))},
                    "people": [_text(item, 200) for item in _list(data.get("people"), 50)],
                    "tags": [_text(item, 100) for item in _list(data.get("tags"), 200)],
                    "state": _one(data.get("state"), STATES), "mode": _one(data.get("mode"), MODES),
                    "rating": _number(data.get("rating"), 3),
                })  # fmt: skip
            row = self._library.row(work)
            self._database.write(
                "UPDATE folio_works SET kept = MAX(kept, ?), status = ?, notes = ?, chosen_mode = ?, opened = MAX(opened, ?),"
                " changed = MAX(changed, ?), checked = CASE WHEN ? THEN checked ELSE 0 END WHERE id = ?",
                kept, row["status"] or _one(data.get("status"), STATUSES), row["notes"] or _text(data.get("notes"), MAX_NOTES),
                row["chosen_mode"] or _one(data.get("chosen_mode"), MODES), _moment(data.get("opened")),
                _moment(data.get("changed")), bool(known), work,
            )  # fmt: skip
            for name in _list(data.get("shelves"), MAX_SHELVES):
                if shelf := self._shelf(name):
                    self._database.write("INSERT OR IGNORE INTO folio_shelved VALUES (?, ?)", shelf, work)
            self._take_chapters(work, [item for item in _list(data.get("chapters"), MAX_WORK_CHAPTERS)
                                       if isinstance(item, dict)], online)  # fmt: skip
        return 1

    def _take_chapters(self, work: int, items: list[dict[str, Any]], online: bool) -> None:
        here = {
            row["key"]: row
            for row in self._database.read("SELECT * FROM folio_chapters WHERE work = ?", work)
        }
        if online and not here:
            self._library.update_chapters(
                work, [_chapter(item) for item in items if _text(item.get("key"), MAX_KEY)], ordered=True
            )
        for item in items:
            key = _text(item.get("key"), MAX_KEY)
            opened, page = _moment(item.get("opened")), int(_number(item.get("page"), MAX_PAGES))
            used = item.get("read") is True or opened or page or item.get("marks")
            if not key or not used:
                continue
            if not online and key not in here:
                # Its file is not here yet. What was read waits for it.
                self._database.write(
                    "INSERT INTO folio_chapters (work, key, title, number, volume, kind, gone, added) VALUES (?, ?, ?, ?, ?, ?, 1, ?)",
                    work, key, _text(item.get("title"), 500), _float(item.get("number")), _float(item.get("volume")),
                    "zip", time.time(),
                )  # fmt: skip
            self._database.write(
                "UPDATE folio_chapters SET page = CASE WHEN ? >= opened THEN ? ELSE page END, read = MAX(read, ?),"
                " opened = MAX(opened, ?) WHERE work = ? AND key = ?",
                opened, page, item.get("read") is True, opened, work, key,
            )  # fmt: skip
            for mark in _list(item.get("marks"), 1000):
                if isinstance(mark, dict):
                    self._database.write(
                        "INSERT OR IGNORE INTO folio_marks (chapter, page, note, created)"
                        " SELECT id, ?, ?, ? FROM folio_chapters WHERE work = ? AND key = ?",
                        int(_number(mark.get("page"), MAX_PAGES)), _text(mark.get("note"), MAX_NOTE),
                        _moment(mark.get("created")) or time.time(), work, key,
                    )  # fmt: skip


# --- Nothing in a backup is trusted ---


def _text(value: object, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    return value.encode("utf-8", "ignore").decode()[:limit]


def _list(value: object, limit: int) -> list[Any]:
    return value[:limit] if isinstance(value, list) else []


def _float(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        return None
    return float(value) if 0 <= value < 100_000 else None


def _number(value: object, most: int) -> int:
    return int(min(_float(value) or 0, most))


def _moment(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        return 0.0
    return max(0.0, min(float(value), time.time()))


def _one(value: object, allowed: tuple[str, ...]) -> str:
    return value if isinstance(value, str) and value in allowed else ""


def _chapter(item: dict[str, Any]) -> Chapter:
    return Chapter(
        key=_text(item.get("key"), MAX_KEY), title=_text(item.get("title"), 500), number=_float(item.get("number")),
        volume=_float(item.get("volume")), language=_text(item.get("language"), 20), team=_text(item.get("team"), 200),
        published=_moment(item.get("published")), link=_text(item.get("link"), 2000), locked=item.get("locked") is True,
        pages=_number(item.get("pages"), MAX_PAGES), extra=_text(item.get("extra"), 20_000),
    )  # fmt: skip
