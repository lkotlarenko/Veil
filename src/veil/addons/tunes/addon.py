# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tunes: the user's own music, and podcasts that they follow."""

from __future__ import annotations

import threading
import time
from collections.abc import Mapping, Sequence
from datetime import date
from pathlib import Path
from typing import Any

from veil.addons.tunes.arriving import TakesSongs
from veil.addons.tunes.given import NO_FOLDER, copy_free
from veil.addons.tunes.library import MAX_IDS, SORTS, Choice, Library
from veil.addons.tunes.listening import SPANS, Listening, length_text
from veil.addons.tunes.playlists import MAX_M3U, Playlists
from veil.addons.tunes.podcasts import Podcasts
from veil.addons.tunes.tags import Tags
from veil.addons.tunes.tools import TunesTools
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.figures import Columns, Details, Figures, Media, Number, Part, Point, Ranking, shares
from veil.core.filing import has_room
from veil.core.finding import Found, Query
from veil.core.glances import Glance
from veil.core.i18n import many, number_text, t
from veil.core.inputs import FilePage, OfferedFile
from veil.core.job import UNFINISHED, Job, JobHandler
from veil.core.media_types import AUDIO, kind_of
from veil.core.routes import MAX_LIST_BODY, Call, FileReply, Reply, Route, StreamReply
from veil.core.zipping import safe_name

RESCAN_AFTER = 60.0
SHORT_WAIT = 1.5  # Seconds that a list for other addons waits for new files.
MAX_M3U_BODY = MAX_M3U * 2


TOP_SHOWN = 5  # In each list of the statistics.


class TunesAddon(TakesSongs, TunesTools):
    def __init__(self, context: AddonContext) -> None:
        super().__init__(context)
        self.tags = Tags(context)
        self.library = Library(context.database, lambda: context.folders("folders"), self.tags)
        self.playlists = Playlists(context.database, self.library)
        self.listening = Listening(context.database, self.library)
        self.podcasts = Podcasts(context, self.tags)
        self._scan_lock = threading.Lock()
        self._scan = ""  # The id of the last search for songs.
        self._scanned = -RESCAN_AFTER
        self._awaited = False  # Somebody has just chosen folders, and wants to see what is in them.
        self._looking = ""  # The id of the last search for episodes.
        context.settings.on_change.append(self._folders_changed)

    @property
    def routes(self) -> Sequence[Route]:
        return (
            *self.import_routes,
            Route("GET", "library", self.show_library),
            Route("POST", "scan", lambda call: {"job": self.start_scan()}),
            Route("POST", "take", self.take),
            Route("GET", "songs", self.songs),
            Route("GET", "ids", self.ids),
            Route("POST", "describe", self.describe, MAX_LIST_BODY),
            Route("GET", "albums", self.albums),
            Route("GET", "artists", self.artists),
            Route("GET", "genres", self.genres),
            Route("GET", "places", self.places),
            Route("POST", "love", self.love),
            Route("POST", "heard", self.heard),
            Route("GET", "lyrics/{id}", self.lyrics),
            Route("GET", "song/{id}", lambda call: self.sound(call, download=False)),
            Route("GET", "download/{id}", lambda call: self.sound(call, download=True)),
            Route("GET", "cover/{id}", self.cover),
            Route("GET", "home", self.home),
            Route("GET", "mix", lambda call: {"ids": self.listening.mix(call.text("mix", 200))}),
            Route("GET", "statistics", lambda call: self.listening.statistics(call.text("span", 10) if call.text("span", 10) in SPANS else "month")),
            Route("POST", "forget", self.forget),
            Route("GET", "playlists", lambda call: {"playlists": self.playlists.all()}),
            Route("GET", "playlist/{id}", lambda call: {"playlist": self.playlists.show(self._number(call))}),
            Route("POST", "playlist/save", self.save_playlist),
            Route("POST", "playlist/arrange", self.arrange_playlist, MAX_LIST_BODY),
            Route("POST", "playlist/add", self.add_to_playlist, MAX_LIST_BODY),
            Route("POST", "playlist/delete", self.delete_playlist),
            Route("GET", "export/{id}", self.export_playlist),
            Route("POST", "playlist/import", self.import_playlist, MAX_M3U_BODY),
            Route("GET", "shows", self.shows),
            Route("GET", "show/{id}", lambda call: self.podcasts.page(self._number(call), call.number("from", 0), call.text("only", 10))),
            Route("GET", "show/picture/{id}", lambda call: FileReply(self.podcasts.picture(call.params["id"], large=call.text("size") == "large"), "image/webp", immutable=True)),
            Route("POST", "show/follow", self.follow),
            Route("POST", "episode/find", self.find_episode),
            Route("POST", "show/refresh", lambda call: {"job": self.look_for_episodes()}),
            Route("POST", "show/leave", self.leave_show),
            Route("POST", "show/speed", self.set_speed),
            Route("GET", "episode/{id}", self.episode),
            Route("GET", "episode/sound/{id}", self.podcasts.sound),
            Route("GET", "episode/chapters/{id}", lambda call: {"chapters": self.podcasts.chapters(self._number(call))}),
            Route("POST", "episode/heard", self.heard_episode),
            Route("POST", "episode/mark", self.mark_episode),
            Route("POST", "episode/load", self.load_episode),
            Route("POST", "episode/unload", self.unload_episode),
        )  # fmt: skip

    @property
    def job_handlers(self) -> Mapping[str, JobHandler]:
        return {
            "scan": JobHandler(run=self._run_scan, timeout=6 * 3600.0, keep=1.0),
            "take": JobHandler(run=self._run_take, timeout=3600.0, keep=600.0, needs_space=1),
            "episodes": JobHandler(run=self.podcasts.run_refresh, timeout=1800.0, keep=600.0),
            "episode": JobHandler(run=self.podcasts.run_download, parallel=2, timeout=3 * 3600.0, keep=600.0, needs_space=1),
        }  # fmt: skip

    def close(self) -> None:
        self.tags.close()

    def carry_over(self) -> Any:
        return self.context.settings.get("folders"), self._scanned

    def carry_on(self, kept: Any) -> None:
        if kept[0] == self.context.settings.get("folders"):
            self._scanned = kept[1]

    @staticmethod
    def _number(call: Call) -> int:
        """The number in an address or in what the page sent."""
        value = call.params.get("id", call.data.get("id"))
        if type(value) is int:
            return value
        return int(value) if isinstance(value, str) and value.isascii() and value.isdigit() and len(value) < 16 else 0  # fmt: skip

    # --- Looking for songs ---

    def _folders_changed(self, name: str) -> None:
        if name != "folders":
            return
        self._scanned = -RESCAN_AFTER
        self._awaited = True
        self.library.leave_folders(self.context.settings.get("folders"))
        self.context.tell_pages()

    def start_scan(self, *, background: bool = False) -> dict[str, Any]:
        """Look for new songs. There is only one search at a time."""
        with self._scan_lock:
            running = self.context.job(self._scan)
            if running is not None and running.state in UNFINISHED:
                return running.snapshot() if background else self.context.hurry(running).snapshot()
            if not self.library.folders():
                raise Problem("Choose the folders with your music first.")
            job = self.context.submit("scan", {}, title="Looking for new songs", background=background)
            self._scan = job.id
            return job.snapshot()

    def _scan_if_old(self) -> dict[str, Any] | None:
        if not self.context.settings.get("folders") or time.monotonic() - self._scanned <= RESCAN_AFTER:
            return None
        try:
            return self.start_scan(background=not self._awaited)
        except Problem:
            return None  # The songs that are already known can still be shown.

    def _run_scan(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        before = self.context.settings.get("folders")
        found = self.library.scan(job)
        if self.context.settings.get("folders") == before:
            self._scanned = time.monotonic()
            self._awaited = False
        else:  # The user chose other folders in the meantime.
            self.library.leave_folders(self.context.settings.get("folders"))
        if found["changed"] or found["read"]:
            self.context.tell_pages()
        return found

    def files_added(self, folder: Path, files: Sequence[Path]) -> None:
        if files and self.library.add(folder, files):
            self.context.tell_pages()

    # --- Files for and from other addons ---

    def find_files(self, search: str, kinds: Sequence[str], start: int, limit: int) -> FilePage:
        if "audio" not in kinds:
            return FilePage([], 0)
        if start == 0 and (scan := self._scan_if_old()):
            deadline = time.monotonic() + SHORT_WAIT
            while time.monotonic() < deadline and (job := self.context.job(scan["id"])) and job.state in UNFINISHED:  # fmt: skip
                time.sleep(0.02)
        songs, total, _ = self.library.songs(Choice(search=search, sort="artist"), start, limit)
        items = [
            {"id": str(file.id), "name": file.name, "kind": "audio", "size": file.size, "thumb": f"cover/{file.id}" if file.small else ""}
            for file in map(self._file, songs)
        ]  # fmt: skip
        return FilePage(items, total)

    def locate_file(self, item_id: str) -> OfferedFile | None:
        try:
            path, root, _ = self.library.locate(item_id)
        except Problem:
            return None
        return OfferedFile(path, path.name, root)

    def keep_file(self, name: str, path: Path) -> str:
        """Save a song in the first folder that this person may fill."""
        return self._keep(name, path).name

    def _keep(self, name: str, path: Path) -> Path:
        if kind_of(name) != "audio":
            raise Problem(t("{name} does not take files of this kind.", name=self.name))
        folder = next(iter(self.context.folders_to_fill("folders")), None)
        if folder is None:
            raise Problem(NO_FOLDER)
        if not has_room(folder, path.stat().st_size):
            raise Problem("The computer with Veil does not have enough free disk space.", status=507)
        saved = copy_free(folder, name, path)
        self.files_added(folder, [folder / saved])
        return folder / saved

    def take(self, call: Call) -> Reply:
        """Copy songs of other addons into the own folder."""
        files = self.context.inputs.open_all(call.data.get("files"), ("audio",))
        if not self.context.folders_to_fill("folders"):
            raise Problem(NO_FOLDER)
        title = (
            t("Add “{name}”", name=files[0].name[:100])
            if len(files) == 1
            else many(len(files), "Add one song", "Add {n} songs")
        )
        params = {"refs": [[file.ref, file.name] for file in files]}
        return {"job": self.context.submit("take", params, title=title, total=len(files)).snapshot()}

    def _run_take(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        songs = []
        for ref, name in params["refs"]:
            job.check()
            saved = self._keep(name, self.context.inputs.open(ref).path)
            songs.append(self.library.number_of(saved.parent, saved))
            job.progress(done=len(songs))
        return {
            "text": many(len(songs), "One song was added.", "{n} songs were added."),
            "songs": [song for song in songs if song],
        }

    # --- The library ---

    def show_library(self, call: Call) -> Reply:
        """What every page of Tunes needs first."""
        count, size, seconds = self.library.size()
        return {
            "chosen": bool(self.context.settings.get("folders")), "available": bool(self.library.folders()), "scan": self._scan_if_old(),
            "fill": bool(self.context.folders_to_fill("folders")), "songs": count, "size": size, "seconds": seconds,
        }  # fmt: skip

    @staticmethod
    def _choice(call: Call) -> Choice:
        sort = call.text("sort", 20)
        return Choice(call.text("view", 10) or "all", call.text("of", 2000), call.text("search", 200), sort if sort in SORTS else "title")  # fmt: skip

    def songs(self, call: Call) -> Reply:
        choice = self._choice(call)
        songs, total, seconds = self.library.songs(choice, call.number("from", 0), call.number("limit", 100))
        reply: dict[str, Any] = {"songs": songs, "total": total, "seconds": seconds}
        if choice.view == "place":
            reply["name"] = self.library.place_name(choice.of)
        return reply

    def ids(self, call: Call) -> Reply:
        """All songs of a list, to play or to add them. Only their numbers, because there may be many."""
        return {"ids": self.library.ids(self._choice(call))}

    def describe(self, call: Call) -> Reply:
        ids = call.data.get("ids")
        if not isinstance(ids, list) or len(ids) > MAX_IDS or not all(type(song) is int and 0 < song < 10**15 for song in ids):  # fmt: skip
            raise Problem(t("Choose up to {most} songs.", most=number_text(MAX_IDS)))
        return {"songs": self.library.describe(ids)}

    def albums(self, call: Call) -> Reply:
        albums, total = self.library.albums(call.text("search", 200), call.text("sort", 20), call.text("artist", 40), call.number("from", 0))  # fmt: skip
        return {"items": albums, "total": total}

    def artists(self, call: Call) -> Reply:
        artists, total = self.library.artists(call.text("search", 200), call.number("from", 0))
        return {"items": artists, "total": total}

    def genres(self, call: Call) -> Reply:
        genres, total = self.library.genres(call.text("search", 200), call.number("from", 0))
        return {"items": genres, "total": total}

    def places(self, call: Call) -> Reply:
        inside = call.text("inside", 2000)
        return {
            "items": self.library.places(inside),
            "name": self.library.place_name(inside) if inside else "",
        }

    def love(self, call: Call) -> Reply:
        self.library.love(call.data.get("id"), call.data.get("loved") is True)
        self.context.tell_pages()
        return {}

    def heard(self, call: Call) -> Reply:
        self.listening.heard(call.data.get("id"), self._seconds(call, "seconds"))
        return {}

    @staticmethod
    def _seconds(call: Call, name: str) -> float:
        value = call.data.get(name, 0)
        return float(value) if type(value) in {int, float} and 0 <= value < 10**7 else 0.0

    def lyrics(self, call: Call) -> Reply:
        _, root, row = self.library.locate(call.params["id"])
        lines, text = self.tags.lyrics(root, row["relative"])
        return {"lines": lines, "text": text}

    def sound(self, call: Call, *, download: bool) -> Reply:
        path, _, _ = self.library.locate(call.params["id"])
        return FileReply(path, AUDIO[path.suffix.lower()], path.name if download else "")

    def cover(self, call: Call) -> Reply:
        return FileReply(self.library.picture(call.params["id"], large=call.text("size", 10) == "large"), "image/webp", immutable=True)  # fmt: skip

    # --- Listening ---

    def home(self, call: Call) -> Reply:
        albums = self.library.albums(sort="newest")[0][:12]
        return {
            "mixes": self.listening.mixes(), "lately": self.listening.lately(), "episodes": self.podcasts.going_on(),
            "newest": albums, "streak": self.listening.streak(),
            "songs": [] if albums else self.library.songs(Choice(sort="newest"), 0, 12)[0],  # Single songs belong to no album.
        }  # fmt: skip

    def forget(self, call: Call) -> Reply:
        self.listening.forget()
        self.context.tell_pages()
        return {}

    # --- Playlists ---

    def save_playlist(self, call: Call) -> Reply:
        number = self.playlists.save(self._number(call), call.text("name"))
        songs = call.data.get("songs")
        if songs:
            self.playlists.add(number, songs)
        self.context.tell_pages()
        return {"id": number}

    def arrange_playlist(self, call: Call) -> Reply:
        version = self.playlists.arrange(
            self._number(call), call.data.get("songs"), call.number("version", 0)
        )
        self.context.tell_pages()
        return {"version": version}

    def add_to_playlist(self, call: Call) -> Reply:
        added = self.playlists.add(self._number(call), call.data.get("songs"))
        self.context.tell_pages()
        return {"added": added}

    def delete_playlist(self, call: Call) -> Reply:
        self.playlists.delete(self._number(call))
        self.context.tell_pages()
        return {}

    def export_playlist(self, call: Call) -> Reply:
        name, data = self.playlists.export(self._number(call))
        rest = memoryview(data)

        def read(count: int) -> bytes:
            nonlocal rest
            part, rest = rest[:count], rest[count:]
            return bytes(part)

        return StreamReply(200, "audio/x-mpegurl", read, lambda: None, lambda: None, length=len(data), download_name=f"{safe_name(name, 'Playlist')}.m3u8")  # fmt: skip

    def import_playlist(self, call: Call) -> Reply:
        found = self.playlists.bring_in(call.text("name", 200), call.text("text", MAX_M3U))
        self.context.tell_pages()
        return found

    # --- Podcasts ---

    def shows(self, call: Call) -> Reply:
        """The podcasts of this person. New episodes are only looked for if they want that."""
        wanted = self.context.settings.get("look_for_episodes") and self.podcasts.is_old()
        return {
            "shows": self.podcasts.all(), "going": self.podcasts.going_on(), "newest": self.podcasts.newest(),
            "job": self.look_for_episodes(background=True) if wanted else None,
        }  # fmt: skip

    def look_for_episodes(self, *, background: bool = False) -> dict[str, Any]:
        with self._scan_lock:
            running = self.context.job(self._looking)
            if running is not None and running.state in UNFINISHED:
                return running.snapshot() if background else self.context.hurry(running).snapshot()
            job = self.context.submit("episodes", {}, title="Looking for new episodes", background=background)
            self._looking = job.id
            return job.snapshot()

    def find_episode(self, call: Call) -> Reply:
        return self.podcasts.episode_at(call.text("feed", 2000), call.text("sound", 2000))

    def follow(self, call: Call) -> Reply:
        return {"id": self.podcasts.follow(call.text("address", 2000))}

    def leave_show(self, call: Call) -> Reply:
        self.podcasts.leave(self._number(call))
        return {}

    def set_speed(self, call: Call) -> Reply:
        self.podcasts.set_speed(self._number(call), self._seconds(call, "speed"))
        return {}

    def episode(self, call: Call) -> Reply:
        return {"episode": self.podcasts.show_episode(self._number(call))}

    def heard_episode(self, call: Call) -> Reply:
        self.podcasts.note(self._number(call), self._seconds(call, "position"), self._seconds(call, "seconds"), self._seconds(call, "length"), self.listening.today())  # fmt: skip
        return {}

    def mark_episode(self, call: Call) -> Reply:
        self.podcasts.mark(self._number(call), call.data.get("done") is True)
        self.context.tell_pages()
        return {}

    def load_episode(self, call: Call) -> Reply:
        row = self.podcasts.episode(self._number(call))
        return {"job": self.context.submit("episode", {"episode": row["id"]}, title=row["title"]).snapshot()}

    def unload_episode(self, call: Call) -> Reply:
        self.podcasts.unload(self._number(call))
        self.context.tell_pages()
        return {}

    # --- For the homepage, the search and the statistics ---

    def find_items(self, query: Query) -> Sequence[Found]:
        room = max(2, query.limit // 4)
        artists = [Found(one["name"], f"artist/{one['id']}", t("Artist"), "mic-vocal") for one in self.library.artists(query.text)[0]
                   if query.fits(one["name"])]  # fmt: skip
        albums = [Found(one["name"], f"album/{one['id']}", t("Album by {artist}", artist=one["artist"]) if one["artist"] else t("Album"), "disc-3")
                  for one in self.library.albums(query.text)[0] if query.fits(one["name"], one["artist"])]  # fmt: skip
        lists = [Found(one["name"], f"playlists/{one['id']}", t("Playlist"), "list-music") for one in self.playlists.all() if query.fits(one["name"])]  # fmt: skip
        podcasts = self.podcasts.find(query)
        songs = [Found(song["title"], f"song/{song['id']}", song["artist"] or t("Song"), "music")
                 for song in self.library.songs(Choice(search=query.text), 0, query.limit)[0]]  # fmt: skip
        return [*artists[:room], *albums[:room], *lists[:room], *podcasts[:room], *songs]

    def glance(self, widget: str) -> Glance | None:
        if widget == "continue":
            return self._going_on()
        found = self.listening.statistics("week")
        if not found["seconds"]:
            return None
        streak = many(found["streak"], "One day in a row", "{n}-day streak") if found["streak"] else ""
        return Glance(length_text(found["seconds"]), streak or t("in the last 7 days"), "statistics")

    def _going_on(self) -> Glance | None:
        """The episode that somebody began, or the song that they heard last, whatever was later."""
        episode, heard = self.podcasts.last_begun()
        song, played = self.listening.last_song()
        if episode and heard >= played:
            left = max(0.0, episode["seconds"] - episode["position"])
            text = t("{show} · {time} left", show=episode["show_title"], time=length_text(left)) if left else episode["show_title"]  # fmt: skip
            part = episode["position"] / episode["seconds"] if episode["seconds"] else None
            return Glance(episode["title"], text, f"episode/{episode['id']}", part, picture=f"show/picture/{episode['show']}" if episode["picture"] else "")  # fmt: skip
        if song is None:
            return None
        return Glance(song["title"], song["artist"], f"song/{song['id']}", picture=f"cover/{song['id']}?v={song['version']}" if song["cover"] else "")  # fmt: skip

    def measured(self, measure: str, first: date, last: date) -> Mapping[date, float]:
        return self.listening.daily(measure, first.isoformat(), last.isoformat())

    def insight(self, first: date, last: date) -> Details:
        listening, days = self.listening, (first.isoformat(), last.isoformat())

        def top(key: str, label: str) -> list[Part]:
            rows = listening.top(key, label, *days, TOP_SHOWN)
            return shares([(row["name"], row["seconds"], length_text(row["seconds"])) for row in rows])

        return Details(
            (Number(t("Different songs"), number_text(listening.different(*days))), Number(t("Streak in days"), number_text(listening.streak()))),
            (Ranking(t("Top genres"), top("s.genre", "s.genre")), Ranking(t("Top artists"), top("s.artist_id", "s.lead"))),
        )  # fmt: skip

    def figures(self) -> Figures | None:
        found = self.listening.statistics("month")
        library = found["library"]
        if not found["seconds"] and not library["songs"]:
            return None
        numbers = [
            Number(t("Listened in 30 days"), length_text(found["seconds"])), Number(t("Songs played"), number_text(found["plays"])),
            Number(t("Streak in days"), number_text(found["streak"])),
        ]  # fmt: skip
        points = [Point(one["name"], round(one["seconds"] / 60)) for one in found["columns"]]
        return Figures(
            numbers=numbers if found["seconds"] else [], columns=Columns(t("Minutes of listening each day"), points) if found["seconds"] else None,
            media=Media(library["songs"], library["size"]),
        )  # fmt: skip
