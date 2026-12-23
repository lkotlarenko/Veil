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
import time
from collections.abc import Sequence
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
from veil.core.jobs import Job
from veil.core.subtitles import neighbours
from veil.core.zipping import safe_name
from veil.security.paths import folder_inside, open_regular, resolve_inside

BIN = ".veil-deleted"
KEEP_DELETED = 30 * 24 * 3600.0
MAX_NUMBER = 999
MAX_LISTED = 1000
_ID = re.compile(r"[0-9a-f]{32}")
GONE = "The file no longer exists."
REFUSED = "Veil cannot change files in this folder."


def numbered(name: str, number: int) -> str:
    path = PurePosixPath(name)
    return name if number == 1 else f"{path.stem} ({number}){path.suffix}"


class Changes:
    def __init__(self, context: AddonContext, index: MediaIndex, marks: Marks) -> None:
        self._context = context
        self._database = context.database
        self._index = index
        self._marks = marks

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

    # --- Rename ---

    def rename(self, media_id: int, text: str) -> str:
        """Give a file another name. Its ending stays, and its subtitles follow."""
        path, root, folder, relative = self._find(media_id)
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

    def target(self, folder: int, inside: str) -> tuple[Path, Path]:
        """Return a chosen folder and the place in it. ``inside`` is the name of a folder that is made if needed."""
        root = self._index.folders().get(folder)
        if root is None:
            raise Problem("This folder is not available any more. Please choose it again.")
        real = root.resolve(strict=True)
        name = safe_name(inside, "").lstrip(".- ")
        try:
            target = folder_inside(real, name) if name else real
        except OSError:
            target = None
        if target is None:
            raise Problem(REFUSED)
        return real, target

    def run(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        """Move or copy files into a folder, one after another."""
        root, target = self.target(int(params["folder"]), str(params["inside"]))
        clean_up(target)
        batch = Batch(job)
        added: list[Path] = []

        def one(media_id: int) -> None:
            path, old_root, folder, relative = self._find(media_id)
            if params["copy"]:
                added.append(self._copy(batch, path, target))
                return
            if path.parent == target:
                return
            companions = neighbours(path, old_root)
            new = self._move(batch, path, target)
            self._write_down(media_id, folder, relative, int(params["folder"]), new, root)
            for companion, _label in companions.values():
                name = new.stem + companion.name[len(path.stem) :]
                if not os.path.lexists(target / name):
                    self._move(batch, companion, target, name)

        for media_id, name in params["files"]:
            batch.count(name, partial(one, media_id))
        if added:
            chosen = self._index.folders()[int(params["folder"])]
            self._index.add(chosen, [chosen / path.relative_to(root) for path in added])
        if batch.failed == len(params["files"]):
            raise Problem(
                batch.failures[0]["error"] if batch.failed == 1 else "None of the files could be moved."
            )
        return batch.result()

    def _move(self, batch: Batch, path: Path, target: Path, name: str = "") -> Path:
        for number in range(1, MAX_NUMBER + 1):
            final = target / numbered(name or path.name, number)
            try:
                if move_new(path, final):
                    return final
            except OSError as exc:
                if exc.errno != errno.EXDEV:
                    raise Problem(REFUSED) from exc
                break  # Another drive: make a checked copy, and only then remove the old one.
        else:
            raise Problem("There are too many files with this name in the folder.")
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

    def _copy(self, batch: Batch, path: Path, target: Path, name: str = "") -> Path:
        file, info = open_regular(path)
        with file:
            if not has_room(target, info.st_size):
                batch.job.stop("There is not enough free space for these files.")
                batch.job.check()

            def fill(output: IO[bytes]) -> None:
                file.seek(0)
                while chunk := file.read(1024 * 1024):
                    batch.job.check()
                    output.write(chunk)
                if output.tell() != info.st_size:
                    raise Problem("The file changed in the meantime, so Veil left it where it was.")

            for number in range(1, MAX_NUMBER + 1):
                final = target / numbered(name or path.name, number)
                if save_new(target, final.name, fill, refusal="The file is empty."):
                    os.utime(final, ns=(info.st_atime_ns, info.st_mtime_ns))
                    return final
        raise Problem("There are too many files with this name in the folder.")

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
            if row["folder"] in folders
        ]  # fmt: skip

    def restore(self, ids: Sequence[object]) -> int:
        """Put deleted files back where they were, with a number if there is a new file with that name."""
        count = 0
        for item_id in ids:
            found = self._deleted(item_id)
            if found is None:
                continue
            row, root, path = found
            wanted = PurePosixPath(row["relative"])
            target = root
            for part in wanted.parts[:-1]:
                inner = target / part
                inner.mkdir(exist_ok=True)
                if inner.resolve(strict=True) != inner:
                    raise Problem("The old folder of this file leads somewhere else now.")
                target = inner
            new = next(
                (target / numbered(wanted.name, number) for number in range(1, MAX_NUMBER + 1)
                 if move_new(path, target / numbered(wanted.name, number))), None,
            )  # fmt: skip
            if new is None:
                raise Problem("There are too many files with this name in the folder.")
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
        except OSError:
            return  # The next search for files tries again.
