# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Files and albums that people share. Only what lies in a folder of the giver at this very moment can be opened, and its place is never told."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING

from veil.addons.gallery.about import AboutGallery
from veil.addons.gallery.choice import Choice
from veil.addons.gallery.index import MediaIndex
from veil.addons.gallery.marks import Marks
from veil.addons.gallery.swapping import Swaps
from veil.core.contract import Addon
from veil.core.errors import Problem
from veil.core.i18n import many
from veil.core.inputs import FilePage, OfferedFile, OfferedFolder, Seen
from veil.core.sharing import MAX_LISTED, SharedFile, SharedItem

FILE, ALBUM = "file", "album"


def _number(item: str) -> int:
    return int(item) if item.isascii() and item.isdigit() and len(item) < 16 else 0


class SharedMedia(AboutGallery, Addon):
    index: MediaIndex
    marks: Marks
    swaps: Swaps

    if TYPE_CHECKING:

        def _freshen(self) -> None: ...

        def _list_changed(self) -> None: ...

        def _preview(self, media_id: int, tile: bool) -> Path | None: ...

    def offered_folders(self) -> Sequence[OfferedFolder]:
        return self.swaps.tops()

    def offered_folder(self, folder_id: str) -> OfferedFolder | None:
        return self.swaps.folder(folder_id)

    def files_below(self, folder_id: str, kinds: Sequence[str], deep: bool, limit: int) -> FilePage:
        self._freshen()
        return self.swaps.below(folder_id, kinds, deep, limit)

    def swap_file(self, item_id: str, made: Path, ending: str, seen: Seen) -> str:
        name = self.swaps.swap(_number(item_id), made, ending, seen)
        self._list_changed()
        return name

    def page_of_file(self, folder: Path, file: Path) -> str:
        return self.index.page_of(folder, file)

    def shared_item(self, kind: str, item: str) -> SharedItem | None:
        if kind == ALBUM:
            return self._album(_number(item))
        if self.index.locate(item) is None:
            if self.index.is_away(_number(item)):
                raise Problem("The drive with this file is not connected at the moment.", status=409)
            return None
        files = self._files([_number(item)])
        return SharedItem(files[0].name, FILE, files=files) if files else None

    def _album(self, album: int) -> SharedItem | None:
        rows = self.context.database.read("SELECT name, created FROM gallery_albums WHERE id = ?", album)
        if not rows:
            return None
        # What is only a link belongs to somebody on the web, and opening it would tell them who looks.
        found = self.index.find(Choice(album=album, web=False))
        files = self._files(found[:MAX_LISTED])
        return SharedItem(
            rows[0]["name"], mark=str(rows[0]["created"]), detail=many(len(found), "{n} file", "{n} files"), files=files,
            more=max(0, len(found) - MAX_LISTED),
        )  # fmt: skip

    def _files(self, ids: Sequence[int]) -> list[SharedFile]:
        return [
            SharedFile(str(one["id"]), one["name"], one["kind"], one["size"], small=bool(one["thumb"]))
            for one in self.index.describe(ids) if one and not one["web"]
        ]  # fmt: skip

    def shared_file(self, kind: str, item: str, file_id: str, *, small: bool) -> OfferedFile | None:
        if small:
            picture = self._preview(_number(file_id), tile=True)
            return OfferedFile(picture, "small.webp") if picture else None
        return self.locate_file(file_id)
