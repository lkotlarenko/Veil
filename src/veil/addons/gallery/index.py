# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The list of all pictures and videos, kept in the database. Real paths never leave this module."""

from __future__ import annotations

import os
import random
import re
from array import array
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePath
from typing import Any

from veil.addons.gallery.places import MOVING, Places, below, is_below
from veil.addons.gallery.tables import WEB
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.i18n import number_text, t
from veil.core.media_types import SUBTITLES, local_type
from veil.core.naming import natural
from veil.security.paths import resolve_inside

MAX_FILES = 200_000
FROM_WEB = -1  # Where pages find what is only a link. Real folders have a number of their own.
MAY_MOVE = {"image/gif": "GIF", "image/webp": "WebP", "image/png": "APNG", "image/avif": "AVIF"}
SHOWN = ("image", "video")  # Without sound, unless somebody asks for it.
MAX_WORDS = 10
BATCH = 500
SORTS = {
    "newest": "m.modified DESC, m.id DESC",
    "oldest": "m.modified, m.id",
    "name": "m.sort_name, m.id",
    "largest": "m.size DESC, m.id DESC",
    "sharpest": "m.width * m.height DESC, m.id DESC",
    "best": "IFNULL(r.stars, 0) DESC, m.modified DESC, m.id DESC",
    "random": "m.id",
}
INSERT = (
    "INSERT OR IGNORE INTO gallery_media (folder, relative, directory, sort_name, search, mime, size, modified)"
    " VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
)
_FROM = (
    "FROM gallery_media m LEFT JOIN gallery_saved s ON s.folder = m.folder AND s.relative = m.relative"
    " LEFT JOIN gallery_stars r ON r.folder = m.folder AND r.relative = m.relative"
)
_SHAPES = {
    "wide": "m.width > m.height * 1.05",
    "tall": "m.height > m.width * 1.05",
    "square": "m.width > 0 AND m.width BETWEEN m.height * 0.95 AND m.height * 1.05",
}


@dataclass(frozen=True)
class Choice:
    """Which files to show. Everything that is left out does not matter."""

    search: str = ""
    kinds: Sequence[str] = SHOWN
    sort: str = "newest"
    folder: int | None = None  # One of the chosen folders, or WEB.
    inside: str = ""  # A place in this folder. Only for a chosen folder.
    deep: bool = True  # Also what is in the folders inside of it.
    album: int = 0
    tags: Sequence[str] = ()
    stars: int = 0
    saved: bool = False
    since: float = 0
    until: float = 0
    shape: str = ""
    edge: int = 0  # The longer side has at least so many points.
    web: bool = True  # Also what is only a link.

    @property
    def needs_sizes(self) -> bool:
        return self.shape in _SHAPES or self.edge > 0 or self.sort == "sharpest"

    @property
    def is_search(self) -> bool:
        """Whether somebody looks for certain files. Then the folders inside belong to it as well."""
        return bool(
            self.search.strip() or self.tags or self.stars or self.saved or self.album or self.since or self.until
            or self.edge or self.shape in _SHAPES
        )  # fmt: skip


EVERYTHING = Choice()


def type_here(name: str) -> str | None:
    """Return the type of a file that the Gallery knows. Subtitles are never shown, only offered to videos."""
    ending = PurePath(name).suffix.lower()
    return f"subtitle/{ending[1:]}" if ending in SUBTITLES else local_type(name)


def _row(folder: int, root: Path, relative: str, size: int, modified: float) -> tuple[Any, ...]:
    directory, _, name = relative.rpartition("/")
    search = f"{root.name}/{relative}".casefold()
    return folder, relative, directory, natural(name), search, type_here(name), size, modified


def _text(value: str) -> str:
    """Make names readable that are not valid text. They exist on Linux."""
    return value.encode("utf-8", "replace").decode()


class MediaIndex:
    def __init__(
        self,
        database: Database,
        folders: Callable[[], list[Path]],
        film_pictures: Callable[[], bool],
        may_change: Callable[[Path], bool] = lambda folder: True,
    ) -> None:
        """``film_pictures`` tells whether there can be a small picture of a video.

        ``may_change`` tells whether this person may do more than look in a folder.
        """
        self._may_change = may_change
        self._database = database
        self._folders = folders
        self._film_pictures = film_pictures
        self.places = Places(database)

    # --- Folders ---

    def folders(self) -> dict[int, Path]:
        """Return the chosen folders that can be read now."""
        found = {}
        for path in self._folders():
            rows = self._database.read("SELECT id FROM gallery_folders WHERE path = ?", str(path))
            if not rows:
                self._database.write("INSERT OR IGNORE INTO gallery_folders (path) VALUES (?)", str(path))
                rows = self._database.read("SELECT id FROM gallery_folders WHERE path = ?", str(path))
                self.places.add(rows[0]["id"], "")
            found[rows[0]["id"]] = path
        return found

    def forget_except(self, chosen: Iterable[str]) -> None:
        """Remove files of folders that the user no longer wants. Saved marks stay."""
        keep = set(chosen)
        for row in self._database.read("SELECT id, path FROM gallery_folders"):
            if row["path"] not in keep:
                self._database.write("DELETE FROM gallery_media WHERE folder = ?", row["id"])
                self.places.forget_folder(row["id"])

    # --- Reading the disk ---

    def scan(self, check: Callable[[], None], progress: Callable[[int], None]) -> dict[str, int]:
        """Compare all folders with the database. Files that did not change cost no writing."""
        seen = changed = moved = 0
        for folder_id, root in self.folders().items():
            visited, unreadable = set(), []
            with_files: list[str] = []
            newest = self.places.newest()
            for directory, entries in _walk(root):
                check()
                if entries is None:
                    unreadable.append(directory)
                    continue
                visited.add(directory)
                if seen + len(entries) > MAX_FILES:
                    raise Problem(
                        t(
                            "The Gallery can show up to {most} files. Choose smaller folders.",
                            most=number_text(MAX_FILES),
                        )
                    )
                changed += self._update(folder_id, root, directory, entries)
                if entries:
                    with_files.append(directory)
                seen += len(entries)
                progress(seen)
            changed += self._remove_gone(folder_id, visited, unreadable, newest)
            moved += self.places.compare(folder_id, visited, with_files, unreadable, newest)
        return {"files": seen, "changed": changed, "folders": moved}

    def _update(self, folder: int, root: Path, directory: str, entries: dict[str, tuple[int, float]]) -> int:
        """Write the differences of one directory."""
        known = {
            row["relative"]: (row["id"], row["size"], row["modified"])
            for row in self._database.read(
                "SELECT id, relative, size, modified FROM gallery_media WHERE folder = ? AND directory = ?",
                folder, directory,
            )
        }  # fmt: skip
        work: list[tuple[str, tuple[Any, ...]]] = []
        for relative, (size, modified) in entries.items():
            old = known.pop(relative, None)
            if old is None:
                work.append((INSERT, _row(folder, root, relative, size, modified)))
            elif old[1:] != (size, modified):
                work.append((
                    "UPDATE gallery_media SET size = ?, modified = ?, broken = 0, looked = 0, moving = 0, width = 0, height = 0"
                    " WHERE id = ?",
                    (size, modified, old[0]),
                ))  # fmt: skip
        work += [
            ("DELETE FROM gallery_media WHERE id = ?", (old[0],))
            for relative, old in known.items()
            if not (root / relative).exists()  # It may have been added after the directory was read.
        ]
        for start in range(0, len(work), BATCH):  # Short transactions, so that nobody has to wait.
            with self._database.transaction():
                for sql, values in work[start : start + BATCH]:
                    self._database.write(sql, *values)
        return len(work)

    def add(self, root: Path, files: Iterable[Path]) -> None:
        """Take in new files at once, without looking through all folders."""
        folder = next((number for number, path in self.folders().items() if path == root), None)
        if folder is None or self.count() >= MAX_FILES:
            return
        for path in files:
            try:
                info, relative = path.lstat(), path.relative_to(root).as_posix()
                row = _row(folder, root, relative, info.st_size, info.st_mtime)
            except (OSError, ValueError):
                continue  # The next search for files decides.
            self._database.write(INSERT, *row)
            self.places.add(folder, row[2])

    def _remove_gone(self, folder: int, visited: set[str], unreadable: Sequence[str], newest: int) -> int:
        """Remove files of deleted directories. Unreadable ones may come back.

        A folder after ``newest`` was made while the search ran, so it may have missed it.
        """
        removed = 0
        rows = self._database.read(
            "SELECT DISTINCT m.directory FROM gallery_media m LEFT JOIN gallery_places p"
            " ON p.folder = m.folder AND p.directory = m.directory WHERE m.folder = ? AND IFNULL(p.id, 0) <= ?",
            folder, newest,
        )  # fmt: skip
        for row in rows:
            directory = row["directory"]
            if directory not in visited and not is_below(directory, unreadable):
                removed += self._database.write(
                    "DELETE FROM gallery_media WHERE folder = ? AND directory = ?", folder, directory
                )
        return removed

    # --- Finding ---

    def find(self, choice: Choice = EVERYTHING) -> array[int]:
        """Return the ids of all files that match, in order."""
        folders = [*self.folders(), *([WEB] if choice.web else [])]
        where = [f"m.folder IN ({','.join('?' * len(folders))})"]
        values: list[Any] = [*folders]

        def only(sql: str, *more: Any) -> None:
            where.append(sql)
            values.extend(more)

        for word in choice.search.casefold().replace("\\", "/").split()[:MAX_WORDS]:
            only("(instr(m.search, ?) > 0 OR (m.folder, m.relative) IN"
                 " (SELECT folder, relative FROM gallery_tags WHERE instr(tag, ?) > 0))", word, word)  # fmt: skip
        if MOVING in choice.kinds:
            only("m.moving = 1")
        else:
            only(
                f"substr(m.mime, 1, instr(m.mime, '/') - 1) IN ({','.join('?' * len(choice.kinds))})",
                *choice.kinds,
            )
        if choice.folder is not None:
            only("m.folder = ?", choice.folder)
        if choice.folder != WEB and not choice.deep:
            only("m.directory = ?", choice.inside)
        elif choice.folder != WEB and choice.inside:
            only(
                "(m.directory = ? OR (m.directory > ? AND m.directory < ?))",
                choice.inside,
                *below(choice.inside),
            )
        if choice.album:
            only(
                "(m.folder, m.relative) IN (SELECT folder, relative FROM gallery_album_files WHERE album = ?)",
                choice.album,
            )
        for tag in choice.tags[:MAX_WORDS]:
            only("(m.folder, m.relative) IN (SELECT folder, relative FROM gallery_tags WHERE tag = ?)", tag)
        if choice.saved:
            only("s.created IS NOT NULL")
        if choice.stars:
            only("r.stars >= ?", choice.stars)
        if choice.since:
            only("m.modified >= ?", choice.since)
        if choice.until:
            only("m.modified < ?", choice.until)
        if choice.shape in _SHAPES:
            only(_SHAPES[choice.shape])
        if choice.edge:
            only("MAX(m.width, m.height) >= ?", choice.edge)
        usual = "s.created DESC" if choice.saved else SORTS["newest"]
        order = usual if choice.sort == "newest" else SORTS.get(choice.sort, SORTS["newest"])
        rows = self._database.read(
            f"SELECT m.id {_FROM} WHERE {' AND '.join(where)} ORDER BY {order}",
            *values,
        )
        found = array("q", (row[0] for row in rows))
        if choice.sort == "random":
            random.shuffle(found)
        return found

    def named(self, words: Sequence[str], limit: int) -> list[Any]:
        """Return the newest files with all of these words in their name, with the folder that they are in."""
        folders = self.folders()
        # Without the signs of a name at the end, what stays is the way to it.
        name = "substr(m.search, length(rtrim(m.search, replace(m.search, '/', ''))) + 1)"
        fits = "".join(f" AND instr(m.search, ?) > 0 AND instr({name}, ?) > 0" for _ in words)
        return self._database.read(
            f"SELECT m.id, m.relative, m.directory, m.folder, m.mime, p.id AS place {_FROM}"
            " JOIN gallery_places p ON p.folder = m.folder AND p.directory = m.directory"
            f" WHERE m.folder IN ({','.join('?' * len(folders))}){fits} ORDER BY {SORTS['newest']} LIMIT ?",
            *folders, *(word for word in words for _ in range(2)), limit,
        )  # fmt: skip

    def describe(self, ids: Sequence[int]) -> list[dict[str, Any] | None]:
        """Return what the page needs about files, in the same order. None is a file that has gone."""
        if not ids:
            return []
        marks = ",".join("?" * len(ids))
        sql = (
            f"SELECT m.*, f.path, s.created AS saved, r.stars, p.id AS around {_FROM}"
            " LEFT JOIN gallery_folders f ON f.id = m.folder"
            " LEFT JOIN gallery_places p ON p.folder = m.folder AND p.directory = m.directory"
        )
        rows = self._database.read(f"{sql} WHERE m.id IN ({marks})", *ids)  # only question marks
        found = {row["id"]: row for row in rows}
        pictured = ("image/", "video/") if self._film_pictures() else ("image/",)
        free = {path: self._may_change(Path(path)) for path in {row["path"] for row in rows if row["path"]}}
        return [
            {**_public(found[number], pictured), "change": free.get(found[number]["path"], True)}
            if number in found
            else None
            for number in ids
        ]

    def count(self) -> int:
        return int(self._database.read("SELECT COUNT(*) AS n FROM gallery_media")[0]["n"])

    # --- One file ---

    def locate(self, media_id: object) -> tuple[Path, str, str] | None:
        """Return the checked path, a key that changes with the content, and the type."""
        if not isinstance(media_id, int):
            media_id = (
                int(media_id) if isinstance(media_id, str) and re.fullmatch(r"\d{1,15}", media_id) else 0
            )
        rows = self._database.read("SELECT * FROM gallery_media WHERE id = ?", media_id)
        root = self.folders().get(rows[0]["folder"]) if rows else None
        path = resolve_inside(root, rows[0]["relative"]) if root is not None else None
        mime = type_here(path.name) if path is not None else None
        if path is None or mime is None:
            return None
        info = path.stat()
        return path, f"{path}\0{info.st_size}\0{info.st_mtime_ns}", mime

    def is_away(self, media_id: int) -> bool:
        """Whether a file belongs to a chosen folder that cannot be read now, such as one on a drive that is not connected."""
        rows = self._database.read(
            "SELECT path FROM gallery_folders WHERE id = (SELECT folder FROM gallery_media WHERE id = ?)", media_id
        )  # fmt: skip
        return bool(rows) and not Path(rows[0]["path"]).is_dir()

    def place_of(self, media_id: object) -> tuple[int, str]:
        """Return the number of the folder and the place in it. These two never leave Veil."""
        rows = self._database.read("SELECT folder, relative FROM gallery_media WHERE id = ?", media_id)
        if not rows:
            raise Problem("The file no longer exists.", status=404)
        return rows[0]["folder"], rows[0]["relative"]

    def numbers_of(self, folder: int, root: Path, files: Iterable[Path]) -> list[int]:
        places = [file.relative_to(root).as_posix() for file in files]
        rows = [self._database.read("SELECT id FROM gallery_media WHERE folder = ? AND relative = ?", folder, place)
                for place in places]  # fmt: skip
        return [row[0]["id"] for row in rows if row]

    def root_of(self, media_id: str) -> Path | None:
        return self.folders().get(self.place_of(int(media_id))[0])

    def moved(self, media_id: int, folder: int, relative: str) -> None:
        """Write down the new place of a file. It keeps its number, so open pages still know it."""
        root = self.folders()[folder]
        self._database.write(
            "DELETE FROM gallery_media WHERE folder = ? AND relative = ? AND id <> ?",
            folder,
            relative,
            media_id,
        )
        row = _row(folder, root, relative, 0, 0.0)
        self.places.add(folder, row[2])
        self._database.write(
            "UPDATE gallery_media SET folder = ?, relative = ?, directory = ?, sort_name = ?, search = ?, mime = ?"
            " WHERE id = ?", *row[:6], media_id,
        )  # fmt: skip

    def forget(self, media_id: int) -> None:
        self._database.write("DELETE FROM gallery_media WHERE id = ?", media_id)

    # --- Sizes ---

    def without_size(self, kinds: Sequence[str]) -> list[int]:
        """Return files whose width and height nobody has read yet, newest first."""
        folders = list(self.folders())
        marks, kind_marks = (",".join("?" * len(items)) for items in (folders, kinds))
        rows = self._database.read(
            f"SELECT id FROM gallery_media WHERE looked = 0 AND folder IN ({marks})"  # noqa: S608 - question marks
            f" AND substr(mime, 1, instr(mime, '/') - 1) IN ({kind_marks}) ORDER BY modified DESC",
            *folders, *kinds,
        )  # fmt: skip
        return [row["id"] for row in rows]

    def set_sizes(self, sizes: Iterable[tuple[int, int, int]]) -> None:
        """Remember width and height. 0 means that a file has none that can be read."""
        with self._database.transaction():
            for media_id, width, height in sizes:
                self._database.write("UPDATE gallery_media SET looked = 1, width = ?, height = ? WHERE id = ?",
                                     width, height, media_id)  # fmt: skip

    def resolve(self, folder: int, relative: str) -> Path | None:
        """Find a file again for a job that may run later."""
        root = self.folders().get(folder)
        path = resolve_inside(root, relative) if root is not None else None
        return path if path is not None and type_here(path.name) else None

    def is_broken(self, media_id: int) -> bool:
        rows = self._database.read("SELECT broken FROM gallery_media WHERE id = ?", media_id)
        return bool(rows and rows[0]["broken"])

    def mark_broken(self, media_id: int) -> None:
        self._database.write("UPDATE gallery_media SET broken = 1 WHERE id = ?", media_id)

    def pictures(self) -> Iterator[int]:
        """Return all pictures that may need a preview, newest first."""
        rows = self._database.read(
            "SELECT id FROM gallery_media WHERE substr(mime, 1, 6) = 'image/' AND broken = 0"
            " AND folder <> ? ORDER BY modified DESC",
            WEB,
        )
        return iter([row["id"] for row in rows])


def _public(row: Any, pictured: tuple[str, ...]) -> dict[str, Any]:
    media_id, version = row["id"], int(row["modified"])
    base = "/api/addons/gallery/"
    web = row["folder"] == WEB
    pictured = pictured[:1] if web else pictured
    root = Path(row["path"] or "")
    place = (t("On the web"), row["directory"]) if web else (root.name or str(root), row["directory"])
    # Only Safari can show HEIC itself.
    way = "link" if web else "view" if row["mime"] == "image/heic" else "media"
    # The page asks for motion that is None, see motion.py.
    may_move = not web and row["mime"] in MAY_MOVE and row["moving"] != 2
    motion = "" if not may_move else MAY_MOVE[row["mime"]] if row["moving"] else None
    return {
        "id": media_id,
        "name": _text(row["relative"].rpartition("/")[2]),
        "place": _text("/".join(part for part in place if part)),
        "folder": FROM_WEB if web else row["around"] or 0,
        "kind": row["mime"].partition("/")[0],
        "size": row["size"],
        "modified": version,
        "saved": row["saved"] is not None,
        "stars": row["stars"] or 0,
        "web": web,
        "motion": motion,
        "moving": f"{base}moving/{media_id}?v={version}" if motion else "",
        "thumb": f"{base}tile/{media_id}?v={version}"
        if not row["broken"] and row["mime"].startswith(pictured)
        else "",
        "url": f"{base}{way}/{media_id}?v={version}",
        "download_url": "" if web else f"{base}download/{media_id}",
    }


def _walk(root: Path) -> Iterator[tuple[str, dict[str, tuple[int, float]] | None]]:
    """Yield every directory with its media files. Links are skipped, so the walk cannot leave ``root``."""
    stack = [root]
    while stack:
        current = stack.pop()
        directory = current.relative_to(root).as_posix() if current != root else ""
        files: dict[str, tuple[int, float]] = {}
        inside = []
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            entry.name.encode()
                            if not entry.name.startswith("."):
                                inside.append(Path(entry.path))
                        elif type_here(entry.name) and entry.is_file(follow_symlinks=False):
                            info = entry.stat(follow_symlinks=False)
                            name = f"{directory}/{entry.name}" if directory else entry.name
                            name.encode()  # Names that are not valid text cannot be stored.
                            files[name] = (info.st_size, info.st_mtime)
                    except (OSError, UnicodeError):
                        continue
        except OSError:
            yield directory, None
            continue
        stack += sorted(inside, reverse=True)
        yield directory, files
