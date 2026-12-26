# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What people use to sort and find files: tags, stars, albums, and facts about a single file."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

from veil.addons.gallery.choice import Choice
from veil.addons.gallery.index import MediaIndex
from veil.addons.gallery.links import Links
from veil.addons.gallery.marks import Marks, check_ids, check_tags
from veil.addons.gallery.motion import Motion
from veil.addons.gallery.previews import Previews
from veil.addons.gallery.tables import WEB
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.job import Job
from veil.core.media.ffmpeg import FFmpeg
from veil.core.routes import MAX_LIST_BODY, Call, Reply, Route

MEASURED_AT_ONCE = 200


class Library:
    def __init__(self, context: AddonContext, index: MediaIndex, marks: Marks, previews: Previews, films: FFmpeg,
                 links: Links, motion: Motion, deleted: Callable[[], int], changed: Callable[[], None]) -> None:  # fmt: skip
        """``deleted`` counts the files that can still come back. ``changed`` tells that lists are old now."""
        self._context, self._index, self._marks, self._previews = context, index, marks, previews
        self._films, self._links, self._motion, self._deleted, self._changed = (
            films,
            links,
            motion,
            deleted,
            changed,
        )

    @property
    def routes(self) -> Sequence[Route]:
        return (
            Route("GET", "library", lambda call: self.library()),
            Route("GET", "about/{id}", self.about),
            Route("POST", "mark", self.mark, MAX_LIST_BODY),
            Route(
                "POST",
                "albums/new",
                lambda call: {"id": self._marks.new_album(call.text("name")), **self.library()},
            ),
            Route("POST", "albums/change", self.change_album, MAX_LIST_BODY),
            Route("POST", "measure", self.measure),
        )

    def library(self) -> dict[str, Any]:
        """Return everything that files can be sorted by."""
        folders = [
            {
                "id": number,
                "name": path.name or str(path),
                "place": self._index.places.add(number, ""),
                "change": self._context.rights.may_change(path),
            }
            for number, path in self._index.folders().items()
        ]
        albums = [
            {**album, "cover": f"/api/addons/gallery/tile/{album['cover']}" if album["cover"] else ""}
            for album in self._marks.albums()
        ]
        return {"folders": folders, "albums": albums, "tags": self._marks.tags(), "films": self._films.ready,
                "links": bool(self._index.find(Choice(folder=WEB))), "deleted": self._deleted()}  # fmt: skip

    # --- Sorting: tags, stars and albums ---

    def mark(self, call: Call) -> Reply:
        """Give some files stars, tags or a place in an album."""
        ids = check_ids(call.data.get("ids"))
        if "stars" in call.data:
            self._marks.rate(ids, call.data["stars"])
        if "add" in call.data or "remove" in call.data:
            self._marks.tag(
                ids, check_tags(call.data.get("add", [])), check_tags(call.data.get("remove", []))
            )
        if "album" in call.data:
            self._marks.fill_album(call.number("album", 0), ids, call.data.get("inside") is not False)
        self._context.tell_pages()
        return self.library()

    def change_album(self, call: Call) -> Reply:
        album = call.number("id", 0)
        if call.data.get("delete") is True:
            self._marks.remove_album(album)
        else:
            self._marks.rename_album(album, call.text("name"))
        self._context.tell_pages()
        return self.library()

    def about(self, call: Call) -> Reply:
        """Return everything about one file that people may want to know. Its real place stays here."""
        (item,) = self._index.describe(
            [int(call.params["id"][:15])] if call.params["id"].isdecimal() else [0]
        )
        if item is None:
            raise Problem("The file no longer exists.", status=404)
        facts: dict[str, Any] = {}
        found = None if item["web"] else self._index.locate(item["id"])
        if found is not None and item["kind"] == "image":
            facts = self._previews.measure(found[0])
            if moving := self._motion.of(item["id"]):
                facts |= {"frames": moving.frames, "milliseconds": moving.length}
        elif found is not None and self._films.ready:
            try:
                info = self._films.look_at(found[0])
            except Problem:
                info = None
            if info is not None:
                facts = {"seconds": info.duration, "sound": info.sound}
                if info.picture is not None:
                    facts |= {"width": info.picture.width, "height": info.picture.height,
                              "format": info.picture.codec, "rate": info.picture.rate}  # fmt: skip
        return {
            "item": item, "tags": self._marks.tags_of(item["id"]), "albums": self._marks.albums_of(item["id"]),
            "facts": facts, "address": self._links.address(item["id"]) if item["web"] else "",
        }  # fmt: skip

    # --- Width and height, read when somebody sorts by them ---

    def unread(self) -> list[int]:
        return self._index.without_size(("image", "video") if self._films.ready else ("image",))

    def measure(self, call: Call) -> Reply:
        total = len(self.unread())
        return {
            "job": self._context.submit(
                "measure", {}, title="Reading the size of your pictures", total=total
            ).snapshot()
        }

    def run_measure(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        sizes: list[tuple[int, int, int]] = []
        for number, media_id in enumerate(self.unread(), start=1):
            job.check()
            sizes.append((media_id, *self._size_of(media_id)))
            if len(sizes) >= MEASURED_AT_ONCE:
                self._index.set_sizes(sizes)
                sizes.clear()
                job.progress(done=number)
        self._index.set_sizes(sizes)
        self._changed()
        return {}

    def _size_of(self, media_id: int) -> tuple[int, int]:
        found = self._index.locate(media_id)
        if found is None:
            return 0, 0
        if found[2].startswith("image/"):
            facts = self._previews.measure(found[0])
            return int(facts.get("width", 0)), int(facts.get("height", 0))
        try:
            picture = self._films.look_at(found[0]).picture
        except Problem:
            picture = None
        return (picture.width, picture.height) if picture is not None else (0, 0)
