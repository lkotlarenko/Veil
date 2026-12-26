# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The gallery addon: the user's own pictures and videos."""

from __future__ import annotations

import secrets
import threading
import time
from array import array
from collections import OrderedDict
from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import quote

from veil.addons.gallery.changes import Changes
from veil.addons.gallery.choice import SHOWN, Choice
from veil.addons.gallery.desk import Desk
from veil.addons.gallery.explorer import TOP, Explorer
from veil.addons.gallery.given import SharedMedia
from veil.addons.gallery.index import MediaIndex
from veil.addons.gallery.library import Library
from veil.addons.gallery.links import Links
from veil.addons.gallery.marks import Marks, check_ids, check_tags
from veil.addons.gallery.motion import Motion
from veil.addons.gallery.places import MOVING
from veil.addons.gallery.previews import TILE, Previews
from veil.addons.gallery.tables import WEB
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.figures import Details, Figures, Media, Number
from veil.core.finding import Found, Query, best_first
from veil.core.i18n import number_text, t
from veil.core.inputs import FilePage, OfferedFile
from veil.core.job import UNFINISHED, Job, JobHandler
from veil.core.measures import by_day
from veil.core.media.ffmpeg import FFmpeg
from veil.core.media_types import KINDS
from veil.core.routes import MAX_LIST_BODY, Call, FileReply, Reply, Route
from veil.core.zipping import MAX_ITEMS, ZipExport, safe_name, unique, zip_name
from veil.security.paths import is_safe_relative

MAX_LISTS = 3
MAX_PAGE = 200
RESCAN_AFTER = 60.0
FRAME_AT = 3.0  # Seconds. The very first picture of a film is often black.
SHORT_WAIT = 1.5  # Seconds that a list for other addons waits for new files.


class GalleryLists:
    """The newest results of one browser: only numbers, so that long lists stay small."""

    def __init__(self) -> None:
        self._lists: OrderedDict[str, array[int]] = OrderedDict()
        self._lock = threading.Lock()

    def add(self, ids: array[int]) -> str:
        name = secrets.token_hex(8)
        with self._lock:
            self._lists[name] = ids
            while len(self._lists) > MAX_LISTS:
                self._lists.popitem(last=False)
        return name

    def part(self, name: str, start: int, count: int) -> list[int]:
        with self._lock:
            ids = self._lists.get(name)
        if ids is None:
            raise Problem("This list is out of date.", status=409, code="list_gone")
        start = max(0, start)
        return ids[start : start + max(1, min(count, MAX_PAGE))].tolist()


def _moment(value: object) -> int:
    """Return seconds since 1970, or 0 for no limit."""
    return value if type(value) is int and 0 < value < 10**11 else 0


class GalleryAddon(SharedMedia):
    def __init__(self, context: AddonContext) -> None:
        super().__init__(context)
        self._version = 0
        self._version_lock = threading.Lock()
        self.films = FFmpeg(context)
        self.index = MediaIndex(
            context.database,
            lambda: context.folders("folders"),
            lambda: self.films.ready,
            lambda folder: context.rights.may_change(folder),
        )
        self.marks = Marks(context.database)
        self.changes = Changes(context, self.index, self.marks)
        self.links = Links(context, self.index)
        self.previews = Previews(context)
        self.motion = Motion(context, self.index, self.previews, self._list_changed)
        self.library = Library(
            context, self.index, self.marks, self.previews, self.films, self.links, self.motion,
            lambda: len(self.changes.deleted()), self._list_changed,
        )  # fmt: skip
        self.explorer = Explorer(
            context, self.index, lambda: self.films.ready, self._list_changed, self._forget_scan
        )
        self.desk = Desk(context, self.index, self.marks, self.changes, self.links, self._list_changed)
        self._scan_lock = threading.Lock()
        self._scan = ""  # The id of the last search for files.
        self._scanned = -RESCAN_AFTER
        self._awaited = False  # Somebody has just chosen folders, and wants to see what is in them.
        context.settings.on_change.append(self._folders_changed)

    def measured(self, measure: str, first: date, last: date) -> Mapping[date, float]:
        return by_day(self.context.database.read(
            "SELECT day, COUNT(*) AS n FROM (SELECT date(modified, 'unixepoch', 'localtime') AS day FROM gallery_media) WHERE day BETWEEN ? AND ? GROUP BY day",
            first.isoformat(), last.isoformat(),
        ))  # fmt: skip

    def insight(self, first: date, last: date) -> Details:
        """How much there is in all. The names of files and albums stay out of the statistics."""
        found = self.context.database.read(
            "SELECT (SELECT COUNT(*) FROM gallery_media) AS files, (SELECT COUNT(*) FROM gallery_saved) AS saved,"
            " (SELECT COUNT(*) FROM gallery_albums) AS albums, (SELECT COUNT(*) FROM gallery_stars) AS stars"
        )[0]
        names = ((t("Pictures and videos in all"), "files"), (t("Saved"), "saved"), (t("Albums"), "albums"), (t("With stars"), "stars"))  # fmt: skip
        return Details([Number(label, number_text(found[name])) for label, name in names])

    def figures(self) -> Figures | None:
        """Only how much there is in the folders of the user."""
        rows = self.context.database.read(
            "SELECT COUNT(*) AS files, COALESCE(SUM(size), 0) AS size FROM gallery_media"
        )
        return Figures(media=Media(rows[0]["files"], rows[0]["size"]))

    @property
    def routes(self) -> Sequence[Route]:
        return (
            Route("POST", "browse", self.browse),
            Route("GET", "version", lambda call: {"version": self._version}),
            Route("GET", "items", self.items),
            Route("POST", "scan", lambda call: {"job": self.start_scan()}),
            Route("POST", "prepare", self.prepare),
            Route("POST", "saved/change", self.change_saved, MAX_LIST_BODY),
            Route("POST", "saved/import", self.import_saved, MAX_LIST_BODY),
            Route("GET", "media/{id}", lambda call: self.file(call, download=False)),
            Route("GET", "download/{id}", lambda call: self.file(call, download=True)),
            Route("GET", "tile/{id}", lambda call: self.preview(call, tile=True)),
            Route("GET", "view/{id}", lambda call: self.preview(call, tile=False)),
            Route("POST", "export", self.export, MAX_LIST_BODY),
            *self.library.routes,
            *self.motion.routes,
            *self.explorer.routes,
            *self.desk.routes,
        )

    @property
    def job_handlers(self) -> Mapping[str, JobHandler]:
        return {
            "export": JobHandler(run=self._run_export, parallel=2, timeout=2 * 3600.0, resume=True),
            "scan": JobHandler(run=self._run_scan, timeout=3600.0, keep=1.0),
            "prepare": JobHandler(run=self._run_prepare, timeout=12 * 3600.0, keep=600.0),
            "measure": JobHandler(run=self.library.run_measure, timeout=6 * 3600.0, keep=1.0),
            "motion": JobHandler(run=self.motion.run, timeout=6 * 3600.0, keep=1.0),
            "move": JobHandler(run=self.desk.run_move, timeout=12 * 3600.0, keep=3600.0),
            "links": JobHandler(run=self.desk.run_links, timeout=12 * 3600.0, keep=3600.0),
        }

    def new_state(self) -> GalleryLists:
        return GalleryLists()

    def close(self) -> None:
        self.motion.close()
        self.previews.close()

    def carry_over(self) -> Any:
        folders = self.context.settings.get("folders")
        return self._version, folders, self._scanned, self.changes.remembered()

    def carry_on(self, kept: Any) -> None:
        self._version, folders, scanned, undo = kept
        self.changes.remember_again(undo)
        if folders == self.context.settings.get("folders"):
            self._scanned = scanned

    # --- Files for other addons ---

    def find_files(self, search: str, kinds: Sequence[str], start: int, limit: int) -> FilePage:
        if start == 0 and (scan := self._scan_if_old()):
            # Mostly this ends at once. Otherwise the known files are shown.
            deadline = time.monotonic() + SHORT_WAIT
            while (
                time.monotonic() < deadline
                and (job := self.context.job(scan["id"]))
                and job.state in UNFINISHED
            ):
                time.sleep(0.02)
        ids = self.index.find(Choice(search=search, kinds=kinds, web=False))
        items = self.index.describe(ids[start : start + limit])
        return FilePage([item for item in items if item is not None], len(ids))

    def locate_file(self, item_id: str) -> OfferedFile | None:
        found = self.index.locate(item_id)
        return (
            OfferedFile(found[0], found[0].name, self.index.root_of(item_id)) if found is not None else None
        )

    def add_beside(self, item_id: str, ending: str, data: bytes) -> str:
        if self.locate_file(item_id) is None:
            raise Problem("The file no longer exists.", status=404)
        return self.changes.add_beside(int(item_id), ending, data)

    def _list_changed(self) -> None:
        """Pages that stay open compare this number to see whether their list is old."""
        with self._version_lock:
            self._version += 1

    def _forget_scan(self) -> None:
        """The next page that opens looks for new files at once."""
        self._scanned = -RESCAN_AFTER

    def _folders_changed(self, name: str) -> None:
        self._forget_scan()
        self._awaited = True
        self.index.forget_except(self.context.settings.get("folders"))
        self._list_changed()

    def start_scan(self, *, background: bool = False) -> dict[str, Any]:
        """Look for new files. There is only one search at a time."""
        with self._scan_lock:
            running = self.context.job(self._scan)
            if running is not None and running.state in UNFINISHED:
                return running.snapshot() if background else self.context.hurry(running).snapshot()
            if not self.index.folders():
                raise Problem("Choose the folders with your pictures and videos first.")
            job = self.context.submit("scan", {}, title="Looking for new files", background=background)
            self._scan = job.id
            return job.snapshot()

    def _scan_if_old(self) -> dict[str, Any] | None:
        """Look for new files if the last search was a while ago."""
        if not self.context.settings.get("folders") or time.monotonic() - self._scanned <= RESCAN_AFTER:
            return None
        try:
            return self.start_scan(background=not self._awaited)
        except Problem:
            return None  # The files that are already known can still be shown.

    def files_added(self, folder: Path, files: Sequence[Path]) -> None:
        if files:
            self.index.add(folder, files)
            self._list_changed()

    def _run_scan(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        before = self.context.settings.get("folders")
        self.changes.purge_old()
        result = self.index.scan(job.check, lambda seen: job.progress(done=seen, current=f"{seen:,} files"))
        if self.context.settings.get("folders") == before:
            self._scanned = time.monotonic()
            self._awaited = False
        else:  # The user chose other folders in the meantime.
            self.index.forget_except(self.context.settings.get("folders"))
        if result["changed"] or result["folders"]:
            self._list_changed()
        return result

    # --- Browsing ---

    def find_items(self, query: Query) -> Sequence[Found]:
        """Folders, albums and tags lead to many files, so they come first. But they always leave room for files."""
        albums = [Found(album["name"], f"album/{album['id']}", t("Album"), "images") for album in self.marks.albums()]  # fmt: skip
        tags = [Found(tag["tag"], f"tag/{quote(tag['tag'], safe='')}", t("Tag"), "tag") for tag in self.marks.tags()]  # fmt: skip
        many = [*(item for item in [*albums, *tags] if query.fits(item.title)), *self.explorer.named(query)]
        files = self.explorer.files_named(query)
        room = max(query.limit // 2, query.limit - len(files))
        return [*best_first(many, query)[:room], *best_first(files, query)]

    def browse(self, call: Call) -> Reply:
        """Make a list. The page then asks for the parts that are visible."""
        version = self._version  # Before the list is made, so that no change is missed.
        chosen = bool(self.context.settings.get("folders"))
        scan = self._scan_if_old()
        kind, saved = call.text("kind", 10), call.data.get("saved") is True
        folder, by_folder = call.data.get("folder"), call.text("view", 10) == "folders"
        place = call.number("place", TOP)
        place = self.explorer.resolve(place) if by_folder else place
        inside = ""
        if place != TOP:
            folder, inside = self.explorer.where(place)
        choice = Choice(
            search=call.text("search"), kinds=[kind] if kind in (*KINDS, MOVING) else KINDS if saved else SHOWN,
            sort=call.text("sort", 10), saved=saved,
            folder=folder if type(folder) is int else None, inside=inside, album=max(0, call.number("album", 0)),
            tags=check_tags(call.data.get("tags", [])), stars=max(0, call.number("stars", 0)),
            since=_moment(call.data.get("since")), until=_moment(call.data.get("until")),
            shape=call.text("shape", 10), edge=max(0, call.number("edge", 0)),
        )  # fmt: skip
        # A search in a folder goes through everything inside of it. Otherwise only its own files are shown.
        shallow = by_folder and not choice.is_search
        nothing = shallow and place == TOP
        ids = array("q") if nothing else self.index.find(replace(choice, deep=not shallow))
        folders = self.explorer.inside(place) if shallow else []
        came_from, wanted = call.number("from", TOP), call.number("file", 0)
        return {
            "place": {"id": place, "trail": self.explorer.trail(place), "change": self.explorer.may_change(place)}, "deep": not shallow, "folders": len(folders),
            "at": folders.index(came_from) if came_from in folders else -1, "file": ids.index(wanted) if wanted in ids else -1, "list": call.state.add(ids), "count": len(ids), "scan": scan, "chosen": chosen,
            "available": bool(self.index.folders()), "total": self.index.count(),
            "version": version, "unread": len(self.library.unread()) if choice.needs_sizes else 0,
            "unlooked": len(self.motion.unknown()) if kind == MOVING else 0,
        }  # fmt: skip

    def items(self, call: Call) -> Reply:
        ids = call.state.part(call.text("list", 32), call.number("from", 0), call.number("limit", 100))
        return {"items": self.index.describe(ids)}

    # --- Files ---

    def file(self, call: Call, download: bool) -> Reply:
        found = self.index.locate(call.params["id"])
        if found is None:
            raise Problem("The file no longer exists.", status=404)
        path, _, mime = found
        if mime.startswith("subtitle/"):
            raise Problem("The file cannot be shown.", status=404)
        return FileReply(path, mime, path.name if download else "")

    def preview(self, call: Call, tile: bool) -> Reply:
        """Send a small picture of a picture, a video or a link."""
        if not call.params["id"].isascii() or not call.params["id"].isdigit():
            raise Problem("The file no longer exists.", status=404)
        media_id = int(call.params["id"][:15])
        picture = None if self.index.is_broken(media_id) else self._preview(media_id, tile)
        if picture is None:
            self.index.mark_broken(media_id)
            raise Problem("This picture cannot be shown.", status=404)
        return FileReply(picture, "image/webp", immutable=True)

    def _preview(self, media_id: int, tile: bool) -> Path | None:
        if tile and self.index.place_of(media_id)[0] == WEB:
            address = self.links.address(media_id)
            return self.previews.get_made(address, lambda new: self.links.fetch_picture(str(media_id), new))
        found = self.index.locate(media_id)
        if found is None:
            raise Problem("The file no longer exists.", status=404)
        path, key, mime = found
        if mime.startswith("image/"):
            return self.previews.get(path, key, tile=tile)
        if not tile or not mime.startswith("video/") or not self.films.ready:
            raise Problem("This file has no picture.", status=404)

        def frame(new: Path) -> None:
            length = self.films.look_at(path).duration
            new.write_bytes(self.films.frame(path, min(FRAME_AT, length / 4), 2 * TILE))

        try:
            return self.previews.get_made(key, frame)
        except Problem:
            return None  # A film that FFmpeg cannot read.

    def prepare(self, call: Call) -> Reply:
        """Make all previews now instead of when they are first seen."""
        total = len(list(self.index.pictures()))
        return {"job": self.context.submit("prepare", {}, title="Preparing previews", total=total).snapshot()}

    def _run_prepare(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        for number, media_id in enumerate(self.index.pictures(), start=1):
            job.check()
            found = self.index.locate(media_id)
            if found is not None and self.previews.get(found[0], found[1], tile=True) is None:
                self.index.mark_broken(media_id)
            job.progress(done=number)
        return {}

    # --- Saved files ---

    def change_saved(self, call: Call) -> Reply:
        self.marks.save(check_ids(call.data.get("ids")), call.data.get("saved") is True)
        return {}

    def import_saved(self, call: Call) -> Reply:
        """Take over the names that versions before 0.12.0 kept in the browser. They knew one folder."""
        paths, database = call.data.get("paths"), self.context.database
        folders = list(self.index.folders())
        if not isinstance(paths, list) or not 1 <= len(paths) <= MAX_ITEMS or not folders:
            raise Problem(t("Choose between 1 and {most} files.", most=MAX_ITEMS))
        with database.transaction():
            for path, created in zip(paths, database.next_times("gallery_saved", len(paths)), strict=True):
                if not is_safe_relative(path):
                    raise Problem("One of the files has an invalid name.")
                database.write(
                    "INSERT OR IGNORE INTO gallery_saved VALUES (?, ?, ?)", folders[0], path, created
                )
            self.marks.check_saved()
        return {}

    # --- ZIP export ---

    def export(self, call: Call) -> Reply:
        """Put all saved files into a ZIP."""
        ids = self.index.find(Choice(kinds=KINDS, saved=True, web=False))
        if not ids:
            raise Problem("There are no saved files.")
        marks = ",".join("?" * len(ids))
        rows = self.context.database.read(
            f"SELECT folder, relative FROM gallery_media WHERE id IN ({marks})",  # noqa: S608 - question marks
            *ids,
        )
        used: set[str] = set()
        items = []
        for row in rows:
            names = [safe_name(part, "media") for part in row["relative"].split("/") if part.strip(" .")]
            items.append([unique("/".join(names[:-1]), names[-1], used), row["folder"], row["relative"]])
        params = {"name": zip_name("gallery"), "files": items}
        job = self.context.submit("export", params, title="Saved files of the Gallery", total=len(items))
        return {"job": job.snapshot()}

    def _run_export(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        # Tasks that 0.12.0 or older left waiting only know one folder.
        folders = list(self.index.folders()) or [0]
        files = params.get("files") or [[name, folders[0], relative] for name, relative in params["items"]]
        return ZipExport(job, params["name"]).add_files(
            [
                (name, lambda f=folder, r=relative: self.index.resolve(f, r))
                for name, folder, relative in files
            ]
        )
