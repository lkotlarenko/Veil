# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""PDFs that somebody works on. The PDF itself is never changed: Veil remembers what lies on which page, and makes a new file.

A project has one or more PDFs, called sources here, and a list of pages. A page belongs to a source or is empty, can be
turned, and has things on it. What a browser sends is checked down to every number, because the helper trusts it.
"""

from __future__ import annotations

import json
import math
import re
import secrets
import shutil
import threading
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from veil.addons.docs.formats.common import FACES
from veil.addons.docs.pictures import PictureStore, dumped
from veil.addons.docs.store import MAX_FOLDER, MAX_TITLE, line, number, searchable
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.i18n import N, number_text, t
from veil.core.text.checked import clean_text
from veil.security.files import private_folder

MAX_PAPERS = 500
MAX_PAGES = 1000
MAX_SOURCES = 50
MAX_SOURCE = 512 * 1024**2
MAX_ALL = 20 * 1024**3
MAX_ITEMS, MAX_POINTS = 5000, 200_000  # Of one project.
MAX_TEXT = 10_000
MAX_SIGNATURES = 20
FAR = 20_000.0  # Points. No page is larger.
_KEY = re.compile(r"[0-9a-f]{32}")
_COLOUR = re.compile(r"[0-9a-f]{6}")
_FIELD = re.compile(r"\d{1,4}-\d{1,4}")
_WRONG = N("Veil could not read this request.")


def _part(value: object, least: float, most: float, usual: float | None = None) -> float:
    if value is None and usual is not None:
        return usual
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value) or not least <= value <= most:  # fmt: skip
        raise Problem(_WRONG)
    return round(float(value), 4)


def _choice(value: object, known: Sequence[str]) -> str:
    if not isinstance(value, str) or value not in known:
        raise Problem(_WRONG)
    return value


def _colour(value: object) -> str:
    if not isinstance(value, str) or not _COLOUR.fullmatch(value):
        raise Problem(_WRONG)
    return value


class Things:
    """Checks what lies on the pages. It counts, so that a project has an end."""

    def __init__(self, picture: Callable[[object], bool]) -> None:
        self._picture = picture
        self._items = MAX_ITEMS
        self._points = MAX_POINTS
        self.pictures: set[str] = set()

    def items(self, given: object) -> list[dict[str, Any]]:
        if not isinstance(given, list):
            raise Problem(_WRONG)
        return [item for one in given if (item := self.item(one)) is not None]

    def item(self, given: object) -> dict[str, Any] | None:
        if not isinstance(given, dict):
            raise Problem(_WRONG)
        self._items -= 1
        if self._items < 0:
            raise Problem(t("One PDF can have up to {most} things on its pages.", most=number_text(MAX_ITEMS)), status=413)  # fmt: skip
        kind = _choice(given.get("k"), ("text", "image", "ink", "mark", "shape"))
        item: dict[str, Any] = {"k": kind}
        for name in ("x", "y"):
            item[name] = _part(given.get(name), -FAR, FAR)
        for name in ("w", "h"):
            item[name] = _part(given.get(name), 1, FAR)
        if turn := _part(given.get("r"), -3600, 3600, 0) % 360:
            item["r"] = turn
        if (opacity := _part(given.get("o"), 0.05, 1, 1)) != 1:
            item["o"] = opacity
        if kind == "image":
            if not self._picture(given.get("src")):
                return None
            item["src"] = given["src"]
            self.pictures.add(item["src"])
            return item
        item["c"] = _colour(given.get("c"))
        if kind == "text":
            item |= {"text": clean_text(given.get("text"), MAX_TEXT), "size": _part(given.get("size"), 4, 400), "face": _choice(given.get("face", "sans"), FACES)}  # fmt: skip
            item |= {name: 1 for name in ("b", "i") if given.get(name)}
            if given.get("al") in {"left", "center", "right"}:
                item["al"] = given["al"]
            self._points -= len(item["text"]) // 10
        elif kind == "ink":
            item |= {"lines": self._lines(given.get("lines")), "width": _part(given.get("width"), 0.2, 100)}
        elif kind == "shape":
            item |= {"f": _choice(given.get("f"), ("rect", "oval", "line", "arrow")), "width": _part(given.get("width"), 0, 100)}  # fmt: skip
        if kind in {"text", "shape"} and given.get("fill"):
            item["fill"] = _colour(given["fill"])
        return item

    def _lines(self, given: object) -> list[list[list[float]]]:
        if not isinstance(given, list) or not given:
            raise Problem(_WRONG)
        lines = []
        for stroke in given:
            if not isinstance(stroke, list) or not stroke:
                raise Problem(_WRONG)
            self._points -= len(stroke)
            if self._points < 0:
                raise Problem("There is too much drawn in this PDF. Remove some of it.", status=413)
            if any(not isinstance(point, list) or len(point) != 2 for point in stroke):
                raise Problem(_WRONG)
            lines.append([[_part(x, -0.5, 1.5), _part(y, -0.5, 1.5)] for x, y in stroke])
        return lines


class PaperStore:
    def __init__(self, database: Database, folder: Path, pictures: PictureStore, changed: Callable[[], None]) -> None:  # fmt: skip
        self._database = database
        self._folder = private_folder(folder)
        self._pictures = pictures
        self._changed = changed
        self._lock = threading.RLock()

    # --- Sources ---

    def place(self, source: str) -> Path:
        return self._folder / f"{source}.pdf"

    def source(self, source: object) -> dict[str, Any]:
        rows = self._database.read("SELECT * FROM docs_sources WHERE id = ?", source if isinstance(source, str) and _KEY.fullmatch(source) else "")  # fmt: skip
        if not rows or not self.place(rows[0]["id"]).is_file():
            raise Problem("This PDF is not there any more.", status=404, code="gone")
        return {**dict(rows[0]), "about": json.loads(rows[0]["about"])}

    def _sources(self, paper: int) -> list[dict[str, Any]]:
        rows = self._database.read(
            "SELECT id, name, about FROM docs_sources WHERE paper = ? ORDER BY place", paper
        )
        return [{"id": row["id"], "name": row["name"], **json.loads(row["about"])} for row in rows]

    def take(self, paper: int, files: Sequence[tuple[str, Path, dict[str, Any]]]) -> list[str]:
        """Copy PDFs into a project. ``files`` have a name, a place, and what the helper said about them."""
        kept: list[str] = []
        try:
            for name, path, about in files:
                size = path.stat().st_size
                used = self._database.read("SELECT COUNT(*) AS n FROM docs_sources WHERE paper = ?", paper)[
                    0
                ]["n"]
                every = self._database.read("SELECT COALESCE(SUM(size), 0) AS n FROM docs_sources")[0]["n"]
                if used >= MAX_SOURCES or every + size > MAX_ALL:
                    raise Problem(
                        "There is no more room for PDFs in Docs. Delete some of them first.", status=507
                    )
                key = secrets.token_hex(16)
                kept.append(key)
                shutil.copyfile(path, self.place(key))
                self.place(key).chmod(0o600)
                self._database.write(
                    "INSERT INTO docs_sources (id, paper, place, name, size, about) VALUES (?, ?, ?, ?, ?, ?)",
                    key, paper, used, line(name, 200), size, dumped({"sizes": about["sizes"], "form": about["form"]}),
                )  # fmt: skip
        except BaseException:
            for key in kept:
                self._database.write("DELETE FROM docs_sources WHERE id = ?", key)
                self.place(key).unlink(missing_ok=True)
            raise
        return kept

    def tidy(self) -> None:
        """Delete files that belong to no project."""
        known = {row["id"] for row in self._database.read("SELECT id FROM docs_sources")}
        for file in self._folder.iterdir():
            if file.stem not in known and time.time() - file.stat().st_mtime > 3600:
                file.unlink(missing_ok=True)

    def restored(self) -> None:
        """After a backup came back without the large files: a project without its PDFs would show nothing."""
        for row in self._database.read("SELECT id, paper FROM docs_sources"):
            if not self.place(row["id"]).is_file():
                self._database.write("DELETE FROM docs_papers WHERE id = ?", row["paper"])

    # --- Projects ---

    def get(self, paper: object) -> dict[str, Any]:
        rows = self._database.read("SELECT * FROM docs_papers WHERE id = ?", number(paper))
        if not rows:
            raise Problem("This PDF is not there any more.", status=404, code="gone")
        row = dict(rows[0])
        row.pop("words")
        body = json.loads(row.pop("body"))
        return {**row, **body, "pinned": bool(row["pinned"]), "sources": self._sources(row["id"])}  # fmt: skip

    def make(self, title: str, files: Sequence[tuple[str, Path, dict[str, Any]]], size: tuple[float, float] | None = None) -> int:  # fmt: skip
        """Begin a project with all pages of some PDFs, or with an empty page."""
        self.tidy()
        if self._database.read("SELECT COUNT(*) AS n FROM docs_papers")[0]["n"] >= MAX_PAPERS:
            raise Problem(t("Docs holds up to {most} PDFs. Delete some of them first.", most=number_text(MAX_PAPERS)), status=507)  # fmt: skip
        now = time.time()
        name = line(title, MAX_TITLE)
        paper = self._database.read(
            "INSERT INTO docs_papers (title, body, folder, pinned, created, changed, version, words) VALUES (?, ?, '', 0, ?, ?, 1, ?) RETURNING id",
            name, '{"pages":[],"values":{}}', now, now, searchable(name),
        )[0]["id"]  # fmt: skip
        try:
            self.take(paper, files)
            pages = [{"s": source["id"], "at": at, "turn": 0, "items": []} for source in self._sources(paper) for at in range(len(source["sizes"]))]  # fmt: skip
            if size is not None:
                pages.append({"s": "", "at": 0, "size": list(size), "turn": 0, "items": []})
            self.save({"id": paper, "version": 1, "pages": pages, "values": {}})
        except BaseException:
            self.remove([paper])
            raise
        return int(paper)

    def save(self, data: dict[str, Any]) -> dict[str, Any]:
        with self._lock, self._database.transaction():
            old = self.get(data.get("id"))
            if data.get("version") != old["version"]:
                raise Problem("This PDF was changed on another device.", status=409, code="changed")
            new = {**old}
            for name, most in (("title", MAX_TITLE), ("folder", MAX_FOLDER)):
                if name in data:
                    new[name] = line(data[name], most)
            if "pinned" in data:
                new["pinned"] = data["pinned"] is True
            sources = {source["id"]: source for source in old["sources"]}
            if "pages" in data:
                things = Things(lambda key: self._pictures.find(key) is not None)
                new["pages"] = self._pages(data["pages"], sources, things)
                self._database.write("DELETE FROM docs_placed WHERE paper = ?", old["id"])
                for key in things.pictures:
                    self._database.write(
                        "INSERT INTO docs_placed (paper, picture) VALUES (?, ?)", old["id"], key
                    )
            if "values" in data:
                new["values"] = self._values(data["values"], sources)
            texts = " ".join(item["text"] for page in new["pages"] for item in page["items"] if item["k"] == "text")  # fmt: skip
            written = any(new[name] != old[name] for name in ("title", "folder", "pages", "values"))
            self._database.write(
                "UPDATE docs_papers SET title = ?, body = ?, folder = ?, pinned = ?, changed = ?, version = ?, words = ? WHERE id = ?",
                new["title"], dumped({"pages": new["pages"], "values": new["values"]}), new["folder"], new["pinned"],
                time.time() if written else old["changed"], old["version"] + 1, searchable(new["title"], new["folder"], texts), old["id"],
            )  # fmt: skip
        self._changed()
        return self.get(old["id"])

    def _pages(self, given: object, sources: dict[str, Any], things: Things) -> list[dict[str, Any]]:
        if not isinstance(given, list):
            raise Problem(_WRONG)
        if len(given) > MAX_PAGES:
            raise Problem(
                t("A PDF in Docs can have up to {most} pages.", most=number_text(MAX_PAGES)), status=413
            )
        pages = []
        for page in given:
            if not isinstance(page, dict) or page.get("turn") not in (0, 90, 180, 270):
                raise Problem(_WRONG)
            new: dict[str, Any] = {
                "s": "",
                "at": 0,
                "turn": page["turn"],
                "items": things.items(page.get("items")),
            }
            if page.get("s"):
                source, at = sources.get(page["s"]) if isinstance(page["s"], str) else None, page.get("at")
                if source is None or not isinstance(at, int) or isinstance(at, bool) or not 0 <= at < len(source["sizes"]):  # fmt: skip
                    raise Problem(_WRONG)
                new |= {"s": source["id"], "at": at}
            else:
                size = page.get("size")
                if not isinstance(size, list) or len(size) != 2:
                    raise Problem(_WRONG)
                new["size"] = [_part(side, 36, 5000) for side in size]
            pages.append(new)
        return pages

    @staticmethod
    def _values(given: object, sources: dict[str, Any]) -> dict[str, dict[str, Any]]:
        """What somebody wrote into the fields of forms, by the source and the field."""
        found: dict[str, dict[str, Any]] = {}
        for source, values in given.items() if isinstance(given, dict) else ():
            if source not in sources or not isinstance(values, dict) or len(values) > 5000:
                continue
            found[source] = {
                key: value if isinstance(value, bool) else clean_text(value, 20_000)
                for key, value in values.items()
                if isinstance(key, str) and _FIELD.fullmatch(key) and isinstance(value, bool | str)
            }
        return found

    def add_pages(
        self, paper: object, files: Sequence[tuple[str, Path, dict[str, Any]]]
    ) -> list[dict[str, Any]]:
        """Bring more PDFs into a project. The page decides where theirs go."""
        old = self.get(paper)
        keys = self.take(old["id"], files)
        return [source for source in self._sources(old["id"]) if source["id"] in keys]

    def remove(self, papers: Sequence[object]) -> None:
        gone = []
        with self._database.transaction():
            for paper in papers:
                gone += [row["id"] for row in self._database.read("SELECT id FROM docs_sources WHERE paper = ?", number(paper))]  # fmt: skip
                self._database.write("DELETE FROM docs_papers WHERE id = ?", number(paper))
        for source in gone:
            self.place(source).unlink(missing_ok=True)
        self._changed()

    # --- Signatures, for using them again ---

    def signatures(self) -> list[dict[str, Any]]:
        return [{"id": row["id"], **json.loads(row["body"])} for row in self._database.read("SELECT id, body FROM docs_signatures ORDER BY id DESC")]  # fmt: skip

    def keep_signature(self, given: object) -> None:
        item = Things(lambda _key: False).item({**given, "k": "ink", "x": 0, "y": 0} if isinstance(given, dict) else None)  # fmt: skip
        if item is None:
            raise Problem(_WRONG)
        if self._database.read("SELECT COUNT(*) AS n FROM docs_signatures")[0]["n"] >= MAX_SIGNATURES:
            raise Problem(t("Docs keeps up to {most} signatures. Delete one of them first.", most=MAX_SIGNATURES), status=507)  # fmt: skip
        body = {name: item[name] for name in ("lines", "w", "h", "c", "width")}
        self._database.write(
            "INSERT INTO docs_signatures (body, created) VALUES (?, ?)", dumped(body), time.time()
        )

    def remove_signature(self, signature: object) -> None:
        self._database.write("DELETE FROM docs_signatures WHERE id = ?", number(signature))
