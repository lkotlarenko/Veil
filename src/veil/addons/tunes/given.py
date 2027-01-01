# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Songs, albums and playlists that people share. Only what can be played at this very moment is there, and its place is never told."""

from __future__ import annotations

import shutil
from collections.abc import Sequence
from pathlib import Path
from typing import IO, TYPE_CHECKING

from veil.addons.tunes.about import AboutTunes
from veil.addons.tunes.library import Choice, Library
from veil.addons.tunes.playlists import Playlists
from veil.core.contract import Addon
from veil.core.errors import Problem
from veil.core.filing import has_room, save_free
from veil.core.finding import plain
from veil.core.i18n import N, many
from veil.core.inputs import OfferedFile
from veil.core.job import Job
from veil.core.sharing import MAX_LISTED, Parcel, SharedFile, SharedItem
from veil.core.zipping import safe_name

SONG, ALBUM, PLAYLIST = "song", "album", "playlist"
NO_FOLDER = N("Choose a folder for your music in the settings of Tunes first.")


def _number(item: str) -> int:
    return int(item) if item.isascii() and item.isdigit() and len(item) < 16 else 0


class SharedTunes(AboutTunes, Addon):
    library: Library
    playlists: Playlists

    if TYPE_CHECKING:

        def files_added(self, folder: Path, files: Sequence[Path]) -> None: ...

    def shared_item(self, kind: str, item: str) -> SharedItem | None:
        if kind == PLAYLIST:
            try:
                row = self.playlists.row(_number(item))
            except Problem:
                return None
            ids, title, mark = self.playlists.songs(row["id"]), row["name"], str(row["created"])
        elif kind == ALBUM:
            ids = self.library.ids(Choice(view="album", of=item, sort="album"))
            found = self.library.describe(ids[:1])
            if not found:
                return None
            title, mark = found[0]["album"], ALBUM
        else:
            try:
                row = self.library.row(item)
            except Problem:
                return None
            ids, title, mark = [row["id"]], row["title"], str(row["added"])
        songs = [song for song in self.library.describe(ids) if not song["away"]]
        if kind == SONG and not songs:
            raise Problem("The drive with this song is not connected at the moment.", status=409)
        return SharedItem(
            title, mark, detail="" if kind == SONG else many(len(songs), "{n} song", "{n} songs"), files=[self._file(song) for song in songs[:MAX_LISTED]],
            more=max(0, len(songs) - MAX_LISTED),
        )  # fmt: skip

    def _file(self, song: dict[str, object]) -> SharedFile:
        row = self.library.row(song["id"])
        name = f"{song['artist']} – {song['title']}" if song["artist"] else str(song["title"])
        return SharedFile(str(song["id"]), f"{name}{Path(row['relative']).suffix}", "audio", row["size"], small=bool(song["cover"]))  # fmt: skip

    def shared_file(self, kind: str, item: str, file_id: str, *, small: bool) -> OfferedFile | None:
        if small:
            return OfferedFile(self.library.picture(file_id, large=False), "small.webp")
        path, _, _ = self.library.locate(file_id)
        return OfferedFile(path, path.name)

    def page_of_file(self, folder: Path, file: Path) -> str:
        number = self.library.number_of(folder, file)
        return f"song/{number}" if number else ""

    # --- Copies ---

    def pack_shared(self, job: Job, kind: str, item: str) -> Parcel:
        """Only songs that are there go along. The other person gets their files, too."""
        songs, files = [], {}
        for song in self.library.describe(self.playlists.songs(_number(item))):
            if song["away"]:
                continue
            path, _, _ = self.library.locate(song["id"])
            job.check(path.stat().st_size)
            name = str(song["id"])
            files[name] = Path(shutil.copyfile(path, job.folder / f"{name}{path.suffix}"))
            songs.append({"file": name, "name": path.name, "artist": song["artist"], "title": song["title"], "seconds": song["seconds"]})  # fmt: skip
        return Parcel({"name": self.playlists.row(_number(item))["name"], "songs": songs}, files)

    def unpack_shared(self, job: Job, parcel: Parcel) -> str:
        """Songs that this person has already are not saved again."""
        known = self.library.known()
        ids: list[int | None] = []
        missing: list[tuple[int, str, Path]] = []
        for song in parcel.data["songs"]:
            same = known.get(plain(f"{song['artist']}\n{song['title']}"), [])
            have = next((number for number, seconds in same if abs(seconds - song["seconds"]) < 2), None)
            if have is None:
                missing.append((len(ids), song["name"], parcel.files[song["file"]]))
            ids.append(have)
        if missing:
            root = next(iter(self.context.folders_to_fill("folders")), None)
            if root is None:
                raise Problem(NO_FOLDER)
            if not has_room(root, sum(path.stat().st_size for _, _, path in missing)):
                raise Problem("The computer with Veil does not have enough free disk space.", status=507)
            folder = root / safe_name(parcel.data["name"], "Playlist")
            folder.mkdir(exist_ok=True)
            for position, name, path in missing:
                job.check()
                saved = folder / copy_free(folder, name, path)
                self.files_added(root, [saved])
                ids[position] = self.library.number_of(root, saved)
        self.context.tell_pages()
        playlist = self.playlists.save(0, parcel.data["name"])
        self.playlists.add(playlist, [number for number in ids if number])
        return f"playlists/{playlist}"


def copy_free(folder: Path, name: str, source: Path) -> str:
    """Copy a file under a name that is free, and return this name."""

    def pour(file: IO[bytes]) -> None:
        with source.open("rb") as whole:
            shutil.copyfileobj(whole, file, 1024 * 1024)

    return save_free(folder, safe_name(name, "song"), pour)
