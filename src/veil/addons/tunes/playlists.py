# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Lists of songs that people make themselves, also as .m3u files for other players."""

from __future__ import annotations

import re
import time
from collections.abc import Callable, Sequence
from typing import Any

from veil.addons.tunes.library import Library
from veil.addons.tunes.schema import MAX_ENTRIES, MAX_NAME, MAX_PLAYLISTS
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.finding import plain
from veil.core.glances import one_line
from veil.core.i18n import number_text, t

MAX_M3U = 2 * 1024**2
_ABOUT = re.compile(r"#EXTINF:\s*-?\d+(?:\.\d+)?[^,]*,(.*)", re.IGNORECASE)


def _ids(value: object, most: int) -> list[int]:
    if not isinstance(value, list) or len(value) > most or not all(type(song) is int and 0 < song < 10**15 for song in value):  # fmt: skip
        raise Problem(t("A playlist can hold up to {most} songs.", most=number_text(MAX_ENTRIES)))
    return value


def _name(value: str) -> str:
    name = one_line(value)[:MAX_NAME]
    if not name:
        raise Problem("Give the playlist a name.")
    return name


class Playlists:
    def __init__(self, database: Database, library: Library, clock: Callable[[], float] = time.time) -> None:
        self._database = database
        self._library = library
        self._clock = clock

    def all(self) -> list[dict[str, Any]]:
        rows = self._database.read(
            "SELECT p.id, p.name, COUNT(s.id) AS songs, COALESCE(SUM(s.seconds), 0) AS seconds FROM tunes_playlists p"
            " LEFT JOIN tunes_entries e ON e.playlist = p.id LEFT JOIN tunes_songs s ON s.id = e.song GROUP BY p.id ORDER BY p.name COLLATE NOCASE, p.id"
        )  # fmt: skip
        return [{**dict(row), "covers": self.covers(row["id"])} for row in rows]

    def covers(self, playlist: int) -> list[dict[str, int]]:
        """Songs with up to four different pictures."""
        rows = self._database.read(
            "SELECT MIN(s.id) AS id, MAX(s.modified) AS modified, MIN(e.position) AS place FROM tunes_entries e JOIN tunes_songs s ON s.id = e.song"
            " WHERE e.playlist = ? AND s.cover > 0 AND s.gone = 0 GROUP BY s.album_id ORDER BY place LIMIT 4", playlist,
        )  # fmt: skip
        return [{"id": row["id"], "version": int(row["modified"])} for row in rows]

    def row(self, playlist: int) -> Any:
        rows = self._database.read("SELECT * FROM tunes_playlists WHERE id = ?", playlist)
        if not rows:
            raise Problem("This playlist is no longer available.", status=404)
        return rows[0]

    def songs(self, playlist: int) -> list[int]:
        return [row["song"] for row in self._database.read("SELECT song FROM tunes_entries WHERE playlist = ? ORDER BY position", playlist)]  # fmt: skip

    def show(self, playlist: int) -> dict[str, Any]:
        row = self.row(playlist)
        songs = self._library.describe(self.songs(playlist))
        return {"id": row["id"], "name": row["name"], "version": row["version"], "songs": songs, "covers": self.covers(playlist)}  # fmt: skip

    def save(self, playlist: int, name: str) -> int:
        """Make a playlist, or give one another name. Return its number."""
        name = _name(name)
        if playlist:
            self.row(playlist)
            self._database.write("UPDATE tunes_playlists SET name = ?, changed = ?, version = version + 1 WHERE id = ?", name, self._clock(), playlist)  # fmt: skip
            return playlist
        with self._database.transaction():
            if self._database.read("SELECT COUNT(*) AS n FROM tunes_playlists")[0]["n"] >= MAX_PLAYLISTS:
                raise Problem(t("Tunes can keep up to {most} playlists. Delete some of them first.", most=MAX_PLAYLISTS))  # fmt: skip
            now = self._clock()
            self._database.write("INSERT INTO tunes_playlists (name, created, changed) VALUES (?, ?, ?)", name, now, now)  # fmt: skip
            return int(self._database.read("SELECT MAX(id) AS id FROM tunes_playlists")[0]["id"])

    def arrange(self, playlist: int, songs: object, version: int) -> int:
        """Replace the songs of a playlist. Whoever has an older version than the present one has to look first."""
        wanted = _ids(songs, MAX_ENTRIES)
        with self._database.transaction():
            if self.row(playlist)["version"] != version:
                raise Problem("This playlist was changed somewhere else. Look at it again first.", status=409, code="changed")  # fmt: skip
            self._write(playlist, wanted)
        return version + 1

    def _write(self, playlist: int, songs: Sequence[int]) -> None:
        self._database.write("DELETE FROM tunes_entries WHERE playlist = ?", playlist)
        for position, song in enumerate(songs):
            self._database.write("INSERT INTO tunes_entries SELECT ?, ?, id FROM tunes_songs WHERE id = ?", playlist, position, song)  # fmt: skip
        self._database.write("UPDATE tunes_playlists SET changed = ?, version = version + 1 WHERE id = ?", self._clock(), playlist)  # fmt: skip

    def add(self, playlist: int, songs: object) -> int:
        """Put songs at the end, except those that are in it already. Return how many were new."""
        wanted = _ids(songs, MAX_ENTRIES)
        with self._database.transaction():
            self.row(playlist)
            present = self.songs(playlist)
            fresh = [song for song in dict.fromkeys(wanted) if song not in set(present)]
            if len(present) + len(fresh) > MAX_ENTRIES:
                raise Problem(t("A playlist can hold up to {most} songs.", most=number_text(MAX_ENTRIES)))
            if fresh:
                self._write(playlist, [*present, *fresh])
            return len(self.songs(playlist)) - len(present)

    def delete(self, playlist: int) -> None:
        self._database.write("DELETE FROM tunes_playlists WHERE id = ?", playlist)

    # --- Files for other players ---

    def export(self, playlist: int) -> tuple[str, bytes]:
        """Return a name and the content of an .m3u8 file. It names the songs like their folder does, never where that folder is."""
        name, lines = self.row(playlist)["name"], ["#EXTM3U"]
        rows = self._database.read(
            "SELECT s.relative, s.title, s.artist, s.seconds FROM tunes_entries e JOIN tunes_songs s ON s.id = e.song WHERE e.playlist = ? ORDER BY e.position", playlist
        )  # fmt: skip
        for row in rows:
            about = one_line(f"{row['artist']} - {row['title']}" if row["artist"] else row["title"])
            lines += [f"#EXTINF:{round(row['seconds']) or -1},{about}", row["relative"].replace("\n", " ").replace("\r", " ")]  # fmt: skip
        return name, ("\n".join(lines) + "\n").encode("utf-8", "replace")

    def bring_in(self, name: str, text: str) -> dict[str, int]:
        """Make a playlist from an .m3u file. Its paths are only compared with the songs that Tunes knows, and never opened."""
        wanted: list[tuple[list[str], str]] = []
        about = ""
        for raw in text.splitlines():
            line = raw.strip().lstrip("\ufeff")
            if found := _ABOUT.match(line):
                about = found[1].strip()
            elif line and not line.startswith("#"):
                wanted.append(([part for part in plain(line.replace("\\", "/")).split("/") if part], about))
                about = ""
        if not wanted:
            raise Problem("There are no songs in this file.")
        by_name: dict[str, list[tuple[int, list[str]]]] = {}
        by_title: dict[str, int] = {}
        for row in self._database.read("SELECT id, relative, title, artist FROM tunes_songs WHERE gone = 0"):
            parts = plain(row["relative"]).split("/")
            by_name.setdefault(parts[-1], []).append((row["id"], parts))
            by_title.setdefault(plain(f"{row['artist']} - {row['title']}"), row["id"])

        def alike(parts: list[str], others: list[str]) -> int:
            """How many parts of two paths are the same, counted from the end."""
            count = 0
            for one, other in zip(reversed(parts), reversed(others), strict=False):
                if one != other:
                    break
                count += 1
            return count

        songs = []
        for parts, title in wanted[:MAX_ENTRIES]:
            same = by_name.get(parts[-1], []) if parts else []
            song = max(same, key=lambda one: alike(parts, one[1]))[0] if same else by_title.get(plain(title))
            if song:
                songs.append(song)
        if not songs:
            raise Problem("None of the songs in this file are in your folders.")
        with self._database.transaction():
            playlist = self.save(0, name or t("Playlist"))
            self._write(playlist, songs)
        return {"id": playlist, "found": len(songs), "missing": len(wanted) - len(songs)}
