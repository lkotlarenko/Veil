# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Saves videos and sound from web pages, once the user has switched it on."""

from __future__ import annotations

import shutil
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any

from veil.addons.downloader.about import TOPIC, AboutDownloader
from veil.addons.downloader.choice import Choice, Presets
from veil.addons.downloader.fetch import MAX_BYTES, MAX_ITEMS, Fetcher, Wish, check_address, text
from veil.addons.downloader.packing import plan, prepare
from veil.addons.downloader.saved import Saved
from veil.addons.downloader.subtitles import Subtitles
from veil.core.captions.making import Making
from veil.core.contract import Addon, AddonContext
from veil.core.errors import Problem
from veil.core.i18n import many, t
from veil.core.inputs import FilePage, OfferedFile
from veil.core.job import Job, JobHandler
from veil.core.media.ffmpeg import FFmpeg
from veil.core.media.pictures import picture_workers
from veil.core.media.work import Delivery, attempt, conclude, new_row
from veil.core.notifications.notes import Note
from veil.core.routes import Call, Reply, Route
from veil.core.zipping import safe_name
from veil.security.files import private_folder
from veil.security.outbound import page_address

INSIDE = "Downloads"
MAX_REQUEST = 1_000_000  # A whole list with its addresses.
MAX_NUMBER = 100_000
NEEDED = ("deno", "ffmpeg", "ffprobe")  # Besides yt-dlp. Everything else is only for subtitles.


class DownloaderAddon(AboutDownloader, Addon):
    def __init__(self, context: AddonContext) -> None:
        super().__init__(context)
        self.ffmpeg = FFmpeg(context)
        self.fetcher = Fetcher(context)
        self.presets = Presets(context.database)
        self.saved = Saved(context, INSIDE)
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
        return {"presets": self.presets.all(), "keepers": self.context.inputs.keepers()}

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
        url, choice = self._checked(call.data.get("url")), Choice.read(call.data)
        folder, keeper = call.text("folder", 64), call.text("keeper", 40)
        if folder:
            self.context.shared.find(folder)
        if keeper and keeper not in {one["id"] for one in self.context.inputs.keepers()}:
            raise Problem("Choose where the file should go.")
        title = call.text("title", 200).strip() or page_address(url).name
        items = self._items(call.data.get("items"), url, title)
        params = {"items": items, "choice": choice.public(), "folder": "" if keeper else folder, "keeper": keeper,
                  "numbered": call.data.get("numbered") is True, "subtitles": self._subtitles(call, choice)}  # fmt: skip
        if len(items) == 1:
            return {"job": self._submit("load", params, t("Saving “{title}”", title=items[0]["title"]))}
        title = t("Saving {what} of “{title}”", what=many(len(items), "{n} video", "{n} videos"), title=title)
        return {"job": self._submit("list", params, title, len(items))}

    def _subtitles(self, call: Call, choice: Choice) -> dict[str, Any] | None:
        """Check with what Veil shall write subtitles for each video, if somebody wants that. Those of the website stay, too."""
        wanted = call.data.get("subtitles")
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
        for done, item in enumerate(items):
            several = len(items) > 1
            if several:
                job.progress(done=done, current=item["title"])
            front = f"{item['number']:0{digits}} " if several and params["numbered"] else ""
            tell: Callable[[float], None] = lambda part: job.progress(part=part)  # noqa: E731
            if not several:
                rows.append(
                    self._save_one(job, item, choice, delivery, params["keeper"], front, tell, subtitles)
                )
                break
            row = {**new_row(item["title"]), "id": None}
            rows.append(row)
            with attempt(job, row):
                row |= self._save_one(job, item, choice, delivery, params["keeper"], front, tell, subtitles)
            self._clear(job)
        result = conclude(delivery, rows, INSIDE)
        keepers = {one["id"]: one["name"] for one in self.context.inputs.keepers()}
        return {**result, "keeper": keepers.get(params["keeper"], "")}

    @staticmethod
    def _clear(job: Job) -> None:
        """Delete what came from the website for one video."""
        for path in job.folder.iterdir():
            if path.is_file() and path.name.startswith(("part", "words", "cover")):
                path.unlink(missing_ok=True)

    def _save_one(self, job: Job, item: dict[str, Any], choice: Choice, delivery: Delivery, keeper: str,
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
        extras = prepare(job, self._pictures, work, loaded, choice)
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
        name, number = self._deliver(result, f"{front}{loaded.title}.{ending}", delivery, keeper)
        shutil.rmtree(work, ignore_errors=True)
        return {"name": name, "state": "done", "before": 0, "after": size, "note": note, "id": number}

    def _deliver(self, made: Path, name: str, delivery: Delivery, keeper: str) -> tuple[str, int | None]:
        """Put a finished file where the user wants it. Return its name, and its number if it can be found again."""
        size = made.stat().st_size
        if keeper:
            name = self.context.inputs.keep(keeper, safe_name(name, "file").lstrip(".- ") or "file", made)
            delivery.job.forget_bytes(size)
            return name, None
        name = delivery.add(made, name)
        return name, self.saved.add(delivery.folder.path, name, size) if delivery.folder else None
