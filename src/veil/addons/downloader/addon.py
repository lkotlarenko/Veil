# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Saves videos and sound from web pages, once the user has switched it on."""

from __future__ import annotations

import shutil
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from veil.addons.downloader.about import TOPIC
from veil.addons.downloader.choice import Choice, Presets
from veil.addons.downloader.fetch import MAX_BYTES, MAX_ITEMS, Fetcher, Wish, check_address, text
from veil.addons.downloader.history import History
from veil.addons.downloader.names import read_facts, tags_of
from veil.addons.downloader.packing import plan, prepare
from veil.addons.downloader.saved import NOT_THERE, Saved
from veil.addons.downloader.subtitles import Subtitles
from veil.addons.downloader.tools import DownloaderTools
from veil.core.captions.making import Making
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.i18n import many, t
from veil.core.inputs import FilePage, OfferedFile
from veil.core.job import Job, JobHandler
from veil.core.media.ffmpeg import FFmpeg
from veil.core.media.pictures import picture_workers
from veil.core.media.work import Delivery, attempt, conclude, new_row
from veil.core.notifications.notes import Note
from veil.core.routes import Call, FileReply, Reply, Route
from veil.core.sounds import SoundPlace
from veil.core.zipping import safe_name
from veil.security.files import private_folder
from veil.security.outbound import page_address

INSIDE = "Downloads"
MAX_REQUEST = 1_000_000  # A whole list with its addresses.
MAX_NUMBER = 100_000
NEEDED = ("deno", "ffmpeg", "ffprobe")  # Besides yt-dlp. Everything else is only for subtitles.


@dataclass
class _Target:
    """Where the files of one job go."""

    keeper: str = ""
    place: SoundPlace | None = None  # In a library of songs.
    square: bool = True
    album: str = ""
    by: str = ""

    @classmethod
    def of(cls, params: Mapping[str, Any]) -> _Target:
        place = SoundPlace.read(params["library"]) if params.get("library") else None
        return cls(
            params["keeper"], place, params.get("square", True), params.get("album", ""), params.get("by", "")
        )


class DownloaderAddon(DownloaderTools):
    def __init__(self, context: AddonContext) -> None:
        super().__init__(context)
        self.ffmpeg = FFmpeg(context)
        self.fetcher = Fetcher(context)
        self.presets = Presets(context.database)
        self.saved = Saved(context, INSIDE)
        self.history = History(context.database, self.saved.is_there)
        self._pictures = picture_workers(1)

    def close(self) -> None:
        self._pictures.close()

    @property
    def routes(self) -> Sequence[Route]:
        return (
            Route("GET", "state", self.state),
            Route(
                "GET",
                "subtitles/options",
                lambda call: self.context.captions.subtitle_options(self.context.transcriber),
            ),
            Route("POST", "look", self.look),
            Route("POST", "start", self.start, max_body=MAX_REQUEST),
            Route("POST", "keep", self.keep),
            Route("POST", "give", self.give),
            Route("GET", "history", self.show_history),
            Route("POST", "history/again", self.load_again),
            Route("POST", "history/remove", self.forget),
            Route("GET", "saved/{id}", self.file),
            Route("POST", "preset", self.save_preset),
            Route("POST", "preset/remove", self.remove_preset),
        )

    @property
    def job_handlers(self) -> Mapping[str, JobHandler]:
        return {
            "look": JobHandler(run=self._look, parallel=2, timeout=180.0, keep=3600.0),
            # The parts and the finished file exist at the same time.
            "load": JobHandler(run=self._load, parallel=2, timeout=8 * 3600.0, max_bytes=2 * MAX_BYTES),
            "list": JobHandler(run=self._load, parallel=1, timeout=48 * 3600.0, max_bytes=4 * MAX_BYTES),
        }

    # --- What the page asks ---

    def state(self, call: Call) -> Reply:
        return {
            "presets": self.presets.all(), "keepers": self.context.inputs.keepers(),
            "libraries": self.context.sounds.libraries(),
        }  # fmt: skip

    # --- For addons with a library of songs ---

    def sound_loader(self) -> dict[str, Any]:
        programs = all(self.context.find_binary(name) for name in NEEDED) and bool(self._has_library())
        return {"ready": self.context.settings.get("enabled") is True and programs}

    def _has_library(self) -> bool:
        try:
            return bool(self.context.program_files("yt-dlp"))
        except Problem:
            return False

    def look_for_sounds(self, url: str) -> dict[str, Any]:
        url = self._checked(url)
        return self._submit("look", {"url": url}, t("Looking at {name}", name=page_address(url).name))

    def load_sounds(self, order: Mapping[str, Any]) -> dict[str, Any]:
        return self.order({**order, "cover": True, "chapters": False})

    def _checked(self, value: object) -> str:
        if self.context.settings.get("enabled") is not True:
            raise Problem("The Media Downloader is switched off.", status=403)
        return check_address(self.context, value)

    def look(self, call: Call) -> Reply:
        url = self._checked(call.data.get("url"))
        return {
            "job": self._submit("look", {"url": url}, t("Looking at {name}", name=page_address(url).name))
        }

    def start(self, call: Call) -> Reply:
        """Save one video, or some of a list."""
        return {"job": self.order(call.data)}

    def order(self, data: Mapping[str, Any]) -> dict[str, Any]:
        url, choice = self._checked(data.get("url")), Choice.read(data)
        folder, keeper = text(data.get("folder"), 64), text(data.get("keeper"), 40)
        if folder:
            self.context.shared.find(folder)
        if keeper and keeper not in {one["id"] for one in self.context.inputs.keepers()}:
            raise Problem("Choose where the file should go.")
        place = SoundPlace.read(data["library"]) if data.get("library") else None
        if place:
            if not choice.sound:
                raise Problem("Choose sound to put it into a library.")
            self.context.sounds.check(place)
            keeper = place.library
        title = text(data.get("title")) or page_address(url).name
        items = self._items(data.get("items"), url, title)
        params = {"items": items, "choice": choice.public(), "folder": "" if keeper else folder, "keeper": keeper,
                  "numbered": data.get("numbered") is True, "subtitles": self._subtitles(data, choice),
                  "library": place.public() if place else None, "square": data.get("square") is not False,
                  "album": title if data.get("album") is True else "", "by": text(data.get("by"), 100)}  # fmt: skip
        if len(items) == 1:
            return self._submit("load", params, t("Saving “{title}”", title=items[0]["title"]))
        title = t("Saving {what} of “{title}”", what=many(len(items), "{n} video", "{n} videos"), title=title)
        return self._submit("list", params, title, len(items))

    def _subtitles(self, data: Mapping[str, Any], choice: Choice) -> dict[str, Any] | None:
        """Check with what Veil shall write subtitles for each video, if somebody wants that. Those of the website stay, too."""
        wanted = data.get("subtitles")
        if wanted is None or choice.sound:
            return None
        if not isinstance(wanted, dict) or wanted.get("source"):
            raise Problem("Choose how Veil makes the subtitles.")
        return asdict(Making(self.context).wish(wanted))

    def _items(self, chosen: object, page: str, title: str) -> list[dict[str, Any]]:
        """Check what was chosen from a list. Every video has its own address, or its number on the page."""
        if chosen is None:
            return [{"url": page, "number": 0, "title": title}]
        if not isinstance(chosen, list) or not 0 < len(chosen) <= MAX_ITEMS:
            raise Problem(t("Choose between 1 and {most} videos.", most=MAX_ITEMS))
        items, known = [], {page}
        for item in chosen:
            number = item.get("number") if isinstance(item, dict) else None
            if not isinstance(number, int) or isinstance(number, bool) or not 1 <= number <= MAX_NUMBER:
                raise Problem("Choose what to save.")
            url = item.get("url") or page
            if url not in known:  # Looking up the same server two hundred times would take long.
                url = check_address(self.context, url)
                known.add(url)
            items.append({"url": url, "number": number, "title": text(item.get("title")) or title})
        return items

    def _submit(self, kind: str, params: dict[str, Any], title: str, total: int = 0) -> dict[str, Any]:
        for name in NEEDED:
            if self.context.find_binary(name) is None:
                raise Problem("Set up the helper programs first.")
        self.context.program_files("yt-dlp")
        return self.context.submit(kind, params, title=title, total=total).snapshot()

    def keep(self, call: Call) -> Reply:
        """Put a finished file that waits as a download into another addon."""
        return {"name": self.context.keep_result(call.text("job", 64), call.text("keeper", 40))}

    def give(self, call: Call) -> Reply:
        """The same for a file that was saved in a folder."""
        return {"name": self.saved.give(call.data.get("id"), call.text("keeper", 40))}

    def show_history(self, call: Call) -> Reply:
        return self.history.find(
            call.text("words", 200), call.text("shown", 10), max(0, call.number("from", 0))
        )

    def load_again(self, call: Call) -> Reply:
        """Load something from the history once more, in the same way. Everything is checked anew, as it may be old."""
        order = self.history.order(call.number("id", 0))
        item = order["items"][0]
        item["url"] = self._checked(item["url"])
        if order["folder"]:
            self.context.shared.find(order["folder"])
        if order["keeper"] and order["keeper"] not in {one["id"] for one in self.context.inputs.keepers()}:
            raise Problem("Choose where the file should go.")
        if order["library"]:
            self.context.sounds.check(SoundPlace.read(order["library"]))
        Choice.read(order["choice"])
        return {"job": self._submit("load", order, t("Saving “{title}”", title=item["title"]))}

    def forget(self, call: Call) -> Reply:
        """Forget one download, or all of them. The files stay where they are."""
        if call.data.get("all") is True:
            self.history.clear()
        else:
            self.history.remove(call.number("id", 0))
        return {"any": self.history.any()}

    def file(self, call: Call) -> Reply:
        """Send a saved file only as a download of unknown type, so that no browser opens it as a page of Veil."""
        found = self.saved.locate(call.params["id"])
        if found is None:
            raise Problem(NOT_THERE, status=404)
        return FileReply(found.path, "application/octet-stream", found.name)

    def save_preset(self, call: Call) -> Reply:
        self.presets.save(call.text("name", 200), Choice.read(call.data))
        return self.state(call)

    def remove_preset(self, call: Call) -> Reply:
        self.presets.remove(call.number("id", 0))
        return self.state(call)

    # --- For other addons ---

    def find_files(self, search: str, kinds: Sequence[str], start: int, limit: int) -> FilePage:
        return self.saved.find(search, kinds, start, limit)

    def locate_file(self, item_id: str) -> OfferedFile | None:
        return self.saved.locate(item_id)

    # --- The work ---

    def _look(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        return self.fetcher.look(job, params["url"])

    def _load(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        """Save it, and tell whoever does not wait in front of it."""
        job.told = True  # Not also by Veil itself, as one of the long tasks.
        try:
            result = self._save(job, params)
        except Exception:
            if not job.stopping:
                self.context.notify(Note(TOPIC.id, t("A download failed"), private=job.title, key=job.id))
            raise
        name = result["files"][0]["name"] if len(result["files"]) == 1 else job.title
        self.context.notify(Note(TOPIC.id, t("A download is finished"), private=name, key=job.id))
        return result

    def _save(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        items, choice = params["items"], Choice.read(params["choice"])
        delivery = Delivery.open(self.context, job, params["folder"], INSIDE)
        digits = max(2, len(str(max(item["number"] for item in items))))
        rows = []
        subtitles = Subtitles(self.context, params.get("subtitles"))
        target = _Target.of(params)
        for done, item in enumerate(items):
            several = len(items) > 1
            if several:
                job.progress(done=done, current=item["title"])
            front = f"{item['number']:0{digits}} " if several and params["numbered"] else ""
            tell: Callable[[float], None] = lambda part: job.progress(part=part)  # noqa: E731
            if not several:
                try:
                    row = self._save_one(job, item, choice, delivery, target, front, tell, subtitles)
                except Problem as exc:
                    if not job.stopping:
                        self._remember(delivery, params, item, {"state": "failed", "note": str(exc)})
                    raise
                rows.append(row)
                self._remember(delivery, params, item, row)
                break
            row = {**new_row(item["title"]), "id": None}
            rows.append(row)
            with attempt(job, row):
                row |= self._save_one(job, item, choice, delivery, target, front, tell, subtitles)
            self._clear(job)
            self._remember(delivery, params, item, row)
        result = conclude(delivery, rows, INSIDE)
        keepers = {one["id"]: one["name"] for one in self.context.inputs.keepers()}
        found = {**result, "keeper": keepers.get(params["keeper"], "")}
        if target.place:
            found |= {"library": target.place.library, "playlist": target.place.playlist}
        return found

    def _remember(self, delivery: Delivery, params: Mapping[str, Any], item: Mapping[str, Any], row: Mapping[str, Any]) -> None:  # fmt: skip
        """Put one video into the history, unless the person does not want one."""
        if self.context.settings.get("history") is not True:
            return
        keepers = {one["id"]: one["name"] for one in self.context.inputs.keepers()}
        folder = delivery.folder.name if delivery.folder else ""
        order = {**params, "items": [dict(item)], "numbered": False}
        self.history.add(order, row, keepers.get(params["keeper"], "") or folder)

    @staticmethod
    def _clear(job: Job) -> None:
        """Delete what came from the website for one video."""
        for path in job.folder.iterdir():
            if path.is_file() and path.name.startswith(("part", "words", "cover")):
                path.unlink(missing_ok=True)

    def _save_one(self, job: Job, item: dict[str, Any], choice: Choice, delivery: Delivery, target: _Target,
                  front: str, tell: Callable[[float], None], subtitles: Subtitles) -> dict[str, Any]:  # fmt: skip
        wish = Wish(
            item["url"], item["number"], choice.height, bool(choice.sound), choice.words, choice.cover
        )
        loaded = self.fetcher.load(
            job, wish, lambda expected: delivery.check_room(expected * 2), lambda part: tell(part * 0.9)
        )
        job.progress(current=t("Almost done") if not job.total else None, part=0.9)
        infos = [self.ffmpeg.look_at(path, job) for path in loaded.parts]
        work = private_folder(job.folder / "work")
        facts = None
        if target.place:
            track = item["number"] if target.album else 0
            facts = read_facts(loaded.details, loaded.title, album=target.album, by=target.by, track=track)
        names = tags_of(facts) if facts else None
        extras = prepare(job, self._pictures, work, loaded, choice, names, target.square)
        ending, options = plan(choice, infos, extras)
        result = work / f"result.{ending}"
        duration = max(info.duration for info in infos)
        self.ffmpeg.write(
            job, loaded.parts, result, options, duration=duration, tell=lambda part: tell(0.9 + part * 0.1),
            subtitles=bool(extras.words), own=extras.own,
        )  # fmt: skip
        self.ffmpeg.check_result(job, result, duration)
        job.forget_bytes(sum(path.stat().st_size for path in loaded.parts))
        self._clear(job)
        size = result.stat().st_size
        note = subtitles.make(job, result)
        row = {"state": "done", "before": 0, "after": size, "note": note}
        if target.place and facts:
            kept = self.context.sounds.keep(result, facts, target.place)
            target.place = kept.place  # A new playlist is only made once.
            job.forget_bytes(size)
            shutil.rmtree(work, ignore_errors=True)
            said = t("This song was there already.") if kept.known else note
            return {**row, "name": kept.name, "note": said, "id": None, "song": kept.item}
        name, number = self._deliver(result, f"{front}{loaded.title}.{ending}", delivery, target.keeper)
        shutil.rmtree(work, ignore_errors=True)
        return {**row, "name": name, "id": number}

    def _deliver(self, made: Path, name: str, delivery: Delivery, keeper: str) -> tuple[str, int | None]:
        """Put a finished file where the user wants it. Return its name, and its number if it can be found again."""
        size = made.stat().st_size
        if keeper:
            name = self.context.inputs.keep(keeper, safe_name(name, "file").lstrip(".- ") or "file", made)
            delivery.job.forget_bytes(size)
            return name, None
        name = delivery.add(made, name)
        return name, self.saved.add(delivery.folder.path, name, size) if delivery.folder else None
