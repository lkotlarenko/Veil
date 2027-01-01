# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What addons by other people can learn from the rest of Veil, and the larger helpers that Veil lends them.

They read dates, numbers and captions, write down speech, read the text in pictures, ask language models and look into chosen
folders. Each of it has a permission of its own. Everything that needs a while only works in a task.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Collection, Mapping
from dataclasses import asdict
from datetime import date, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

from veil.core.amounts import is_number
from veil.core.capabilities import Manifest
from veil.core.community.folders import GuestFolders
from veil.core.community.models import EDGE, GuestModels
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.i18n import N, t
from veil.core.job import Job
from veil.core.media_types import kind_of
from veil.core.transcription import AUTOMATIC

if TYPE_CHECKING:
    from veil.core.community.extras import Extras
    from veil.core.database import Database
    from veil.core.workers import WorkerPool

ONLY_TASKS = N("This only works in a task of the backend.")
MAX_PIECE = 8 * 1024**2
MAX_DAYS = 400
SOONEST, LATEST = 15 * 60.0, 366 * 86400.0  # How long until an addon may do something by itself again.
MEMORY = 1536 * 1024**2
SMALL = 32 * 1024**2

Given = Mapping[str, Any]
Function = Callable[[Given, Collection[str], Job | None], Any]


def _day(given: Given, name: str, usual: date) -> date:
    value = given.get(name)
    if value is None:
        return usual
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError as exc:
        raise Problem("A day looks like 2027-01-31.") from exc


def _in_task(job: Job | None) -> Job:
    if job is None:
        raise Problem(ONLY_TASKS)
    return job


class Reading:
    def __init__(self, addon: str, manifest: Manifest, context: AddonContext, database: Database, extras: Extras,
                 folders: GuestFolders) -> None:  # fmt: skip
        self._addon = addon
        self._manifest = manifest
        self._context = context
        self._extras = extras
        self._folders = folders
        self._pictures: WorkerPool | None = None
        self.models = GuestModels(addon, context, database, self._small_picture)
        self.functions: dict[str, tuple[str, Function]] = {
            "models.chosen": ("language_models", lambda given, files, job: self.models.chosen()),
            "models.ask": ("language_models", self._ask),
            "folders.list": ("folders", lambda given, files, job: folders.list(given)),
            "folders.read": ("folders", self._read_file), "folders.keep": ("folders", self._keep_file),
            "captions.of": ("captions", self._captions),
            "calendar.sources": ("calendar_feeds", lambda given, files, job: self._feeds()),
            "calendar.read": ("calendar_feeds", self._dates),
            "statistics.sources": ("other_measures", lambda given, files, job: context.other_measures.offered()),
            "statistics.read": ("other_measures", self._numbers),
            "speech.options": ("speech", lambda given, files, job: context.transcriber.options()),
            "speech.write": ("speech", self._speech),
            "texts.languages": ("read_text", lambda given, files, job: context.text_reader.languages()),
            "texts.read": ("read_text", self._texts),
            "tools.list": ("agent_tools", lambda given, files, job: [known.contract() | {"source": known.source.name} for known in self.tools().values()]),
            "wake": ("own_times", self._wake),
        }  # fmt: skip

    def close(self) -> None:
        if self._pictures is not None:
            self._pictures.close()

    # --- Files ---

    def _path(self, given: Given, files: Collection[str]) -> Path:
        return self._extras.source(given, files)[0]

    def path_in_folder(self, code: str) -> Path:
        return self._folders.path(code)

    def _read_file(self, given: Given, files: Collection[str], job: Job | None) -> dict[str, Any]:
        from veil.core.community.extras import whole
        from veil.core.community.services import to_text

        path = self._folders.path(given.get("file"))
        start, length = whole(given, "start", 0, 0, 2**53), whole(given, "length", MAX_PIECE, 1, MAX_PIECE)
        try:
            with path.open("rb") as file:
                file.seek(start)
                return {"name": path.name, "kind": kind_of(path.name), "size": path.stat().st_size, "body": to_text(file.read(length))}  # fmt: skip
        except OSError as exc:
            raise Problem("The file no longer exists.", status=404) from exc

    def _keep_file(self, given: Given, files: Collection[str], job: Job | None) -> Any:
        """Copy a file into the library of the addon."""
        path = self._folders.path(given.get("file"))
        if job is None and path.stat().st_size > SMALL:
            raise Problem(ONLY_TASKS)
        return self._extras.add_to_library(path, given.get("name") or path.name, job)

    def _pool(self) -> WorkerPool:
        if self._pictures is None:
            from veil.core.media.pictures import picture_workers

            self._pictures = picture_workers(1, MEMORY)
        return self._pictures

    def _small_picture(self, given: Given, files: Collection[str], job: Job) -> bytes:
        """A plain copy without where and when it was taken."""
        from veil.core.media.pictures import ask_for_picture

        path = self._path(given, files)
        return ask_for_picture(self._pool(), {"do": "still", "path": str(path), "edge": EDGE}, job)

    # --- Language models ---

    def _ask(self, given: Given, files: Collection[str], job: Job | None) -> Any:
        return self.models.ask(given, files, _in_task(job))

    def tools(self) -> dict[str, Any]:
        """What the other addons of Veil offer to models. Never what is about health or money, or belongs to somebody else's addon."""
        box = self._context.tools
        return box.chosen([source.id for source in box.sources() if not (source.private or source.off)])

    # --- What the rest of Veil knows ---

    def _captions(self, given: Given, files: Collection[str], job: Job | None) -> dict[str, Any]:
        path = self._path(given, files)
        captions = self._context.captions
        try:
            found = captions.store.print_of(self._addon, "", path, keep=False)
        except OSError as exc:
            raise Problem("The file no longer exists.", status=404) from exc
        return {
            "descriptions": [{"style": one["style"], "language": one["language"], "text": one["text"]} for one in captions.store.all(found)],
            "subtitles": [one.public() | {"cues": [asdict(cue) for cue in one.cues]} for one in captions.spoken.all(found)],
        }  # fmt: skip

    def _feeds(self) -> list[dict[str, Any]]:
        return [feed for feed in self._context.calendar_feeds.offered() if feed["source"] != self._addon]

    def _span(self, given: Given) -> tuple[date, date]:
        first = _day(given, "first", date.today())
        last = _day(given, "last", first + timedelta(days=30))
        if not 0 <= (last - first).days < MAX_DAYS:
            raise Problem(t("Ask for up to {most} days at once.", most=MAX_DAYS))
        return first, last

    def _dates(self, given: Given, files: Collection[str], job: Job | None) -> dict[str, Any]:
        return self._context.calendar_feeds.read(str(given.get("source")), str(given.get("feed")), *self._span(given))  # fmt: skip

    def _numbers(self, given: Given, files: Collection[str], job: Job | None) -> dict[str, float] | None:
        found = self._context.other_measures.read(str(given.get("source")), str(given.get("measure")), *self._span(given))  # fmt: skip
        return None if found is None else {day.isoformat(): value for day, value in found.items()}

    # --- Helpers ---

    def _speech(self, given: Given, files: Collection[str], job: Job | None) -> dict[str, Any]:
        from veil.core.media.listening import Listening

        working, path = _in_task(job), self._path(given, files)
        found = Listening(self._context).write_down(working, path, str(given.get("model")), str(given.get("language") or AUTOMATIC))  # fmt: skip
        return {"text": found.text, "language": found.language, "cues": [asdict(cue) for cue in found.cues]}

    def _texts(self, given: Given, files: Collection[str], job: Job | None) -> dict[str, Any]:
        working, path, reader = _in_task(job), self._path(given, files), self._context.text_reader
        with reader.open(working, self._pool(), reader.check(given.get("languages"))) as reading:
            found = reading.read(path)
        return {"text": found.text, "width": found.width, "height": found.height}

    def _wake(self, given: Given, files: Collection[str], job: Job | None) -> None:
        """Run the function ``wake`` of the tasks at a certain moment, also if nobody has the addon open."""
        at = given.get("at")
        if at is None:
            self._context.wake_at(None)
            return
        now = time.time()
        if not is_number(at) or not now + SOONEST - 60 <= at <= now + LATEST:
            raise Problem("An addon can wake up in 15 minutes at the earliest, and within a year.")
        self._context.wake_at(float(at))
