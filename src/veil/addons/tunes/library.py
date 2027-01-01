# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The list of all songs, kept in the database. Real paths never leave this module."""

from __future__ import annotations

import hashlib
import os
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePath
from typing import Any

from veil.addons.tunes.schema import MAX_GONE, MAX_SONGS
from veil.addons.tunes.tags import BESIDE, Tags
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.finding import plain
from veil.core.folder_index import FolderIndex, Kept, in_place, readable
from veil.core.i18n import number_text, t
from veil.core.job import Job
from veil.core.media_types import AUDIO
from veil.core.naming import natural
from veil.security.paths import resolve_inside

MAX_PAGE = 200
MAX_IDS = 5000  # So many songs can be played or added at once.
MAX_WORDS = 8
EMBEDDED, BESIDE_IT = 1, 2  # Where the picture of a song is.
VARIOUS = {"various artists", "various", "va", "v.a.", "verschiedene", "varios artistas", "vários artistas", "varios", "vários"}  # fmt: skip
SORTS = {
    "title": "s.sort, s.id", "artist": "s.lead COLLATE NOCASE, s.album COLLATE NOCASE, s.disc, s.track, s.sort", "newest": "s.added DESC, s.id DESC",
    "album": "s.album COLLATE NOCASE, s.album_id, s.disc, s.track, s.sort", "longest": "s.seconds DESC, s.id", "plays": "s.plays DESC, s.sort", "loved": "s.loved DESC",
    "year": "s.year DESC, s.album COLLATE NOCASE, s.disc, s.track", "file": "s.relative",
}  # fmt: skip
_SHOWN = "s.id, s.title, s.artist, s.album, s.album_id, s.artist_id, s.genre, s.year, s.track, s.disc, s.seconds, s.size, s.relative, s.cover, s.loved, s.plays, s.broken, s.gone, s.modified"  # fmt: skip


@dataclass(frozen=True)
class Choice:
    """Which songs to show. Everything that is left out does not matter."""

    view: str = "all"  # "all", "album", "artist", "genre", "place" or "loved".
    of: str = ""
    search: str = ""
    sort: str = "title"


def id_of(*parts: str) -> str:
    """The same name always has the same id, so an address still fits after all files were read again."""
    return hashlib.sha256("\0".join(plain(part) for part in parts).encode()).hexdigest()[:16]


KEPT = Kept(
    folders="tunes_folders", files="tunes_songs", accepts=lambda name: PurePath(name).suffix.lower() in AUDIO,
    # Songs that somebody loved, played or put into a playlist stay in the list without their file.
    free="{row}.loved = 0 AND {row}.plays = 0 AND NOT EXISTS (SELECT 1 FROM tunes_entries e WHERE e.song = {row}.id)", latest="played",
    most=MAX_SONGS, most_gone=MAX_GONE,
    too_many=lambda: t("Tunes can show up to {most} songs. Choose smaller folders.", most=number_text(MAX_SONGS)),
    counted=lambda count: t("{count} songs found", count=number_text(count)), reading=lambda: t("Reading what the songs say about themselves"),
)  # fmt: skip


class Library:
    def __init__(self, database: Database, folders: Callable[[], list[Path]], tags: Tags, clock: Callable[[], float] = time.time) -> None:  # fmt: skip
        self._database = database
        self._tags = tags
        self._clock = clock
        self._pictures: dict[
            tuple[int, str], bool
        ] = {}  # Folders with a picture for their songs, during one search.
        self._index = FolderIndex(database, KEPT, lambda: {str(path): path for path in folders()}, self._read, clock)  # fmt: skip
        self.folders = self._index.folders
        self.leave_folders = self._index.leave_folders
        self.add = self._index.add
        self.count = self._index.count
        self.number_of = self._index.number_of
        self.place_name = self._index.place_name

    def here(self) -> tuple[str, list[int]]:
        """The condition for songs that can be played now."""
        return self._index.here("s")

    # --- Reading the disk ---

    def scan(self, job: Job) -> dict[str, int]:
        """Compare the folders with the list, and read what new files say about themselves."""
        self._pictures = {}
        seen, changed, read = self._index.scan(job)
        return {"songs": seen, "changed": changed, "read": read}

    def _read(self, row: Any, root: Path, path: Path, job: Job | None) -> dict[str, Any]:
        directory = row["directory"]
        try:
            tags, broken = self._tags.read(path, job), 0
        except Problem:
            tags, broken = {}, 1
        title = tags.get("title") or readable(path.stem)
        artist, album, maker = (str(tags.get(key) or "") for key in ("artist", "album", "album_artist"))
        lead = maker if maker and plain(maker) not in VARIOUS else "" if maker else artist
        lead = lead or artist
        where = (row["folder"], directory)
        beside = self._pictures.get(where) if job is not None else None
        if beside is None:
            beside = self._beside(root, directory) is not None
            if job is not None:
                self._pictures[where] = beside
        # Without the artist of an album, songs of one folder belong together, whoever sings them.
        album_id = (id_of(maker, album) if maker else id_of(str(where[0]), directory, album)) if album else ""
        return {
            "broken": broken, "title": title, "artist": artist, "album": album, "album_artist": maker, "genre": tags.get("genre") or "",
            "year": tags.get("year") or 0, "disc": tags.get("disc") or 0, "track": tags.get("track") or 0, "seconds": tags.get("seconds") or 0,
            "cover": EMBEDDED if tags.get("cover") else BESIDE_IT if beside else 0, "lead": lead, "album_id": album_id,
            "artist_id": id_of(lead) if lead else "", "sort": natural(title), "search": plain("\n".join((title, artist, album, maker))),
        }  # fmt: skip

    @staticmethod
    def _beside(root: Path, directory: str) -> Path | None:
        """The picture of the album in this directory."""
        try:
            names = {entry.name.lower(): entry.name for entry in os.scandir(root / directory)}
        except OSError:
            return None
        name = next((names[name] for name in BESIDE if name in names), "")
        return resolve_inside(root, f"{directory}/{name}" if directory else name) if name else None

    def seconds_of(self, path: Path) -> float:
        """How long a song lasts that is not in the library yet."""
        try:
            return float(self._tags.read(path, None).get("seconds") or 0)
        except Problem:
            return 0.0

    def known(self) -> dict[str, list[tuple[int, float]]]:
        """All songs that can be played, by their artist and title, with how long they last."""
        where, folders = self.here()
        found: dict[str, list[tuple[int, float]]] = {}
        for row in self._database.read(f"SELECT s.id, s.artist, s.title, s.seconds FROM tunes_songs s WHERE {where}", *folders):  # noqa: S608 - question marks  # fmt: skip
            found.setdefault(plain(f"{row['artist']}\n{row['title']}"), []).append(
                (row["id"], row["seconds"])
            )
        return found

    # --- One song ---

    def row(self, song: object) -> Any:
        row = self._index.row(song)
        if row is None:
            raise Problem("This song is no longer available.", status=404)
        return row

    def locate(self, song: object) -> tuple[Path, Path, Any]:
        """Return the checked file of a song, its chosen folder, and its row."""
        row = self.row(song)
        found = self._index.locate(row)
        if found is None:
            raise Problem("This song is no longer available. Maybe its folder is not connected.", status=404)
        return *found, row

    def picture(self, song: object, *, large: bool) -> Path:
        path, root, row = self.locate(song)
        beside = self._beside(root, row["directory"]) if row["cover"] == BESIDE_IT else None
        key = f"{path}\0{row['size']}\0{row['modified']}\0{beside.stat().st_mtime_ns if beside else 0}"
        return self._tags.cover(path, key, beside, large=large)

    # --- Finding ---

    def _where(self, choice: Choice) -> tuple[str, list[Any]]:
        where, values = self.here()
        found: list[Any] = [*values]
        columns = {"album": "s.album_id = ?", "artist": "s.artist_id = ?", "genre": "s.genre = ?"}
        if choice.view in columns:
            where, found = f"{where} AND {columns[choice.view]}", [*found, choice.of]
        elif choice.view == "loved":
            where += " AND s.loved > 0"
        elif choice.view == "place":
            condition, more = in_place(choice.of, "s")
            where, found = f"{where} AND {condition}", [*found, *more]
        for word in plain(choice.search).split()[:MAX_WORDS]:
            where, found = f"{where} AND instr(s.search, ?) > 0", [*found, word]
        return where, found

    def ids(self, choice: Choice, limit: int = MAX_IDS) -> list[int]:
        where, values = self._where(choice)
        order = SORTS.get(choice.sort, SORTS["title"])
        return [row["id"] for row in self._database.read(f"SELECT s.id FROM tunes_songs s WHERE {where} ORDER BY {order} LIMIT ?", *values, limit)]  # noqa: S608 - fixed texts  # fmt: skip

    def songs(self, choice: Choice, start: int = 0, limit: int = MAX_PAGE) -> tuple[list[dict[str, Any]], int, float]:  # fmt: skip
        """Return a part of the songs, how many there are, and how long they last."""
        where, values = self._where(choice)
        order = SORTS.get(choice.sort, SORTS["title"])
        total = self._database.read(f"SELECT COUNT(*) AS n, COALESCE(SUM(s.seconds), 0) AS seconds FROM tunes_songs s WHERE {where}", *values)[0]  # noqa: S608 - fixed texts  # fmt: skip
        rows = self._database.read(f"SELECT {_SHOWN} FROM tunes_songs s WHERE {where} ORDER BY {order} LIMIT ? OFFSET ?", *values, min(limit, MAX_PAGE), max(0, start))  # noqa: S608 - fixed texts  # fmt: skip
        return [public(row) for row in rows], total["n"], total["seconds"]

    def describe(self, ids: Sequence[int]) -> list[dict[str, Any]]:
        """Return these songs in the same order, also those that cannot be played at the moment."""
        folders, found = set(self.folders()), {}
        for start in range(0, len(ids), 500):
            part = ids[start : start + 500]
            rows = self._database.read(f"SELECT {_SHOWN}, s.folder FROM tunes_songs s WHERE s.id IN ({','.join('?' * len(part))})", *part)  # noqa: S608 - question marks  # fmt: skip
            found.update({row["id"]: {**public(row), "away": bool(row["gone"]) or row["folder"] not in folders} for row in rows})  # fmt: skip
        return [found[song] for song in ids if song in found]

    def size(self) -> tuple[int, int, float]:
        """How many songs there are, how much room they take, and how long they last."""
        where, folders = self.here()
        row = self._database.read(f"SELECT COUNT(*) AS n, COALESCE(SUM(s.size), 0) AS size, COALESCE(SUM(s.seconds), 0) AS seconds FROM tunes_songs s WHERE {where}", *folders)[0]  # noqa: S608 - question marks  # fmt: skip
        return row["n"], row["size"], row["seconds"]

    # --- Albums, artists, genres and folders ---

    def _groups(self, columns: str, key: str, order: str, search: str, more: str, values: Sequence[Any], start: int) -> tuple[list[Any], int]:  # fmt: skip
        where, found = self._where(Choice(search=search))
        where = f"{where} AND {key} <> ''{more}"
        total = self._database.read(f"SELECT COUNT(DISTINCT {key}) AS n FROM tunes_songs s WHERE {where}", *found, *values)[0]["n"]  # noqa: S608 - fixed texts  # fmt: skip
        # The picture of a group is that of one of its songs. MAX finds one with a picture if there is one.
        rows = self._database.read(
            f"SELECT {columns}, COUNT(*) AS songs, SUM(s.seconds) AS seconds, MAX(CASE WHEN s.cover > 0 THEN s.id ELSE 0 END) AS cover,"  # noqa: S608 - fixed texts
            f" MAX(s.modified) AS modified FROM tunes_songs s WHERE {where} GROUP BY {key} ORDER BY {order} LIMIT ? OFFSET ?",
            *found, *values, MAX_PAGE, max(0, start),
        )  # fmt: skip
        return rows, total

    def albums(self, search: str = "", sort: str = "title", artist: str = "", start: int = 0) -> tuple[list[dict[str, Any]], int]:  # fmt: skip
        order = {"newest": "MAX(s.added) DESC", "year": "MAX(s.year) DESC, name COLLATE NOCASE", "artist": "maker COLLATE NOCASE, name COLLATE NOCASE"}.get(sort, "name COLLATE NOCASE")  # fmt: skip
        columns = "s.album_id AS id, MAX(s.album) AS name, MAX(s.lead) AS maker, MIN(s.lead) AS other, MAX(s.album_artist) AS album_artist, MAX(s.year) AS year"  # fmt: skip
        rows, total = self._groups(columns, "s.album_id", order, search, " AND s.artist_id = ?" if artist else "", [artist] if artist else [], start)  # fmt: skip
        return [{**_group(row), "artist": row["album_artist"] or (row["maker"] if row["maker"] == row["other"] else t("Various artists")), "year": row["year"]} for row in rows], total  # fmt: skip

    def artists(self, search: str = "", start: int = 0) -> tuple[list[dict[str, Any]], int]:
        rows, total = self._groups("s.artist_id AS id, MAX(s.lead) AS name, COUNT(DISTINCT NULLIF(s.album_id, '')) AS albums", "s.artist_id", "name COLLATE NOCASE", search, "", (), start)  # fmt: skip
        return [{**_group(row), "albums": row["albums"]} for row in rows], total

    def genres(self, search: str = "", start: int = 0) -> tuple[list[dict[str, Any]], int]:
        rows, total = self._groups("s.genre AS id, s.genre AS name", "s.genre", "songs DESC, name COLLATE NOCASE", search, "", (), start)  # fmt: skip
        return [_group(row) for row in rows], total

    def places(self, inside: str) -> list[dict[str, Any]]:
        """Return the folders in a folder, with how many songs are in them."""
        found = self._index.places(inside)
        if found is None:
            raise Problem("This folder is no longer available.", status=404)
        return [{"id": place, "name": name, "songs": songs} for place, name, songs in found]

    # --- Hearts ---

    def love(self, song: object, loved: bool) -> None:
        row = self.row(song)
        self._database.write("UPDATE tunes_songs SET loved = ? WHERE id = ?", (row["loved"] or self._clock()) if loved else 0, row["id"])  # fmt: skip


def _group(row: Any) -> dict[str, Any]:
    return {"id": row["id"], "name": row["name"], "songs": row["songs"], "seconds": row["seconds"], "cover": row["cover"], "version": int(row["modified"])}  # fmt: skip


def public(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"], "title": row["title"], "artist": row["artist"], "album": row["album"], "album_id": row["album_id"], "artist_id": row["artist_id"],
        "genre": row["genre"], "year": row["year"], "track": row["track"], "disc": row["disc"], "seconds": row["seconds"], "cover": row["cover"] > 0,
        "size": row["size"], "ending": Path(row["relative"]).suffix, "loved": row["loved"] > 0, "plays": row["plays"], "broken": bool(row["broken"]), "version": int(row["modified"]),
    }  # fmt: skip
