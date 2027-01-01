# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Offers whole folders to other tools, and puts a smaller file in the place of an original when somebody asks for it.

An original is never overwritten. It goes into the recycle bin of its folder, where it stays for 30 days, and only after
the new file lies complete and checked beside it.
"""

from __future__ import annotations

import hashlib
import os
import secrets
import shutil
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from veil.addons.gallery.changes import CHANGED, REFUSED, Changes
from veil.addons.gallery.choice import Choice
from veil.addons.gallery.explorer import TOP, Explorer
from veil.addons.gallery.index import FROM_WEB, MediaIndex
from veil.addons.gallery.tables import WEB
from veil.core.captions.store import CaptionStore
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.filing import clean_up, has_room, move_new, new_part
from veil.core.i18n import N, t
from veil.core.inputs import MOVING, STILL, FilePage, OfferedFolder, Seen
from veil.core.media_types import KINDS
from veil.security.paths import names_like, open_regular

ALIKE = ({".jpg", ".jpeg"}, {".mp4", ".m4v"}, {".tif", ".tiff"})  # Endings for the same kind of file.
AT_ONCE = 500
NOT_SMALLER = N("The new file is not smaller, so the original stays.")
HELD = N("The new file could not take its place. The original is under “Recently deleted” in the Gallery.")


def same_kind(one: str, other: str) -> bool:
    one, other = one.lower(), other.lower()
    return one == other or any({one, other} <= group for group in ALIKE)


class Swaps:
    def __init__(
        self, context: AddonContext, index: MediaIndex, explorer: Explorer, changes: Changes
    ) -> None:
        self._context, self._index, self._explorer, self._changes = context, index, explorer, changes

    # --- Whole folders ---

    def tops(self) -> list[OfferedFolder]:
        return [self._folder(place) for place in self._explorer.inside(TOP) if place != FROM_WEB]

    def folder(self, folder_id: str) -> OfferedFolder | None:
        place = int(folder_id) if folder_id.isascii() and folder_id.isdigit() and len(folder_id) < 10 else TOP
        if place == TOP or self._explorer.where(place)[0] == WEB:
            return None
        return self._folder(place)

    def _folder(self, place: int) -> OfferedFolder:
        about = self._explorer.describe(place, KINDS)
        inner = [self._explorer.describe(number, KINDS) for number in self._explorer.inside(place)[:AT_ONCE]]
        return OfferedFolder(
            str(place), about["name"], bool(about["change"]),
            [(str(one["id"]), one["name"]) for one in self._explorer.trail(place)[:-1] if one["id"] != TOP],
            [(str(one["id"]), one["name"], one["count"]) for one in inner],
        )  # fmt: skip

    def below(self, folder_id: str, kinds: Sequence[str], deep: bool, limit: int) -> FilePage:
        """Whether a picture moves is only known if somebody saw it already. Until then it counts as still."""
        if self.folder(folder_id) is None:
            return FilePage([], 0)
        folder, around = self._explorer.where(int(folder_id))
        wanted = ["image" if kind in {MOVING, STILL} else kind for kind in kinds]
        only = _moves if MOVING in kinds else (lambda item: not _moves(item)) if STILL in kinds else None
        ids = self._index.find(
            Choice(kinds=wanted, sort="name", folder=folder, inside=around, deep=deep, web=False)
        )
        found: list[dict[str, Any]] = []
        total = 0
        for start in range(0, len(ids), AT_ONCE):
            part = ids[start : start + AT_ONCE]
            for number, item in zip(part, self._index.describe(part), strict=True):
                if item is None or (only and not only(item)):
                    continue
                total += 1
                if len(found) < limit:
                    directory = self._index.place_of(number)[1].rpartition("/")[0]
                    found.append({**item, "inside": directory[len(around) :].lstrip("/")})
        return FilePage(found, total)

    # --- Another file in the place of an original ---

    def swap(self, media_id: int, made: Path, ending: str, seen: Seen) -> str:
        path, root, folder, relative = self._changes.find(media_id)
        self._context.rights.check_change(path)
        if path != root / relative:  # A link leads there, so the file really belongs somewhere else.
            raise Problem(REFUSED)
        final = path if same_kind(path.suffix, ending) else path.with_suffix(ending)
        try:
            self._check(path, made, final, seen)
            part = self._copy(made, path)
        except OSError as exc:
            raise Problem(REFUSED) from exc
        try:
            self._exchange(path, root, folder, relative, part, final, seen)
        finally:
            part.unlink(missing_ok=True)
        info = final.stat()
        if final != path:
            self._changes.write_down(media_id, folder, relative, folder, final, root)
        self._index.renewed(media_id, info)
        self._texts.carry_over("gallery", str(media_id), final)
        return final.name

    @property
    def _texts(self) -> CaptionStore:
        return self._context.captions.store

    @staticmethod
    def _check(path: Path, made: Path, final: Path, seen: Seen) -> None:
        if Seen.of(path) != seen:
            raise Problem(CHANGED)
        size = made.stat().st_size
        if not 0 < size < seen.size:
            raise Problem(NOT_SMALLER)
        if final != path and [name for name in names_like(path.parent, final.name) if name != path.name]:
            raise Problem(
                t(
                    "There is another file with the name “{name}” already, so the original stays.",
                    name=final.name,
                )
            )
        if not has_room(path.parent, size):
            raise Problem("There is not enough free disk space.", status=507)

    @staticmethod
    def _copy(made: Path, path: Path) -> Path:
        """Write the new file next to the original, under a hidden name, and read it once more to be sure."""
        clean_up(path.parent)
        part = new_part(path.parent)
        before = path.stat()
        try:
            source, _info = open_regular(made)
            with source, part.open("x+b") as file:
                wanted = hashlib.sha256()
                while chunk := source.read(1024 * 1024):
                    wanted.update(chunk)
                    file.write(chunk)
                file.flush()
                os.fsync(file.fileno())
                file.seek(0)
                if hashlib.file_digest(file, "sha256").digest() != wanted.digest():
                    raise Problem("The file could not be written completely.")
            shutil.copymode(path, part)
            os.utime(
                part, ns=(before.st_atime_ns, before.st_mtime_ns)
            )  # It keeps its place among the others.
        except BaseException:
            part.unlink(missing_ok=True)
            raise
        return part

    def _exchange(self, path: Path, root: Path, folder: int, relative: str, part: Path, final: Path, seen: Seen) -> None:  # fmt: skip
        """First the original goes into the recycle bin, and is on its list before that. If Veil ends in the middle, it is
        found there. If anything is wrong, it comes back."""
        database, item_id = self._context.database, secrets.token_hex(16)
        place = self._changes.bin(root, item_id, make=True)
        if place is None:
            raise Problem(REFUSED)
        (created,) = database.next_times("gallery_deleted")
        database.write("INSERT INTO gallery_deleted VALUES (?, ?, ?, ?, ?)", item_id, folder, relative, seen.size, created)  # fmt: skip
        kept = place / path.name

        def forget() -> None:
            place.rmdir()
            database.write("DELETE FROM gallery_deleted WHERE id = ?", item_id)

        try:
            path.rename(kept)
        except OSError as exc:
            forget()
            raise Problem(REFUSED) from exc
        info = kept.stat()
        same = (info.st_size, info.st_mtime_ns) == (seen.size, seen.modified)
        try:
            if same and move_new(part, final):
                return
        except OSError:
            same = True
        # Nothing took its place, so it can go back. If something did, it stays in the recycle bin.
        try:
            back = move_new(kept, path)
        except OSError:
            back = False
        if not back:
            raise Problem(HELD)
        forget()
        raise Problem(REFUSED if same else CHANGED)


def _moves(item: dict[str, Any]) -> bool:
    return bool(item["motion"]) or item["name"].lower().endswith(".gif")
