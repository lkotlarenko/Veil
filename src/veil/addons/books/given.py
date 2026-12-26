# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Books and shelves that people share. Only what is there at this very moment, and never where it is."""

from __future__ import annotations

import shutil
from collections.abc import Sequence
from pathlib import Path
from typing import IO, TYPE_CHECKING

from veil.addons.books.about import AboutBooks
from veil.addons.books.kinds import book_kind
from veil.addons.books.library import Library
from veil.addons.books.shelves import Shelves
from veil.core.contract import Addon
from veil.core.errors import Problem
from veil.core.filing import has_room, save_free
from veil.core.finding import plain
from veil.core.folder_index import number_in
from veil.core.i18n import many
from veil.core.inputs import OfferedFile
from veil.core.jobs import Job
from veil.core.media_types import kind_of
from veil.core.sharing import MAX_LISTED, Parcel, SharedFile, SharedItem
from veil.core.zipping import safe_name
from veil.security.files import private_folder

BOOK, SHELF = "book", "shelf"


class SharedBooks(AboutBooks, Addon):
    library: Library
    shelves: Shelves

    if TYPE_CHECKING:

        def files_added(self, folder: Path, files: Sequence[Path]) -> None: ...

    def own_store(self) -> Path:
        """The folder for books that somebody added from elsewhere."""
        return private_folder(self.context.storage / "books")

    def folder_for(self, size: int) -> Path:
        """Where a new book goes: into a folder of this person, or else to Veil itself."""
        folder = next(iter(self.context.folders_to_fill("folders")), None) or self.own_store()
        if not has_room(folder, size):
            raise Problem("The computer with Veil does not have enough free disk space.", status=507)
        return folder

    def keep_copy(self, name: str, path: Path) -> int:
        """Save a copy of a book, and return its number. A book that is there already is not saved again."""
        if not book_kind(name):
            raise Problem("Books does not know this kind of file.")
        folder = self.folder_for(path.stat().st_size)
        saved = folder / copy_free(folder, name, path)
        self.files_added(folder, [saved])
        number = self.library.number_of(folder, saved)
        if number is None:
            raise Problem("There is no room for another book in the list.")
        return number

    def shared_item(self, kind: str, item: str) -> SharedItem | None:
        if kind == SHELF:
            try:
                row = self.shelves.row(number_in(item))
            except Problem:
                return None
            books = [book for book in self.library.describe(self.shelves.books(row["id"])) if not book["away"]]  # fmt: skip
            return SharedItem(
                row["name"], str(row["created"]), detail=many(len(books), "{n} book", "{n} books"), files=[self._file(book["id"]) for book in books[:MAX_LISTED]],
                more=max(0, len(books) - MAX_LISTED),
            )  # fmt: skip
        try:
            row = self.library.row(item)
        except Problem:
            return None
        (book,) = self.library.describe([row["id"]])
        if book["away"]:
            raise Problem("The drive with this book is not connected at the moment.", status=409)
        return SharedItem(
            row["title"], str(row["added"]), detail=row["author"], files=[self._file(row["id"])]
        )

    def _file(self, number: int) -> SharedFile:
        row = self.library.row(number)
        path = Path(row["relative"])
        name = f"{row['author']} – {row['title']}" if row["author"] else row["title"]
        ending = ".fb2.zip" if path.name.lower().endswith(".fb2.zip") else path.suffix
        return SharedFile(str(row["id"]), f"{name}{ending}", kind_of(path.name) or "ebook", row["size"], small=bool(row["cover"]))  # fmt: skip

    def shared_file(self, kind: str, item: str, file_id: str, *, small: bool) -> OfferedFile | None:
        if small:
            return OfferedFile(self.library.cover(file_id, large=False), "small.webp")
        path, _ = self.library.locate(file_id)
        return OfferedFile(path, path.name)

    # --- Copies ---

    def pack_shared(self, job: Job, kind: str, item: str) -> Parcel:
        """Only books that are there go along. What somebody read, marked or wrote about them stays with this person."""
        shelf = self.shelves.row(number_in(item))
        books, files = [], {}
        for book in self.library.describe(self.shelves.books(shelf["id"])):
            if book["away"]:
                continue
            path, _ = self.library.locate(book["id"])
            job.check(path.stat().st_size)
            name = str(book["id"])
            files[name] = Path(shutil.copyfile(path, job.folder / f"{name}{path.suffix}"))
            books.append({"file": name, "name": path.name, "title": book["title"], "author": book["author"]})
        return Parcel({"name": shelf["name"], "books": books}, files)

    def unpack_shared(self, job: Job, parcel: Parcel) -> str:
        """Books that this person has already are not saved again."""
        known = self.library.known()
        ids = []
        for book in parcel.data["books"]:
            job.check()
            same = known.get(plain(f"{book['author']}\n{book['title']}"))
            ids.append(same or self.keep_copy(book["name"], parcel.files[book["file"]]))
        self.context.tell_pages()
        shelf = self.shelves.save(0, parcel.data["name"])
        if ids:
            self.shelves.put(shelf, ids)
        return f"shelf/{shelf}"


def copy_free(folder: Path, name: str, source: Path) -> str:
    """Copy a file under a name that is free, and return this name."""

    def pour(file: IO[bytes]) -> None:
        with source.open("rb") as whole:
            shutil.copyfileobj(whole, file, 1024 * 1024)

    return save_free(folder, safe_name(name, "book"), pour)
