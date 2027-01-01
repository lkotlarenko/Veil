# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The list of all pictures and videos, kept in the database. Real paths never leave this module."""

from __future__ import annotations

import os
import random
import re
import time
from array import array
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from veil.addons.gallery.choice import SHAPES, SORTS, Choice, type_here
from veil.addons.gallery.disk import INSERT, MAX_FILES, RENEW, Disk, row_of
from veil.addons.gallery.places import MOVING, Places, below
from veil.addons.gallery.tables import WEB
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.i18n import t
from veil.security.paths import resolve_inside

FROM_WEB = -1  # Where pages find what is only a link. Real folders have a number of their own.
MAY_MOVE = {"image/gif": "GIF", "image/webp": "WebP", "image/png": "APNG", "image/avif": "AVIF"}
MAX_WORDS = 10
A_DAY = 24 * 3600.0
_FROM = (
    "FROM gallery_media m LEFT JOIN gallery_saved s ON s.folder = m.folder AND s.relative = m.relative"
    " LEFT JOIN gallery_stars r ON r.folder = m.folder AND r.relative = m.relative"
)
# Whether there are subtitles beside a video: "film.srt" and "film.en.srt" for "film.mp4".
_NAME = "rtrim(m.relative, replace(m.relative, '.', ''))"
_BESIDE = (
    "(m.mime LIKE 'video/%' AND EXISTS (SELECT 1 FROM gallery_media b WHERE b.folder = m.folder AND b.directory = m.directory"
    " AND b.mime >= 'subtitle/' AND b.mime < 'subtitle0' AND substr(b.relative, 1, length(NAME)) = NAME))"
).replace("NAME", _NAME)
# What nobody has read from a file yet, and which kinds of files have it.
_UNREAD = {
    "sizes": ("looked = 0", ("image", "video")),
    "taken": ("taken IS NULL", ("image", "video")),
    "lengths": ("seconds IS NULL", ("video", "audio")),
}
EVERYTHING = Choice()


@dataclass(frozen=True)
class Facts:
    """What a file says about itself. Everything is 0 if it does not say it."""

    media_id: int
    width: int = 0
    height: int = 0
    taken: float = 0
    seconds: float | None = 0


def _text(value: str) -> str:
    """Make names readable that are not valid text. They exist on Linux."""
    return value.encode("utf-8", "replace").decode()


def _numbers(ids: Iterable[object]) -> str:
    """Hand many numbers to the database as one value."""
    return f"[{','.join(str(int(str(number))) for number in ids)}]"


class MediaIndex:
    def __init__(
        self,
        database: Database,
        folders: Callable[[], list[Path]],
        film_pictures: Callable[[], bool],
        may_change: Callable[[Path], bool] = lambda folder: True,
        called: Callable[[Path], str] = lambda folder: folder.name or str(folder),
    ) -> None:
        """``film_pictures`` tells whether there can be a small picture of a video.

        ``may_change`` tells whether this person may do more than look in a folder, and ``called`` is its name for them.
        """
        self._may_change = may_change
        self._called = called
        self._database = database
        self._folders = folders
        self._film_pictures = film_pictures
        self.places = Places(database)
        # The files with a word in what is written about them.
        self.described: Callable[[str], Sequence[str]] = lambda word: ()
        self.worded: Callable[[str], Sequence[str]] = lambda kind: ()  # Files with "captions" or "subtitles".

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
                self._database.write("UPDATE gallery_folders SET complete = 0 WHERE id = ?", row["id"])

    # --- Reading the disk ---

    def scan(
        self,
        check: Callable[[], None],
        progress: Callable[[int], None],
        *,
        quick: bool = False,
        only: tuple[int, str] | None = None,
    ) -> dict[str, int]:
        """Compare the folders with the database. Files that did not change cost no writing.

        With ``quick``, only the folders are read whose own time of change is new. ``only`` is one place to look at,
        with everything inside of it.
        """
        disk, folders = Disk(self._database, self.places), self.folders()
        if only is not None:
            folders = {number: root for number, root in folders.items() if number == only[0]}
        return disk.compare(folders, check, progress, quick=quick, start=only[1] if only else "")

    def is_overdue(self) -> bool:
        """Whether a folder was not looked through completely for a day. A quick look misses some rare changes."""
        now = time.time()
        folders = self.folders()
        rows = self._database.read("SELECT id, complete FROM gallery_folders")
        return any(row["id"] in folders and not now - A_DAY < row["complete"] <= now for row in rows)

    def is_known(self) -> bool:
        """Whether there is a list to show while the disk is compared with it."""
        folders = self.folders()
        rows = self._database.read("SELECT id FROM gallery_folders WHERE complete > 0")
        return bool(folders) and folders.keys() <= {row["id"] for row in rows}

    def add(self, root: Path, files: Iterable[Path]) -> None:
        """Take in new files at once, without looking through all folders."""
        folder = next((number for number, path in self.folders().items() if path == root), None)
        if folder is None or self.count() >= MAX_FILES:
            return
        for path in files:
            try:
                info, relative = path.lstat(), path.relative_to(root).as_posix()
                row = row_of(folder, root, relative, info.st_size, info.st_mtime)
            except (OSError, ValueError):
                continue  # The next search for files decides.
            self._database.write(INSERT, *row)
            self.places.add(folder, row[2])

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
                 " (SELECT folder, relative FROM gallery_tags WHERE instr(tag, ?) > 0)"
                 " OR m.id IN (SELECT value FROM json_each(?)))", word, word, _numbers(self.described(word)))  # fmt: skip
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
        if choice.shape in SHAPES:
            only(SHAPES[choice.shape])
        if choice.edge:
            only("MAX(m.width, m.height) >= ?", choice.edge)
        if choice.captions:
            only("m.id IN (SELECT value FROM json_each(?))", _numbers(self.worded("captions")))
        if choice.subtitles:
            only(
                f"(m.id IN (SELECT value FROM json_each(?)) OR {_BESIDE})",  # noqa: S608 - a constant
                _numbers(self.worded("subtitles")),
            )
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

    def anyone(self) -> dict[str, Any] | None:
        """Any picture out of the folders of this person."""
        folders = [*self.folders()]
        rows = self._database.read(
            f"SELECT id FROM gallery_media WHERE folder IN ({','.join('?' * len(folders))}) AND mime LIKE 'image/%' AND broken = 0 ORDER BY random() LIMIT 1",  # noqa: S608 - only question marks
            *folders,
        )  # fmt: skip
        return self.describe([rows[0]["id"]])[0] if rows else None

    def pictured(self, ids: Sequence[int], *, films: bool) -> list[int]:
        """Return those of these files that have something to see, in the same order. Links are not among them."""
        rows = self._database.read(
            "SELECT id FROM gallery_media WHERE folder <> ? AND (mime LIKE 'image/%' OR (? AND mime LIKE 'video/%')) AND id IN (SELECT value FROM json_each(?))",
            WEB, films, _numbers(ids),
        )  # fmt: skip
        good = {row["id"] for row in rows}
        return [number for number in ids if number in good]

    def films(self, ids: Sequence[int]) -> list[int]:
        """Return the videos among these files, in the same order. Links are not among them."""
        rows = self._database.read(
            "SELECT id FROM gallery_media WHERE folder <> ? AND mime LIKE 'video/%' AND id IN (SELECT value FROM json_each(?))",
            WEB, _numbers(ids),
        )  # fmt: skip
        good = {row["id"] for row in rows}
        return [number for number in ids if number in good]

    def stamps(self, stamp: Callable[[int, float], str]) -> list[tuple[str, str]]:
        """Return the ids of all pictures and videos, with what stays the same when a file gets another name."""
        rows = self._database.read("SELECT id, size, modified FROM gallery_media WHERE folder <> ? AND mime NOT LIKE 'audio/%'", WEB)  # fmt: skip
        return [(str(row["id"]), stamp(row["size"], row["modified"])) for row in rows]

    def told(self, words: Sequence[str], limit: int) -> list[Any]:
        """Return the newest files with all of these words in what is written about them."""
        folders = self.folders()
        fits = "".join(" AND m.id IN (SELECT value FROM json_each(?))" for _ in words)
        return self._database.read(
            f"SELECT m.id, m.relative, m.directory, m.folder, m.mime, p.id AS place {_FROM}"
            " JOIN gallery_places p ON p.folder = m.folder AND p.directory = m.directory"
            f" WHERE m.folder IN ({','.join('?' * len(folders))}){fits} ORDER BY {SORTS['newest']} LIMIT ?",
            *folders, *(_numbers(self.described(word)) for word in words), limit,
        )  # fmt: skip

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
            f"SELECT m.*, f.path, s.created AS saved, r.stars, c.at AS cover, p.id AS around {_FROM}"
            " LEFT JOIN gallery_folders f ON f.id = m.folder"
            " LEFT JOIN gallery_covers c ON c.folder = m.folder AND c.relative = m.relative"
            " LEFT JOIN gallery_places p ON p.folder = m.folder AND p.directory = m.directory"
        )
        rows = self._database.read(f"{sql} WHERE m.id IN ({marks})", *ids)  # only question marks
        found = {row["id"]: row for row in rows}
        pictured = ("image/", "video/") if self._film_pictures() else ("image/",)
        free = {path: self._may_change(Path(path)) for path in {row["path"] for row in rows if row["path"]}}
        names = {path: self._called(Path(path)) for path in free}
        return [
            {**_public(found[number], pictured, names), "change": free.get(found[number]["path"], True)}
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

    def page_of(self, root: Path, file: Path) -> str:
        """The page that shows a file in its folder, if it is known."""
        folder = next((number for number, path in self.folders().items() if path == root), None)
        rows = self._database.read(
            "SELECT m.id, p.id AS place FROM gallery_media m JOIN gallery_places p ON p.folder = m.folder AND p.directory = m.directory"
            " WHERE m.folder = ? AND m.relative = ?", folder, file.relative_to(root).as_posix(),
        ) if folder is not None else []  # fmt: skip
        return f"file/{rows[0]['place']}/{rows[0]['id']}" if rows else ""

    def root_of(self, media_id: str) -> Path | None:
        return self.folders().get(self.place_of(int(media_id))[0])

    def moved(self, media_id: int, folder: int, relative: str) -> None:
        """Write down the new place of a file. It keeps its number, so open pages still know it."""
        root = self.folders()[folder]
        self._database.write("DELETE FROM gallery_media WHERE folder = ? AND relative = ? AND id <> ?", folder, relative, media_id)  # fmt: skip
        row = row_of(folder, root, relative, 0, 0.0)
        self.places.add(folder, row[2])
        self._database.write(
            "UPDATE gallery_media SET folder = ?, relative = ?, directory = ?, sort_name = ?, search = ?, mime = ?,"
            " drawn = 0 WHERE id = ?", *row[:6], media_id,
        )  # fmt: skip

    def renewed(self, media_id: int, info: os.stat_result) -> None:
        """The file has another content now, so everything that was read from it is read again."""
        self._database.write(RENEW, info.st_size, info.st_mtime, media_id)

    def forget(self, media_id: int) -> None:
        self._database.write("DELETE FROM gallery_media WHERE id = ?", media_id)

    # --- Sizes ---

    def unread(self, what: str, *, films: bool) -> list[int]:
        """Return files of which nobody has read this yet, newest first: their ``sizes``, ``lengths`` or when they were ``taken``."""
        if what not in _UNREAD:
            return []
        missing, all_kinds = _UNREAD[what]
        kinds = [kind for kind in all_kinds if films or kind == "image"]
        folders = list(self.folders())
        marks, kind_marks = (",".join("?" * len(items)) for items in (folders, kinds))
        rows = self._database.read(
            f"SELECT id FROM gallery_media WHERE {missing} AND folder IN ({marks})"  # noqa: S608 - question marks and constants
            f" AND substr(mime, 1, instr(mime, '/') - 1) IN ({kind_marks}) ORDER BY modified DESC",
            *folders, *kinds,
        )  # fmt: skip
        return [row["id"] for row in rows]

    def learn(self, facts: Iterable[Facts]) -> None:
        """Remember what was read from files. 0 means that a file does not have it."""
        with self._database.transaction():
            for one in facts:
                self._database.write(
                    "UPDATE gallery_media SET looked = 1, width = ?, height = ?, taken = ?, seconds = ? WHERE id = ?",
                    one.width, one.height, one.taken, one.seconds, one.media_id,
                )  # fmt: skip

    def resolve(self, folder: int, relative: str) -> Path | None:
        """Find a file again for a job that may run later."""
        root = self.folders().get(folder)
        path = resolve_inside(root, relative) if root is not None else None
        return path if path is not None and type_here(path.name) else None

    def is_broken(self, media_id: int) -> bool:
        rows = self._database.read("SELECT broken FROM gallery_media WHERE id = ?", media_id)
        return bool(rows and rows[0]["broken"])

    def content(self, media_id: int) -> tuple[int, float]:
        """What changes together with the content of a file."""
        rows = self._database.read("SELECT size, modified FROM gallery_media WHERE id = ?", media_id)
        return (rows[0]["size"], rows[0]["modified"]) if rows else (-1, 0.0)

    def mark_broken(self, media_id: int, content: tuple[int, float]) -> None:
        """Do not try again to read this content. The file may have been replaced in the meantime."""
        self._database.write(
            "UPDATE gallery_media SET broken = 1 WHERE id = ? AND size = ? AND modified = ?",
            media_id,
            *content,
        )

    # --- Previews that nobody asked for yet ---

    def _to_draw(self, kinds: Sequence[str]) -> tuple[str, list[Any]]:
        folders = list(self.folders())
        marks, kind_marks = (",".join("?" * len(items)) for items in (folders, kinds))
        return (
            f"drawn = 0 AND broken = 0 AND folder IN ({marks})"
            f" AND substr(mime, 1, instr(mime, '/') - 1) IN ({kind_marks})",
            [*folders, *kinds],
        )

    def without_preview(self, kinds: Sequence[str]) -> list[int]:
        """Return the files of which no small picture was made yet, newest first."""
        where, values = self._to_draw(kinds)
        rows = self._database.read(
            f"SELECT id FROM gallery_media WHERE {where} ORDER BY modified DESC",  # noqa: S608 - question marks
            *values,
        )
        return [row["id"] for row in rows]

    def drawn(self, media_id: int) -> None:
        self._database.write("UPDATE gallery_media SET drawn = 1 WHERE id = ? AND drawn = 0", media_id)

    def lasts(self, media_id: int, seconds: float) -> None:
        self._database.write("UPDATE gallery_media SET seconds = ? WHERE id = ?", seconds, media_id)

    def draw_no_more(self, kinds: Sequence[str]) -> None:
        """The place for previews is full. From now on, the others are made when somebody sees them."""
        where, values = self._to_draw(kinds)
        self._database.write(f"UPDATE gallery_media SET drawn = 1 WHERE {where}", *values)  # noqa: S608 - the same


def _public(row: Any, pictured: tuple[str, ...], names: Mapping[str, str]) -> dict[str, Any]:
    media_id, version = row["id"], int(row["modified"])
    base = "/api/addons/gallery/"
    web = row["folder"] == WEB
    pictured = pictured[:1] if web else pictured
    place = (t("On the web"), row["directory"]) if web else (names.get(row["path"], ""), row["directory"])
    # Only Safari can show HEIC itself.
    way = "link" if web else "view" if row["mime"] == "image/heic" else "media"
    # The page asks for motion that is None, see motion.py.
    may_move = not web and row["mime"] in MAY_MOVE and row["moving"] != 2
    motion = "" if not may_move else MAY_MOVE[row["mime"]] if row["moving"] else None
    chosen = f"-{round(row['cover'] * 100)}" if row["cover"] is not None else ""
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
        "cover": row["cover"] is not None,
        "web": web,
        "motion": motion,
        # None means that nobody looked yet, see motion.py.
        "seconds": row["seconds"]
        if not web and row["mime"].startswith("video/") and row["mime"].startswith(pictured)
        else 0,
        "moving": f"{base}moving/{media_id}?v={version}" if motion else "",
        "thumb": f"{base}tile/{media_id}?v={version}{chosen}"
        if not row["broken"] and row["mime"].startswith(pictured)
        else "",
        "url": f"{base}{way}/{media_id}?v={version}",
        "download_url": "" if web else f"{base}download/{media_id}",
    }
