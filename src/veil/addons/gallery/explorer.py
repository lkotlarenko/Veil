# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Going through the folders one by one, and making new ones."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

from veil.addons.gallery.choice import SHOWN
from veil.addons.gallery.index import FROM_WEB, MediaIndex
from veil.addons.gallery.places import GONE, MAX_PLACES, MOVING
from veil.addons.gallery.tables import WEB
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.filing import has_room
from veil.core.finding import Found, Query, plain
from veil.core.i18n import N, number_text, t
from veil.core.media_types import KINDS
from veil.core.routes import Call, Reply, Route
from veil.security.paths import MAX_FOLDER_NAME, exact_folder, make_folder, portable_name

TOP = 0  # Above all chosen folders.
MAX_PAGE = 200
_ICONS = {"video": "film", "audio": "file-music"}
REFUSED = N("Veil cannot change anything in this folder.")
BAD_NAME = N(
    'This name cannot be used. Use up to {most} letters, no dot at the beginning or end, and none of these signs: / \\ : * ? " < > |',
    most=MAX_FOLDER_NAME,
)
TAKEN = N("There is something with this name already. Choose another name.")


class Explorer:
    def __init__(self, context: AddonContext, index: MediaIndex, film_pictures: Callable[[], bool],
                 changed: Callable[[], None], outdated: Callable[[], None]) -> None:  # fmt: skip
        """``changed`` tells that lists are old now, and ``outdated`` that the disk has to be searched again."""
        self._context, self._index, self._places = context, index, index.places
        self._film_pictures, self._changed, self._outdated = film_pictures, changed, outdated

    @property
    def routes(self) -> Sequence[Route]:
        return (
            Route("GET", "folders", self.folders),
            Route("GET", "folders/find", self.search),
            Route("POST", "folders/new", self.make),
            Route("POST", "folders/remove", self.remove),
        )

    # --- Looking ---

    def named(self, query: Query) -> list[Found]:
        """Return folders with a fitting name, for the search over everything."""
        roots = self._index.folders()
        chosen = [
            Found(
                self._context.folder_name(root),
                f"folder/{self._places.add(folder, '')}",
                t("Folder"),
                "folder",
            )
            for folder, root in roots.items()
            if query.fits(f"{root.name} {self._context.folder_name(root)}")
        ]
        inner = [
            Found(
                directory.rpartition("/")[2],
                f"folder/{place}",
                t("Folder · {directory}", directory=directory),
                "folder",
            )
            for place, directory in self._places.named(roots, query.fits)
        ]
        return [*chosen, *inner]

    def files_named(self, query: Query) -> list[Found]:
        """Return files with a fitting name. Their address opens them in their folder."""
        roots, rows = self._index.folders(), self._index.named(query.words, query.limit)
        if len(rows) < query.limit:
            # Then those whose name says nothing, but where the words are in what is written about them.
            named = {row["id"] for row in rows}
            rows += [row for row in self._index.told(query.words, query.limit) if row["id"] not in named][: query.limit - len(rows)]  # fmt: skip
        return [
            Found(row["relative"].rpartition("/")[2], f"file/{row['place']}/{row['id']}",
                  row["directory"] or self._context.folder_name(roots[row["folder"]]), _ICONS.get(row["mime"].partition("/")[0], "image"))
            for row in rows
        ]  # fmt: skip

    def _top(self) -> list[int]:
        roots = [self._places.add(folder, "") for folder in self._index.folders()]
        return [*roots, *([FROM_WEB] if self._places.count(WEB, "", KINDS) else [])]

    def inside(self, place: int) -> list[int]:
        """Return the numbers of the folders that a page shows in this one."""
        if place in {TOP, FROM_WEB}:
            return self._top() if place == TOP else []
        return self._places.inside(*self._places.find(place))

    def resolve(self, place: int) -> int:
        """Nobody has to open a list with a single folder first."""
        return top[0] if place == TOP and len(top := self._top()) == 1 else place

    def where(self, place: int) -> tuple[int, str]:
        """Return the chosen folder and the place in it, if it is there now."""
        if place == FROM_WEB:
            return WEB, ""
        folder, directory = self._places.find(place)
        root = self._index.folders().get(folder)
        if root is None:
            raise Problem("This folder cannot be opened now. Is its drive connected?", status=404)
        if exact_folder(root, directory) is None:
            self._outdated()
            raise Problem(GONE, status=404, code="folder_gone")
        return folder, directory

    def describe(self, place: int, kinds: Sequence[str], *, covers: bool = False) -> dict[str, Any]:
        """Return what a page shows of a folder. It never learns where the folder is on the disk."""
        if place == FROM_WEB:
            folder, directory = WEB, ""
            found = {"id": place, "name": t("From the web"), "inside": False, "count": self._places.count(WEB, "", kinds)}  # fmt: skip
        else:
            folder, directory = self._places.find(place)
            found = self._places.describe(place, kinds)
            if not directory:
                root = self._index.folders().get(folder)
                found["name"] = self._context.folder_name(root) if root is not None else ""
            root = self._index.folders().get(folder)
            found["change"] = root is not None and self._context.rights.may_change(root)
        if covers:
            pictured = {"image", MOVING} | ({"video"} if folder != WEB and self._film_pictures() else set())
            found["covers"] = [
                f"/api/addons/gallery/tile/{media_id}?v={version}"
                for media_id, version in self._places.covers(
                    folder, directory, [kind for kind in kinds if kind in pictured]
                )
            ]
        return found

    def may_change(self, place: int) -> bool:
        """Whether this person can put something into an open folder."""
        if place in {TOP, FROM_WEB}:
            return False
        root = self._index.folders().get(self._places.find(place)[0])
        return root is not None and self._context.rights.may_change(root)

    def trail(self, place: int) -> list[dict[str, Any]]:
        """Return the way to a folder, from the outside to the inside."""
        top = self._top()
        first = [{"id": TOP, "name": t("All folders")}] if len(top) > 1 else []
        if place in {TOP, FROM_WEB}:
            return first if place == TOP else [*first, {"id": FROM_WEB, "name": t("From the web")}]
        folder, directory = self._places.find(place)
        root = self._index.folders()[folder]
        names = [self._context.folder_name(root), *(directory.split("/") if directory else [])]
        return [*first, *({"id": number, "name": name}
                          for number, name in zip(self._places.trail(folder, directory), names, strict=True))]  # fmt: skip

    def folders(self, call: Call) -> Reply:
        """Return a part of the folders in one, for the cards and for the tree."""
        kind, start = call.text("kind", 10), max(0, call.number("from", 0))
        kinds = [kind] if kind in (*KINDS, MOVING) else SHOWN
        inside = self.inside(call.number("place", TOP))
        count = max(1, min(call.number("limit", 100), MAX_PAGE))
        return {
            "count": len(inside),
            "folders": [
                self.describe(place, kinds, covers=call.text("covers", 1) == "1")
                for place in inside[start : start + count]
            ],
        }

    def search(self, call: Call) -> Reply:
        """Return folders with a fitting name into which this person may put files, and where they are."""
        words = plain(call.text("text", 200)).split()
        roots = {
            number: root
            for number, root in self._index.folders().items()
            if self._context.rights.may_change(root)
        }
        found = (
            self._places.named(roots, lambda name: all(word in plain(name) for word in words))
            if words
            else []
        )
        return {
            "count": len(found),
            "folders": [
                {"id": place, "name": directory.rpartition("/")[2], "around": directory.rpartition("/")[0]}
                for place, directory in found[:MAX_PAGE]
            ],
        }

    # --- Changing ---

    def make(self, call: Call) -> Reply:
        """Make a new folder inside of another one."""
        place, name = call.number("place", TOP), call.text("name", 1000).strip()
        if place in {TOP, FROM_WEB}:
            raise Problem("Open one of your folders first. The new one is made in it.")
        if not name:
            raise Problem("Type a name for the folder.")
        if not portable_name(name):
            raise Problem(BAD_NAME)
        if self._places.full():
            raise Problem(t("The Gallery can show up to {most} folders.", most=number_text(MAX_PLACES)))
        folder, directory = self.where(place)
        root = self._index.folders()[folder]
        self._context.rights.check_change(root)
        try:
            if not has_room(root):
                raise Problem("There is not enough free space for this folder.")
            made = make_folder(root, directory, name)
        except OSError as exc:
            raise Problem(REFUSED) from exc
        if made is None:
            raise Problem(TAKEN)
        number = self._places.add(folder, f"{directory}/{name}" if directory else name)
        self._tell()
        return {"id": number, "name": name}

    def remove(self, call: Call) -> Reply:
        """Take a folder away again, but only an empty one. The system itself refuses every other."""
        place = call.number("place", TOP)
        folder, directory = self.where(place) if place > TOP else (WEB, "")
        path = exact_folder(self._index.folders()[folder], directory) if directory else None
        if path is None:
            raise Problem("Only a folder inside of your folders can be removed.")
        self._context.rights.check_change(path)
        try:
            path.rmdir()
        except OSError as exc:
            raise Problem("There is something in this folder, so Veil keeps it.") from exc
        self._places.remove(place)
        self._tell()
        return {}

    def _tell(self) -> None:
        self._changed()
        self._context.tell_pages()
