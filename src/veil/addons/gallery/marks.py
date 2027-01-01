# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What people add to their files: favourites, stars, tags and albums. The files themselves never change."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Sequence
from typing import Any

from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.i18n import number_text, t
from veil.core.zipping import MAX_ITEMS

MAX_TAG = 50
MAX_TAGS = 50  # For one file.
MAX_SHOWN_TAGS = 500
MAX_ALBUMS = 500
MAX_ALBUM_FILES = 20_000
MAX_NAME = 80
_PLACES = (
    "gallery_saved",
    "gallery_stars",
    "gallery_tags",
    "gallery_refused_tags",
    "gallery_album_files",
    "gallery_covers",
)
# ruff: noqa: S608 - only the fixed names of tables and question marks are put together here.
_OF = "SELECT folder, relative FROM gallery_media WHERE id = ?"


def check_ids(value: object) -> list[int]:
    if (
        not isinstance(value, list)
        or not 1 <= len(value) <= MAX_ITEMS
        or not all(type(item) is int for item in value)
    ):
        raise Problem(t("Choose between 1 and {most} files.", most=MAX_ITEMS))
    return list(dict.fromkeys(value))


def check_tags(value: object) -> list[str]:
    if not isinstance(value, list) or len(value) > MAX_TAGS or not all(isinstance(tag, str) for tag in value):
        raise Problem(t("A file can have up to {most} tags.", most=MAX_TAGS))
    tags = [" ".join(tag.split()).casefold() for tag in value]
    if any(len(tag) > MAX_TAG or not tag.isprintable() or "," in tag for tag in tags):
        raise Problem(t("A tag can have up to {most} letters, and no comma.", most=MAX_TAG))
    return list(dict.fromkeys(tag for tag in tags if tag))


class Marks:
    def __init__(self, database: Database) -> None:
        self._database = database

    # --- For some files ---

    def save(self, ids: Sequence[int], saved: bool) -> None:
        database = self._database
        with database.transaction():
            for media_id, created in zip(ids, database.next_times("gallery_saved", len(ids)), strict=True):
                if saved:
                    database.write("INSERT OR IGNORE INTO gallery_saved SELECT folder, relative, ? FROM gallery_media"
                                   " WHERE id = ?", created, media_id)  # fmt: skip
                else:
                    database.write(f"DELETE FROM gallery_saved WHERE (folder, relative) IN ({_OF})", media_id)
            self.check_saved()

    def check_saved(self) -> None:
        if self._database.read("SELECT COUNT(*) AS n FROM gallery_saved")[0]["n"] > MAX_ITEMS:
            raise Problem(t("You can save up to {most} files. Albums can hold more.", most=MAX_ITEMS))

    def rate(self, ids: Sequence[int], stars: object) -> None:
        if type(stars) is not int or not 0 <= stars <= 5:
            raise Problem("Choose up to 5 stars.")
        with self._database.transaction():
            for media_id in ids:
                self._database.write(
                    f"DELETE FROM gallery_stars WHERE (folder, relative) IN ({_OF})", media_id
                )
                if stars:
                    self._database.write(
                        "INSERT INTO gallery_stars SELECT folder, relative, ? FROM gallery_media WHERE id = ?",
                        stars, media_id,
                    )  # fmt: skip

    def tag(self, ids: Sequence[int], add: Sequence[str], remove: Sequence[str]) -> None:
        with self._database.transaction():
            for media_id in ids:
                for tag in remove:
                    self._database.write(
                        "INSERT OR IGNORE INTO gallery_refused_tags SELECT folder, relative, tag FROM gallery_tags"
                        f" WHERE (folder, relative) IN ({_OF}) AND tag = ? AND made",
                        media_id, tag,
                    )  # fmt: skip
                    self._database.write(
                        f"DELETE FROM gallery_tags WHERE (folder, relative) IN ({_OF}) AND tag = ?",
                        media_id, tag,
                    )  # fmt: skip
                for tag in add:
                    self._database.write(
                        f"DELETE FROM gallery_refused_tags WHERE (folder, relative) IN ({_OF}) AND tag = ?",
                        media_id, tag,
                    )  # fmt: skip
                    self._database.write(
                        "INSERT INTO gallery_tags (folder, relative, tag) SELECT folder, relative, ? FROM gallery_media WHERE id = ?"
                        " ON CONFLICT DO UPDATE SET made = 0",
                        tag, media_id,
                    )  # fmt: skip
                if add and len(self.tags_of(media_id)) > MAX_TAGS:
                    raise Problem(t("A file can have up to {most} tags.", most=MAX_TAGS))

    def suggest(self, media_id: int, tags: Sequence[str]) -> bool:
        """Keep the tags that a model found, in place of its older ones. Those of a person stay, and refused ones stay away.
        Return whether something changed."""
        before = self.made_of(media_id)
        with self._database.transaction():
            self._database.write(
                f"DELETE FROM gallery_tags WHERE (folder, relative) IN ({_OF}) AND made", media_id
            )
            room = MAX_TAGS - len(self.tags_of(media_id))
            for tag in dict.fromkeys(" ".join(tag.split()).casefold() for tag in tags):
                if room <= 0 or not 0 < len(tag) <= MAX_TAG or "," in tag:
                    continue
                room -= self._database.write(
                    "INSERT OR IGNORE INTO gallery_tags (folder, relative, tag, made) SELECT folder, relative, ?, 1 FROM gallery_media AS m"
                    " WHERE id = ? AND NOT EXISTS (SELECT 1 FROM gallery_refused_tags AS r WHERE r.folder = m.folder AND r.relative = m.relative AND r.tag = ?)",
                    tag, media_id, tag,
                )  # fmt: skip
        return self.made_of(media_id) != before

    def counted(self, ids: Sequence[int]) -> list[dict[str, Any]]:
        """Return all tags of these files, with the number of files that have each one."""
        rows = self._database.read(
            "SELECT t.tag, COUNT(*) AS count FROM gallery_tags t JOIN gallery_media m ON m.folder = t.folder AND m.relative = t.relative"
            " WHERE m.id IN (SELECT value FROM json_each(?)) GROUP BY t.tag ORDER BY count DESC, t.tag LIMIT ?",
            json.dumps(list(ids)), MAX_SHOWN_TAGS,
        )  # fmt: skip
        return [dict(row) for row in rows]

    def made_of(self, media_id: int) -> list[str]:
        """Return those tags that a model wrote."""
        rows = self._database.read(
            f"SELECT tag FROM gallery_tags WHERE (folder, relative) IN ({_OF}) AND made ORDER BY tag",
            media_id,
        )
        return [row["tag"] for row in rows]

    def tags_of(self, media_id: int) -> list[str]:
        rows = self._database.read(
            f"SELECT tag FROM gallery_tags WHERE (folder, relative) IN ({_OF}) ORDER BY tag",
            media_id,
        )
        return [row["tag"] for row in rows]

    def albums_of(self, media_id: int) -> list[int]:
        rows = self._database.read(
            f"SELECT album FROM gallery_album_files WHERE (folder, relative) IN ({_OF})",
            media_id,
        )
        return [row["album"] for row in rows]

    def tags(self) -> list[dict[str, Any]]:
        """Return the tags that are used most."""
        rows = self._database.read(
            "SELECT tag, COUNT(*) AS count FROM gallery_tags GROUP BY tag ORDER BY count DESC, tag LIMIT ?",
            MAX_SHOWN_TAGS,
        )
        return [dict(row) for row in rows]

    # --- Following a file ---

    def moved(self, folder: int, relative: str, new_folder: int, new_relative: str) -> None:
        for table in _PLACES:
            self._database.write(
                f"UPDATE OR REPLACE {table} SET folder = ?, relative = ? WHERE folder = ? AND relative = ?",
                new_folder, new_relative, folder, relative,
            )  # fmt: skip

    def forget(self, folder: int, relative: str) -> None:
        for table in _PLACES:
            self._database.write(f"DELETE FROM {table} WHERE folder = ? AND relative = ?", folder, relative)

    # --- Albums ---

    def cover(self, media_id: int) -> float | None:
        """The moment of a video that somebody chose for its small picture."""
        rows = self._database.read(
            f"SELECT at FROM gallery_covers WHERE (folder, relative) IN ({_OF})", media_id
        )
        return float(rows[0]["at"]) if rows else None

    def choose_cover(self, media_id: int, at: float | None) -> None:
        with self._database.transaction():
            self._database.write(f"DELETE FROM gallery_covers WHERE (folder, relative) IN ({_OF})", media_id)
            if at is not None:
                self._database.write(
                    "INSERT INTO gallery_covers SELECT folder, relative, ? FROM gallery_media WHERE id = ?",
                    at, media_id,
                )  # fmt: skip
            # Another moment of a film is another chance to get a picture.
            self._database.write("UPDATE gallery_media SET broken = 0 WHERE id = ?", media_id)

    def albums(self) -> list[dict[str, Any]]:
        """Return all albums with the number of their files and the newest one as a cover."""
        rows = self._database.read(
            "SELECT a.id, a.name, COUNT(m.id) AS count, MAX(m.id) FILTER (WHERE substr(m.mime, 1, 6) = 'image/'"
            " AND m.broken = 0) AS cover FROM gallery_albums a"
            " LEFT JOIN gallery_album_files f ON f.album = a.id"
            " LEFT JOIN gallery_media m ON m.folder = f.folder AND m.relative = f.relative"
            " GROUP BY a.id ORDER BY a.name COLLATE NOCASE"
        )
        return [dict(row) for row in rows]

    def _album_name(self, name: str) -> str:
        name = " ".join(name.split())
        if not 1 <= len(name) <= MAX_NAME or not name.isprintable():
            raise Problem(t("Give the album a name with up to {most} letters.", most=MAX_NAME))
        return name

    def new_album(self, name: str) -> int:
        with self._database.transaction():
            if len(self._database.read("SELECT id FROM gallery_albums")) >= MAX_ALBUMS:
                raise Problem(t("There can be up to {most} albums.", most=MAX_ALBUMS))
            created = self._database.next_times("gallery_albums")[0]
            try:
                self._database.write("INSERT INTO gallery_albums (name, created) VALUES (?, ?)",
                                     self._album_name(name), created)  # fmt: skip
            except sqlite3.IntegrityError:
                raise Problem("There is an album with this name already.") from None
            return int(self._database.read("SELECT last_insert_rowid() AS id")[0]["id"])

    def rename_album(self, album: int, name: str) -> None:
        try:
            changed = self._database.write(
                "UPDATE gallery_albums SET name = ? WHERE id = ?", self._album_name(name), album
            )
        except sqlite3.IntegrityError:
            raise Problem("There is an album with this name already.") from None
        if not changed:
            raise Problem("This album no longer exists.", status=404)

    def remove_album(self, album: int) -> None:
        """Only the album goes. Its files stay where they are."""
        self._database.write("DELETE FROM gallery_albums WHERE id = ?", album)

    def fill_album(self, album: int, ids: Sequence[int], inside: bool) -> None:
        database = self._database
        with database.transaction():
            if not database.read("SELECT id FROM gallery_albums WHERE id = ?", album):
                raise Problem("This album no longer exists.", status=404)
            for media_id, created in zip(
                ids, database.next_times("gallery_album_files", len(ids)), strict=True
            ):
                if inside:
                    database.write(
                        "INSERT OR IGNORE INTO gallery_album_files SELECT ?, folder, relative, ? FROM gallery_media"
                        " WHERE id = ?", album, created, media_id,
                    )  # fmt: skip
                else:
                    database.write(
                        f"DELETE FROM gallery_album_files WHERE album = ? AND (folder, relative) IN ({_OF})",
                        album, media_id,
                    )  # fmt: skip
            count = database.read("SELECT COUNT(*) AS n FROM gallery_album_files WHERE album = ?", album)
            if count[0]["n"] > MAX_ALBUM_FILES:
                raise Problem(t("An album can have up to {most} files.", most=number_text(MAX_ALBUM_FILES)))
