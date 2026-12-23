# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Scan: photograph paper with a phone, and get clean pages on every device.

The browser finds the paper and makes the page, because it has the photo already. Nothing that a browser sends is
kept as it is: every picture is read and written again by a separate process, which also removes the details of the
camera and the place.
"""

from __future__ import annotations

import os
import re
import secrets
import shutil
import threading
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from veil.addons.scan.recipe import read_recipe
from veil.addons.scan.store import MAX_PAGES, MIGRATION, Pictures, ScanStore
from veil.core.contract import Addon, AddonContext, Call, FileReply, OwnFiles, Reply, Route
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.inputs import FilePage, OfferedFile
from veil.core.jobs import DISK_RESERVE
from veil.core.media.pictures import PictureOptions, ask_for_picture, picture_workers, write_picture
from veil.security.files import private_folder
from veil.security.paths import new_file_flags

MAX_PHOTO = 60 * 1000**2
MAX_ARRIVING = 4
EDGE = 4000  # The longest side of a kept photo. Phones could not open larger ones.
SMALL = 480
MEMORY = 2 * 1024**3
MAX_REMOVED = 2000
_UNSAFE = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


class Arrival:
    """A picture that is being sent."""

    def __init__(self, addon: ScanAddon, length: int, done: Callable[[Path], Reply]) -> None:
        if not 0 < length <= MAX_PHOTO:
            raise Problem(f"This picture is larger than {MAX_PHOTO // 1000**2} MB.", status=413)
        addon.arrivals.acquire_place()
        self._addon, self._done, self._left = addon, done, length
        self._path = addon.incoming / secrets.token_hex(16)
        try:
            if shutil.disk_usage(addon.incoming).free - 2 * length < DISK_RESERVE:
                raise Problem("There is not enough free disk space.", status=507)
            self._file = os.fdopen(os.open(self._path, new_file_flags(), 0o600), "wb")
        except BaseException:
            addon.arrivals.release_place()
            raise

    def write(self, data: bytes) -> None:
        self._left -= len(data)
        if self._left < 0:
            raise Problem("The file is larger than announced.", status=413)
        self._file.write(data)

    def finish(self) -> Reply:
        self._file.close()
        if self._left:
            raise Problem("The picture did not arrive completely. Please try again.")
        return self._done(self._path)

    def close(self) -> None:
        self._file.close()
        self._path.unlink(missing_ok=True)
        self._addon.arrivals.release_place()


class Places:
    """How many pictures may arrive at the same time."""

    def __init__(self, count: int) -> None:
        self._free = threading.BoundedSemaphore(count)

    def acquire_place(self) -> None:
        if not self._free.acquire(blocking=False):
            raise Problem("Veil is busy with other pictures. Please try again.", status=503)

    def release_place(self) -> None:
        self._free.release()


class ScanAddon(Addon):
    migrations = (MIGRATION,)
    own_files = (OwnFiles("pages", "Scanned pages", "pages", tables=("scan_documents", "scan_pages")),)

    @classmethod
    def restored(cls, database: Database, storage: Path) -> None:
        for row in database.read("SELECT id FROM scan_pages"):
            if not (storage / "pages" / str(row["id"])).is_dir():
                database.write("DELETE FROM scan_pages WHERE id = ?", row["id"])
        database.write("DELETE FROM scan_documents WHERE id NOT IN (SELECT document FROM scan_pages)")

    def __init__(self, context: AddonContext) -> None:
        super().__init__(context)
        self.store = ScanStore(context.database, context.storage, context.tell_pages)
        self.workers = picture_workers(2, MEMORY)
        self.arrivals = Places(MAX_ARRIVING)
        for old in self.incoming.iterdir():
            old.unlink(missing_ok=True)

    @property
    def incoming(self) -> Path:
        return private_folder(self.context.cache / "incoming")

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
        )  # fmt: skip

    def close(self) -> None:
        self.workers.close()

    # --- What pages get ---

    def _listed(self, document: dict[str, Any]) -> dict[str, Any]:
        cover = document["cover"]
        return {**document, "cover": self._address(self.store.page(cover), "small") if cover else ""}

    def _opened(self, document: int) -> Reply:
        found = self.store.document(document)
        return {"document": found, "pages": [self._shown(page) for page in self.store.pages(document)]}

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
        return Arrival(
            self, length, lambda path: {"page": self._shown(self.store.add(document, self._read(path)))}
        )

    def receive_result(self, call: Call, length: int) -> Arrival:
        page, version = call.number("page", -1), call.number("version", -1)
        recipe = read_recipe(call.text("recipe", 1000))
        self.store.page(page)
        return Arrival(
            self, length,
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
            if shutil.disk_usage(self.incoming).free - 2 * file.size < DISK_RESERVE:
                raise Problem("There is not enough free disk space.", status=507)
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
