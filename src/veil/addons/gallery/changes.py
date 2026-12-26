# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Renames, moves, copies and deletes files of the user, only when they ask for it.

Nothing is ever replaced. A deleted file first waits in a hidden folder on the same drive.
"""

from __future__ import annotations

import errno
import os
import re
import secrets
import threading
import time
from collections import OrderedDict
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from functools import partial
from pathlib import Path, PurePosixPath
from typing import IO, Any

from veil.addons.gallery.index import MediaIndex
from veil.addons.gallery.marks import Marks
from veil.addons.gallery.tables import WEB
from veil.core.batch import Batch
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.filing import clean_up, has_room, move_new, save_new
from veil.core.i18n import N, t
from veil.core.jobs import Job
from veil.core.subtitles import neighbours
from veil.core.zipping import safe_name
from veil.security.paths import (
    exact_folder,
    folded,
    folder_inside,
    names_like,
    open_regular,
    resolve_inside,
)

BIN = ".veil-deleted"
KEEP_DELETED = 30 * 24 * 3600.0
MAX_NUMBER = 999
MAX_LISTED = 1000
_ID = re.compile(r"[0-9a-f]{32}")
GONE = N("The file no longer exists.")
REFUSED = N("Veil cannot change files in this folder.")
TOO_MANY = N("There are too many files with this name in the folder.")
MAX_UNDO = 10  # Moves that can be taken back, with up to 1,000 files each.


def numbered(name: str, number: int) -> str:
    path = PurePosixPath(name)
    return name if number == 1 else f"{path.stem} ({number}){path.suffix}"


@dataclass(frozen=True)
class Moved:
    """Where a file was, and where it is now."""

    media_id: int
    folder: int
    relative: str
    new_folder: int
    new_relative: str


@dataclass(frozen=True)
class Target:
    """A checked folder that gets files. ``taken`` are the names in it as :func:`folded` returns them."""

    folder: int
    root: Path
    path: Path
    taken: set[str]

    @classmethod
    def at(cls, folder: int, root: Path, path: Path) -> Target:
        return cls(folder, root, path, {folded(entry.name) for entry in path.iterdir()})

    def check(self) -> None:
        """Look again right before a change: another program may have put a link in the way."""
        directory = self.path.relative_to(self.root).as_posix() if self.path != self.root else ""
        if exact_folder(self.root, directory) != self.path:
            raise Problem("The folder changed in the meantime, so Veil left the file where it was.")

    def names(self, name: str) -> Iterator[Path]:
        """Return free names. "photo.jpg" is not free beside "Photo.jpg", because some systems cannot hold both."""
        for number in range(1, MAX_NUMBER + 1):
            if folded(numbered(name, number)) not in self.taken:
                yield self.path / numbered(name, number)
        raise Problem(TOO_MANY)

    def keep(self, final: Path) -> Path:
        self.taken.add(folded(final.name))
        return final


class Changes:
    def __init__(self, context: AddonContext, index: MediaIndex, marks: Marks) -> None:
        self._context = context
        self._database = context.database
        self._index = index
        self._marks = marks
        self._undo: OrderedDict[str, list[Moved]] = OrderedDict()
        self._lock = threading.Lock()

    def _find(self, media_id: int) -> tuple[Path, Path, int, str]:
        """Return a file, its folder, and how the index calls both."""
        folder, relative = self._index.place_of(media_id)
        root = self._index.folders().get(folder)
        found = self._index.locate(media_id)
        if folder == WEB:
            raise Problem("This is only a link. Save it to a folder first.")
        if root is None or found is None:
            raise Problem(GONE, status=404)
        return found[0], root.resolve(strict=True), folder, relative

    def _write_down(
        self, media_id: int, folder: int, relative: str, new_folder: int, new: Path, root: Path
    ) -> None:
        place = new.relative_to(root).as_posix()
        with self._database.transaction():
            self._marks.moved(folder, relative, new_folder, place)
            self._index.moved(media_id, new_folder, place)

    # --- Something next to a file ---

    def add_beside(self, media_id: int, ending: str, data: bytes) -> str:
        """Write subtitles next to a video: clip.srt, or clip.2.srt if that is there already."""
        path, root, folder, _relative = self._find(media_id)
        self._context.rights.check_change(path)
        if not has_room(path.parent, len(data)):
            raise Problem("There is not enough free disk space.", status=507)
        target = Target.at(folder, root, path.parent)
        for number in range(1, MAX_NUMBER + 1):
            name = f"{path.stem}{'' if number == 1 else f'.{number}'}{ending}"
            if folded(name) in target.taken:
                continue
            target.check()
            try:
                if save_new(path.parent, name, lambda file: file.write(data)):
                    return name
            except OSError:
                raise Problem(REFUSED) from None
        raise Problem(TOO_MANY)

    # --- Rename ---

    def rename(self, media_id: int, text: str) -> str:
        """Give a file another name. Its ending stays, and its subtitles follow."""
        path, root, folder, relative = self._find(media_id)
        self._context.rights.check_change(path)
        name = safe_name(text, "").lstrip(".- ")
        if not name:
            raise Problem("Type a name for the file.")
        final = path.with_name(f"{name}{path.suffix}")
        if final.name == path.name:
            return path.name
        companions = neighbours(path, root) if path.suffix else {}
        try:
            if not move_new(path, final):
                raise Problem("There is a file with this name already.")
        except OSError as exc:
            raise Problem(REFUSED) from exc
        self._write_down(media_id, folder, relative, folder, final, root)
        for companion, _label in companions.values():
            try:
                move_new(companion, final.with_name(final.stem + companion.name[len(path.stem) :]))
            except (OSError, Problem):
                continue  # The video itself has its name.
        return final.name

    # --- Move and copy ---

    def target(self, place: int, inside: str = "") -> Target:
        """Return a chosen folder to put files into. ``inside`` is the name of one in it that is made if needed."""
        folder, directory = self._index.places.find(place)
        root = self._index.folders().get(folder)
        if root is None:
            raise Problem("This folder is not available any more. Please choose it again.")
        real = root.resolve(strict=True)
        path = exact_folder(real, directory)
        if path is None:
            raise Problem(
                "This folder no longer exists. Please choose another one.", status=404, code="folder_gone"
            )
        self._context.rights.check_change(path)
        name = safe_name(inside, "").lstrip(".- ")
        try:
            if name:
                # "trip" means the folder "Trip" that is there. Some systems could not hold both.
                like = names_like(path, name)
                path = folder_inside(path, name if name in like or not like else like[0])
            if path is None:
                raise Problem(REFUSED)
            return Target.at(folder, real, path)
        except OSError as exc:
            raise Problem(REFUSED) from exc

    def run(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        """Move or copy files into a folder, one after another."""
        target = self.target(int(params["place"]), str(params["inside"]))
        clean_up(target.path)
        batch = Batch(job)
        added: list[Path] = []
        moved: list[Moved] = []

        def one(media_id: int) -> None:
            if params["copy"]:
                target.check()
                added.append(self._copy(batch, self._find(media_id)[0], target))
            elif (record := self._bring(batch, media_id, target)) is not None:
                moved.append(record)

        for media_id, name in params["files"]:
            batch.count(name, partial(one, media_id))
        if added:
            chosen = self._index.folders()[target.folder]
            self._index.add(chosen, [chosen / path.relative_to(target.root) for path in added])
        if batch.failed == len(params["files"]):
            raise Problem(
                batch.failures[0]["error"] if batch.failed == 1 else "None of the files could be moved."
            )
        return {**batch.result(), "undo": self._remember(job.id, moved)}

    def _bring(self, batch: Batch, media_id: int, target: Target, name: str = "") -> Moved | None:
        """Move one file with everything that belongs to it, or return None if it is there already."""
        path, old_root, folder, relative = self._find(media_id)
        if path.parent == target.path:
            return None
        self._context.rights.check_change(path, target.path)
        companions = neighbours(path, old_root)
        new = self._move(batch, path, target, name)
        self._write_down(media_id, folder, relative, target.folder, new, target.root)
        for companion, _label in companions.values():
            beside = new.stem + companion.name[len(path.stem) :]
            if folded(beside) not in target.taken:
                self._move(batch, companion, target, beside)
        return Moved(media_id, folder, relative, target.folder, new.relative_to(target.root).as_posix())

    def _move(self, batch: Batch, path: Path, target: Target, name: str = "") -> Path:
        target.check()
        for final in target.names(name or path.name):
            try:
                if move_new(path, final):
                    return target.keep(final)
            except OSError as exc:
                if exc.errno != errno.EXDEV:
                    raise Problem(REFUSED) from exc
                break  # Another drive: make a checked copy, and only then remove the old one.
        before = path.stat()
        final = self._copy(batch, path, target, name)
        after = path.stat()
        if (before.st_size, before.st_mtime_ns) != (
            after.st_size,
            after.st_mtime_ns,
        ) or final.stat().st_size != after.st_size:
            raise Problem("The file changed in the meantime, so Veil left it where it was.")
        path.unlink()
        return final

    def _copy(self, batch: Batch, path: Path, target: Target, name: str = "") -> Path:
        file, info = open_regular(path)
        with file:
            if not has_room(target.path, info.st_size):
                batch.job.stop("There is not enough free space for these files.")
                batch.job.check()

            def fill(output: IO[bytes]) -> None:
                file.seek(0)
                while chunk := file.read(1024 * 1024):
                    batch.job.check()
                    output.write(chunk)
                if output.tell() != info.st_size:
                    raise Problem("The file changed in the meantime, so Veil left it where it was.")

            for final in target.names(name or path.name):
                if save_new(target.path, final.name, fill, refusal=t("The file is empty.")):
                    os.utime(final, ns=(info.st_atime_ns, info.st_mtime_ns))
                    return target.keep(final)
        raise Problem(TOO_MANY)

    # --- Taking a move back ---

    def _remember(self, job_id: str, moved: list[Moved]) -> str:
        """Keep where files came from until Veil ends. Return what the page asks with, or nothing."""
        if not moved:
            return ""
        with self._lock:
            self._undo[job_id] = moved
            while len(self._undo) > MAX_UNDO:
                self._undo.popitem(last=False)
        return job_id

    def remembered(self) -> OrderedDict[str, list[Moved]]:
        with self._lock:
            return self._undo.copy()

    def remember_again(self, undo: OrderedDict[str, list[Moved]]) -> None:
        with self._lock:
            self._undo = undo

    def take_back(self, job_id: str) -> list[Moved]:
        """Return what one task moved. Only the first who asks gets it."""
        with self._lock:
            moved = self._undo.pop(job_id, None)
        if moved is None:
            raise Problem("This cannot be undone any more.")
        return moved

    def run_back(self, job: Job, moved: Sequence[Moved]) -> dict[str, Any]:
        """Put files back where they were, as far as nobody has moved them since."""
        batch = Batch(job)
        targets: dict[tuple[int, str], Target] = {}

        def one(record: Moved) -> None:
            if self._index.place_of(record.media_id) != (record.new_folder, record.new_relative):
                raise Problem("The file has another place in the meantime.")
            root = self._index.folders().get(record.folder)
            if root is None:
                raise Problem("The old folder of this file is not available now.")
            old = PurePosixPath(record.relative)
            key = record.folder, old.parent.as_posix()
            if key not in targets:
                real = root.resolve(strict=True)
                self._context.rights.check_change(real)
                targets[key] = Target.at(record.folder, real, self._way(real, old.parts[:-1]))
            self._bring(batch, record.media_id, targets[key], old.name)

        for record in moved:
            batch.count(PurePosixPath(record.new_relative).name, partial(one, record))
        return batch.result()

    @staticmethod
    def _way(root: Path, parts: Sequence[str]) -> Path:
        """Return an old folder below ``root``, and make what is missing of it again."""
        target = root
        for part in parts:
            inner = target / part
            inner.mkdir(exist_ok=True)
            if inner.resolve(strict=True) != inner:
                raise Problem("The old folder of this file leads somewhere else now.")
            target = inner
        return target

    # --- Delete ---

    def _bin(self, root: Path, item_id: str, *, make: bool = False) -> Path | None:
        """Return the hidden place of one deleted file. Nothing that leads elsewhere is ever used."""
        place = root / BIN / item_id
        try:
            if make:
                (root / BIN).mkdir(mode=0o700, exist_ok=True)
                place.mkdir(mode=0o700)
            return place if place.resolve(strict=True) == place and place.is_dir() else None
        except OSError:
            return None

    def delete(self, ids: Sequence[int]) -> dict[str, Any]:
        """Put files where only Veil shows them. Links are simply forgotten."""
        deleted = []
        problem = ""
        for media_id, created in zip(
            ids, self._database.next_times("gallery_deleted", len(ids)), strict=True
        ):
            try:
                deleted.append(self._delete(media_id, created))
            except Problem as exc:
                problem = str(exc)
        if problem and not deleted:
            raise Problem(problem)
        return {"deleted": len(deleted), "ids": [item for item in deleted if item], "problem": problem}

    def _delete(self, media_id: int, created: float) -> str:
        folder, relative = self._index.place_of(media_id)
        if folder == WEB:
            with self._database.transaction():
                self._database.write("DELETE FROM gallery_links WHERE relative = ?", relative)
                self._marks.forget(folder, relative)
                self._index.forget(media_id)
            return ""
        path, root, folder, relative = self._find(media_id)
        self._context.rights.check_change(path)
        item_id, size = secrets.token_hex(16), path.stat().st_size
        place = self._bin(root, item_id, make=True)
        if place is None:
            raise Problem(REFUSED)
        with self._database.transaction():
            self._database.write(
                "INSERT INTO gallery_deleted VALUES (?, ?, ?, ?, ?)", item_id, folder, relative, size, created
            )
            self._index.forget(media_id)
            try:
                path.rename(place / path.name)
            except OSError as exc:
                place.rmdir()
                raise Problem(REFUSED) from exc
        return item_id

    def _deleted(self, item_id: object, *, forget: bool = False) -> tuple[Any, Path, Path] | None:
        """Find a deleted file. ``forget`` drops it from the list if it is not there, whatever the reason."""
        rows = (
            self._database.read("SELECT * FROM gallery_deleted WHERE id = ?", item_id)
            if isinstance(item_id, str) and _ID.fullmatch(item_id)
            else []
        )
        root = self._index.folders().get(rows[0]["folder"]) if rows else None
        if root is None:
            return None
        root = root.resolve(strict=True)
        place = self._bin(root, rows[0]["id"])
        name = PurePosixPath(rows[0]["relative"]).name
        path = resolve_inside(root, f"{BIN}/{rows[0]['id']}/{name}") if place is not None else None
        if path is None:
            # Somebody removed it in another way. Without the hidden folder, the drive may only be away.
            if forget or (root / BIN).is_dir():
                self._database.write("DELETE FROM gallery_deleted WHERE id = ?", rows[0]["id"])
            return None
        return rows[0], root, path

    def deleted(self) -> list[dict[str, Any]]:
        folders = self._index.folders()
        rows = self._database.read("SELECT * FROM gallery_deleted ORDER BY created DESC LIMIT ?", MAX_LISTED)
        return [
            {
                "id": row["id"], "name": PurePosixPath(row["relative"]).name.encode("utf-8", "replace").decode(),
                "place": folders[row["folder"]].name, "size": row["size"], "deleted": row["created"],
                "ends": row["created"] + KEEP_DELETED,
            }
            for row in rows
            if row["folder"] in folders and self._context.rights.may_change(folders[row["folder"]])
        ]  # fmt: skip

    def restore(self, ids: Sequence[object]) -> int:
        """Put deleted files back where they were, with a number if there is a new file with that name."""
        count = 0
        for item_id in ids:
            found = self._deleted(item_id)
            if found is None:
                continue
            row, root, path = found
            self._context.rights.check_change(path)
            wanted = PurePosixPath(row["relative"])
            target = self._way(root, wanted.parts[:-1])
            new = next(
                (target / numbered(wanted.name, number) for number in range(1, MAX_NUMBER + 1)
                 if move_new(path, target / numbered(wanted.name, number))), None,
            )  # fmt: skip
            if new is None:
                raise Problem(TOO_MANY)
            path.parent.rmdir()
            place = new.relative_to(root).as_posix()
            with self._database.transaction():
                self._database.write("DELETE FROM gallery_deleted WHERE id = ?", row["id"])
                if place != row["relative"]:
                    self._marks.moved(row["folder"], row["relative"], row["folder"], place)
            chosen = self._index.folders()[row["folder"]]
            self._index.add(chosen, [chosen / place])
            count += 1
        return count

    def purge(self, ids: Sequence[object], *, asked: bool = True) -> int:
        """Delete for good. This cannot be undone. ``asked`` means that the owner chose these files."""
        count = 0
        for item_id in ids:
            found = self._deleted(item_id, forget=asked)
            if found is None:
                continue
            row, _root, path = found
            self._context.rights.check_change(path)
            path.unlink()
            path.parent.rmdir()
            with self._database.transaction():
                self._database.write("DELETE FROM gallery_deleted WHERE id = ?", row["id"])
                known = self._database.read("SELECT id FROM gallery_media WHERE folder = ? AND relative = ?",
                                            row["folder"], row["relative"])  # fmt: skip
                if not known:  # Somebody may have put a new file there.
                    self._marks.forget(row["folder"], row["relative"])
            count += 1
        return count

    def purge_old(self) -> None:
        """Files that were deleted a month ago go for good, as the page says."""
        rows = self._database.read(
            "SELECT id FROM gallery_deleted WHERE created < ?", time.time() - KEEP_DELETED
        )
        try:
            self.purge([row["id"] for row in rows], asked=False)
        except (OSError, Problem):
            return  # The next search for files tries again.
