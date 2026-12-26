# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What the page of the Gallery can ask for that changes files or brings new ones."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import astuple
from pathlib import Path
from typing import Any

from veil.addons.gallery.changes import Changes, Moved
from veil.addons.gallery.index import MediaIndex
from veil.addons.gallery.links import Links, check_addresses
from veil.addons.gallery.marks import Marks, check_ids
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.i18n import t
from veil.core.job import Job
from veil.core.routes import MAX_LIST_BODY, Call, Reply, Route
from veil.core.zipping import MAX_ITEMS


class Desk:
    def __init__(self, context: AddonContext, index: MediaIndex, marks: Marks, changes: Changes, links: Links,
                 changed: Callable[[], None]) -> None:  # fmt: skip
        self._context, self._index, self._marks = context, index, marks
        self._changes, self._links, self._changed = changes, links, changed

    @property
    def routes(self) -> Sequence[Route]:
        return (
            Route("POST", "rename", self.rename),
            Route("POST", "move", self.move, MAX_LIST_BODY),
            Route("POST", "move/undo", self.move_back),
            Route("POST", "delete", self.delete, MAX_LIST_BODY),
            Route("GET", "deleted", lambda call: {"files": self._changes.deleted()}),
            Route("POST", "deleted/change", self.change_deleted, MAX_LIST_BODY),
            Route("GET", "link/{id}", lambda call: self._links.show(call.params["id"], call.byte_range)),
            Route("POST", "links/add", self.add_link),
            Route("POST", "links/save", self.save_links, MAX_LIST_BODY),
        )

    # --- Changing files, only when somebody asks for it ---

    def _files_changed(self) -> None:
        self._changed()
        self._context.tell_pages()

    def rename(self, call: Call) -> Reply:
        name = self._changes.rename(call.number("id", 0), call.text("name", 200))
        self._files_changed()
        return {"name": name}

    def move(self, call: Call) -> Reply:
        ids, place, inside = check_ids(call.data.get("ids")), self._place(call), call.text("inside", 80)
        self._changes.target(place)  # Say now if it is gone.
        items = [item for item in self._index.describe(ids) if item is not None and not item["web"]]
        if not items:
            raise Problem("These are only links. Save them to a folder first.")
        copy = call.data.get("copy") is True
        params = {
            "files": [[item["id"], item["name"]] for item in items],
            "place": place,
            "inside": inside,
            "copy": copy,
        }
        title = t("Copying files") if copy else t("Moving files")
        return {"job": self._context.submit("move", params, title=title, total=len(items)).snapshot()}

    def _place(self, call: Call) -> int:
        """Return the folder that somebody chose: any one by its ``place``, or a chosen one by its number."""
        if "place" in call.data:
            return call.number("place", 0)
        folder = call.number("folder", -1)
        if folder not in self._index.folders():
            raise Problem("This folder is not available any more. Please choose it again.")
        return self._index.places.add(folder, "")

    def move_back(self, call: Call) -> Reply:
        """Take a finished move back."""
        moved = self._changes.take_back(call.text("job", 64))
        params = {"back": [astuple(record) for record in moved]}
        title = t("Moving files back")
        return {"job": self._context.submit("move", params, title=title, total=len(moved)).snapshot()}

    def run_move(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        try:
            if "back" in params:
                return self._changes.run_back(job, [Moved(*record) for record in params["back"]])
            return self._changes.run(job, params)
        finally:
            self._files_changed()

    def delete(self, call: Call) -> Reply:
        result = self._changes.delete(check_ids(call.data.get("ids")))
        self._files_changed()
        return result

    def change_deleted(self, call: Call) -> Reply:
        """Bring deleted files back, or delete them for good."""
        ids = call.data.get("ids")
        if not isinstance(ids, list) or not 1 <= len(ids) <= MAX_ITEMS:
            raise Problem(t("Choose between 1 and {most} files.", most=MAX_ITEMS))
        forever = call.data.get("forever") is True
        try:
            count = self._changes.purge(ids) if forever else self._changes.restore(ids)
        except OSError as exc:
            raise Problem("Veil cannot change files in this folder.") from exc
        self._files_changed()
        return {"count": count, "files": self._changes.deleted()}

    # --- From the web ---

    def add_link(self, call: Call) -> Reply:
        """Keep one address. The page sends several one after another."""
        (address,) = check_addresses([call.text("address", 5000)])
        media_id = self._links.add(address)
        if album := call.number("album", 0):
            self._marks.fill_album(album, [media_id], True)
        self._files_changed()
        return {"id": media_id}

    def save_links(self, call: Call) -> Reply:
        """Save files into a folder, from addresses or from links that are in the Gallery."""
        if "ids" in call.data:
            urls = [self._links.address(media_id) for media_id in check_ids(call.data["ids"])]
        else:
            urls = check_addresses(call.data.get("addresses"))
        place, inside, album = self._place(call), call.text("inside", 80), call.number("album", 0)
        self._changes.target(place)
        params = {"urls": urls, "place": place, "inside": inside, "album": album}
        return {
            "job": self._context.submit(
                "links", params, title="Saving from the web", total=len(urls)
            ).snapshot()
        }

    def run_links(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        target = self._changes.target(params["place"], params["inside"])

        def saved(files: list[Path]) -> None:
            if not files:
                return
            chosen = self._index.folders()[target.folder]
            self._index.add(chosen, [chosen / file.relative_to(target.root) for file in files])
            if params["album"]:
                self._marks.fill_album(
                    params["album"],
                    self._index.numbers_of(target.folder, target.root, files),
                    True,
                )
            self._files_changed()

        return self._links.run(job, params, target.path, saved)
