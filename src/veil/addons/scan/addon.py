# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Scan: photograph paper with a phone, and get clean pages on every device.

The browser finds the paper and makes the page, because it has the photo already. Nothing that a browser sends is
kept as it is: every picture is read and written again by a separate process, which also removes the details of the
camera and the place.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any

from veil.addons.scan.recipe import read_recipe
from veil.addons.scan.store import MAX_PAGES, MIGRATION, Pictures, ScanStore
from veil.addons.scan.texts import TEXTS, PageTexts
from veil.core.contract import Addon, AddonContext, Call, FileReply, OwnFiles, Reply, Route
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.finding import Found, Query
from veil.core.inputs import FilePage, OfferedFile
from veil.core.jobs import Job, JobHandler
from veil.core.media.arriving import Arrival, Arrivals
from veil.core.media.pictures import PictureOptions, ask_for_picture, picture_workers, write_picture
from veil.core.recognition import MAX_LANGUAGES

EDGE = 4000  # The longest side of a kept photo. Phones could not open larger ones.
SMALL = 480
MEMORY = 2 * 1024**3
MAX_REMOVED = 2000
_UNSAFE = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


class ScanAddon(Addon):
    migrations = (MIGRATION, TEXTS)
    own_files = (
        OwnFiles("pages", "Scanned pages", "pages", tables=("scan_documents", "scan_pages", "scan_texts")),
    )

    @classmethod
    def restored(cls, database: Database, storage: Path) -> None:
        for row in database.read("SELECT id FROM scan_pages"):
            if not (storage / "pages" / str(row["id"])).is_dir():
                database.write("DELETE FROM scan_pages WHERE id = ?", row["id"])
        database.write("DELETE FROM scan_texts WHERE page NOT IN (SELECT id FROM scan_pages)")
        database.write("DELETE FROM scan_documents WHERE id NOT IN (SELECT document FROM scan_pages)")

    def __init__(self, context: AddonContext) -> None:
        super().__init__(context)
        self.store = ScanStore(context.database, context.storage, context.tell_pages)
        self.texts = PageTexts(context.database, self.store, context.tell_pages)
        self.workers = picture_workers(2, MEMORY)
        self.arrivals = Arrivals(context.cache / "incoming")

    def find_items(self, query: Query) -> Sequence[Found]:
        """Documents by their name, and then pages by their text."""
        named = [
            Found(row["name"], f"document/{row['id']}", f"{row['pages']} {'page' if row['pages'] == 1 else 'pages'}")
            for row in self.store.documents(" ".join(query.words))[: query.limit]
        ]  # fmt: skip
        return [*named, *self.texts.find(query)]

    @property
    def routes(self) -> Sequence[Route]:
        return (
            Route("GET", "documents", lambda call: {"documents": [self._listed(item) for item in self.store.documents()]}),
            Route("GET", "document", lambda call: self._opened(call.number("id", -1))),
            Route("GET", "page", lambda call: {"page": self._shown(self.store.page(call.number("id", -1)))}),
            Route("POST", "create", lambda call: {"document": self.store.create(call.text("name", 500))}),
            Route("POST", "rename", self.rename),
            Route("POST", "remove", self.remove),
            Route("POST", "order", self.order),
            Route("POST", "remove-page", self.remove_page),
            Route("POST", "photo", upload=self.receive_photo),
            Route("POST", "result", upload=self.receive_result),
            Route("POST", "bring", self.bring),
            Route("GET", "picture/{id}", self.picture),
            Route("GET", "languages", self.languages),
            Route("GET", "text", lambda call: self.texts.texts(call.number("id", -1), max(0, call.number("from", 0)))),
            Route("GET", "words", lambda call: self.texts.words(call.number("page", -1))),
            Route("POST", "recognise", self.recognise),
            Route("POST", "cards", self.cards),
        )  # fmt: skip

    @property
    def job_handlers(self) -> Mapping[str, JobHandler]:
        return {"recognise": JobHandler(self._run_recognise, timeout=6 * 3600.0)}

    def close(self) -> None:
        self.workers.close()

    # --- What pages get ---

    def _listed(self, document: dict[str, Any]) -> dict[str, Any]:
        cover = document["cover"]
        return {**document, "cover": self._address(self.store.page(cover), "small") if cover else ""}

    def _opened(self, document: int) -> Reply:
        found = self.store.document(document)
        states = self.texts.states(document)
        none = {"text": "", "read": 0}
        pages = [{**self._shown(page), **states.get(page["id"], none)} for page in self.store.pages(document)]
        return {"document": found, "pages": pages}

    def _shown(self, page: dict[str, Any]) -> dict[str, Any]:
        addresses = {name: self._address(page, name) for name in ("photo", "page", "small")}
        return {**page, "addresses": addresses}

    def _address(self, page: dict[str, Any], what: str) -> str:
        return f"/api/addons/{self.id}/picture/{page['id']}?what={what}&v={page['version']}"

    # --- Documents ---

    def rename(self, call: Call) -> Reply:
        return {"document": self.store.rename(call.number("id", -1), call.text("name", 500))}

    def remove(self, call: Call) -> Reply:
        ids = call.data.get("ids")
        if (
            not isinstance(ids, list)
            or not 0 < len(ids) <= MAX_REMOVED
            or not all(type(item) is int for item in ids)
        ):
            raise Problem("Choose at least one document.")
        self.store.remove(ids)
        return {}

    def order(self, call: Call) -> Reply:
        document = call.number("id", -1)
        self.store.order(document, call.data.get("pages"))
        return self._opened(document)

    def remove_page(self, call: Call) -> Reply:
        self.store.remove_page(call.number("id", -1))
        return {}

    # --- Pictures ---

    def receive_photo(self, call: Call, length: int) -> Arrival:
        document = call.number("document", -1)
        self.store.check_room(document)
        return self.arrivals.receive(
            length, lambda path: {"page": self._shown(self.store.add(document, self._read(path)))}
        )

    def receive_result(self, call: Call, length: int) -> Arrival:
        page, version = call.number("page", -1), call.number("version", -1)
        recipe = read_recipe(call.text("recipe", 1000))
        self.store.page(page)
        return self.arrivals.receive(
            length,
            lambda path: {"page": self._shown(self.store.finish(page, version, recipe, self._read(path, 88)))},
        )  # fmt: skip

    def bring(self, call: Call) -> Reply:
        """Add pictures of other addons."""
        document = call.number("document", -1)
        files = self.context.inputs.open_all(call.data.get("files"), ("image",))
        self.store.document(document)
        if len(files) + len(self.store.pages(document)) > MAX_PAGES:
            raise Problem(f"A document can have up to {MAX_PAGES} pages.", status=507)
        for file in files:
            self.arrivals.check_room(file.size)
            self.store.add(document, self._read(file.path))
        return self._opened(document)

    def _read(self, path: Path, quality: int = 90) -> Pictures:
        """Return a new picture without any details, and a small one."""
        full = write_picture(self.workers, path, PictureOptions("jpg", quality, EDGE, keep_details=False))
        small = ask_for_picture(self.workers, {"path": str(path), "edge": SMALL, "square": False})
        return Pictures(full, small)

    def picture(self, call: Call) -> Reply:
        what = call.text("what", 10)
        page = call.params["id"]
        if what not in {"photo", "page", "small"} or not _is_number(page):
            raise Problem("This picture does not exist.", status=404)
        path = self.store.file(int(page), what)
        return FileReply(path, "image/webp" if path.suffix == ".webp" else "image/jpeg", immutable=True)

    # --- Text ---

    def languages(self, call: Call) -> Reply:
        """The languages that are set up, and those of the last time."""
        known = self.context.text_reader.languages()
        ids = {language["id"] for language in known}
        chosen = [language for language in self.texts.chosen() if language in ids]
        return {"languages": known, "chosen": chosen, "most": MAX_LANGUAGES, "keepers": self.context.card_keepers()}  # fmt: skip

    def recognise(self, call: Call) -> Reply:
        """Start reading the text of some pages, or of all."""
        document = self.store.document(call.number("id", -1))
        pages = self.texts.wanted(document["id"], call.data.get("pages"))
        languages = self.context.text_reader.check(call.data.get("languages"))
        self.texts.remember(languages)
        params = {"pages": pages, "languages": languages, "document": document["id"]}
        title = f"Reading the text of “{document['name']}”"
        return {"job": self.context.submit("recognise", params, title=title, total=len(pages)).snapshot()}

    def _run_recognise(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        done = self.texts.read(job, params["pages"], params["languages"], self.context.text_reader, self.workers)  # fmt: skip
        return {**done, "document": params["document"]}

    def cards(self, call: Call) -> Reply:
        """Give the text to an addon that keeps cards."""
        document = self.store.document(call.number("id", -1))
        cards = self.texts.cards(document["id"], pairs=call.data.get("pairs") is True)
        return asdict(self.context.keep_cards(call.text("to", 50), document["name"].replace("::", " "), cards))  # fmt: skip

    # --- Other addons ---

    def find_files(self, search: str, kinds: Sequence[str], start: int, limit: int) -> FilePage:
        if "image" not in kinds:
            return FilePage([], 0)
        documents = [item for item in self.store.documents(search) if item["pages"]]
        total = sum(item["pages"] for item in documents)
        items: list[dict[str, Any]] = []
        at = 0
        for document in documents:
            if at + document["pages"] <= start:
                at += document["pages"]
                continue
            for number, page in enumerate(self.store.pages(document["id"]), 1):
                if start <= at < start + limit:
                    items.append({
                        "id": str(page["id"]), "name": _file_name(document["name"], number), "kind": "image",
                        "size": page["size"], "thumb": self._address(page, "small"),
                    })  # fmt: skip
                at += 1
            if at >= start + limit:
                break
        return FilePage(items, total)

    def locate_file(self, item_id: str) -> OfferedFile | None:
        if not _is_number(item_id):
            return None
        try:
            page = self.store.page(int(item_id))
            path = self.store.file(page["id"], "page")
            document = self.store.document(page["document"])
        except Problem:
            return None
        number = [item["id"] for item in self.store.pages(document["id"])].index(page["id"]) + 1
        return OfferedFile(path, _file_name(document["name"], number))


def _is_number(text: str) -> bool:
    return text.isascii() and text.isdigit() and len(text) <= 15


def _file_name(document: str, number: int) -> str:
    return f"{_UNSAFE.sub(' ', document).strip(' .') or 'Scan'}, page {number}.jpg"
