# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The part of Veil that stands in for an addon by other people.

The rest of Veil sees a usual addon. Its routes are only for the page of Veil around the frame of the addon
(``shell/guest.js``), which passes on what the addon asks for. Nothing of the addon itself is Python.
"""

from __future__ import annotations

import re
import secrets
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any, ClassVar, cast

from veil.core.calendar_feeds import DatedItem
from veil.core.community.extras import Places
from veil.core.community.packages import Package
from veil.core.community.runner import Crash, Runner
from veil.core.community.services import Services
from veil.core.community.told import SHARED_KIND, Told
from veil.core.contract import Addon, AddonContext
from veil.core.described import Frame, in_every_language
from veil.core.errors import Problem
from veil.core.figures import Figures
from veil.core.finding import Found, Query
from veil.core.glances import Glance
from veil.core.i18n import by_others, language, languages, t
from veil.core.inputs import FilePage, OfferedFile
from veil.core.job import Job, JobHandler
from veil.core.media_types import FILE_KINDS, local_type
from veil.core.routes import Call, FileReply, Receiver, Reply, Route
from veil.core.sharing import Parcel, Shareable, SharedItem

PREFIX = "x-"  # No addon of Veil begins like this, so none can ever have the same id.
MAX_GIVEN = 500
MAX_CALL = 12 * 1024**2
MAX_TASK = 2 * 1024**3
LEAST_TIME, USUAL_TIME, MAX_TIME = 10, 3600, 6 * 3600  # Seconds for a task.
_FUNCTION = re.compile(r"[a-z][a-zA-Z0-9]{0,39}")


class Guest(Addon):
    """Base of the classes that ``make`` creates, one for each installed addon."""

    package: ClassVar[Package]
    runner: ClassVar[Runner]
    places: ClassVar[Places]
    crashed: ClassVar[Callable[[str, bool], None]]

    def __init__(self, context: AddonContext) -> None:
        super().__init__(context)
        manifest = self.package.manifest
        self._told = Told(self.id, manifest, context, self.places.told)
        self._services = Services(self.id, manifest, context, self.places, self.steps, self._told)

    def steps(self) -> list[str]:
        """The files that make the tables of its database."""
        return read_steps(self.package)

    @property
    def routes(self) -> Sequence[Route]:
        found = [Route("POST", "ask", self.ask, MAX_CALL)]
        if self.capabilities.input_files:
            found.append(Route("POST", "give", self.give))
        if self.package.manifest.entry_backend:
            found += [Route("POST", "run", self.run, MAX_CALL), Route("POST", "task", self.start_task, MAX_CALL), Route("POST", "keep", self.keep)]  # fmt: skip
        if self.capabilities.library:
            found += [
                Route("GET", "library/{id}", self.send_file),
                Route("POST", "library", upload=self.receive),
            ]
        return found

    @property
    def job_handlers(self) -> Mapping[str, JobHandler]:
        if not self.package.manifest.entry_backend:
            return {}
        return {"task": JobHandler(run=self._work, max_bytes=MAX_TASK, timeout=MAX_TIME)}

    def new_state(self) -> Any:
        """The files that the user gave to this addon on one device."""
        given: dict[str, dict[str, Any]] = {}
        return given

    # --- For the page ---

    def give(self, call: Call) -> Reply:
        """Only the page of Veil calls this, after the user chose files. The addon cannot."""
        refs = call.data.get("refs")
        files = self.context.inputs.open_all(refs, FILE_KINDS)
        for file in files:
            call.state[file.ref] = file.public()
        while len(call.state) > MAX_GIVEN:
            call.state.pop(next(iter(call.state)))
        return {"files": [call.state[file.ref] for file in files]}

    def send_file(self, call: Call) -> Reply:
        """A file of its library, for the page of Veil around the frame. The frame itself cannot ask for this."""
        found = self.places.library.about(self.id, call.params["id"])
        name = found["name"]
        return FileReply(self.places.library.path(self.id, found["id"]), local_type(name) or "application/octet-stream", name)  # fmt: skip

    def receive(self, call: Call, length: int) -> Receiver:
        if length <= 0:
            raise Problem("This file is empty.")
        return self.places.library.create(self.id, call.text("name", 200), length)

    def ask(self, call: Call) -> Reply:
        given = call.data.get("given")
        if not isinstance(given, dict):
            raise Problem("Veil could not read this request.")
        return {"answer": self._services.answer(call.data.get("service"), given, call.state)}

    def run(self, call: Call) -> Reply:
        name, data = self._function(call)
        return {"result": self._run("routes", name, data, list(call.state.values()), None)}

    def start_task(self, call: Call) -> Reply:
        name, data = self._function(call)
        wanted = call.data.get("files") or []
        if not isinstance(wanted, list) or any(not isinstance(ref, str) or ref not in call.state for ref in wanted):  # fmt: skip
            raise Problem("Nobody gave these files to the addon.", status=403)
        title = " ".join(call.text("title", 100).split()) or self.name
        seconds = call.number("seconds", USUAL_TIME)
        if not LEAST_TIME <= seconds <= MAX_TIME:
            raise Problem(
                t("“seconds” is a number from {least_time} to {most}.", least_time=LEAST_TIME, most=MAX_TIME)
            )
        params = {
            "name": name,
            "data": data,
            "files": [call.state[ref] for ref in wanted],
            "seconds": seconds,
        }
        return {"job": self.context.submit("task", params, title=title).snapshot()}

    def keep(self, call: Call) -> Reply:
        """Give the result of a task to another addon, such as the Gallery."""
        return {"name": self.context.keep_result(call.text("job", 64), call.text("keeper", 40))}

    # --- For the program ---

    @staticmethod
    def _function(call: Call) -> tuple[str, Any]:
        name = call.text("name", 60)
        if not _FUNCTION.fullmatch(name):
            raise Problem("The name of a function consists of letters and digits.")
        return name, call.data.get("data")

    def _settings(self) -> dict[str, Any]:
        """The addon learns whether a service was chosen, but not which one."""
        schema, get = self.context.settings.schema, self.context.settings.get
        return {name: bool(get(name)) if schema[name].kind == "service" else get(name) for name in schema}

    def _run(self, group: str, name: str, data: Any, files: list[dict[str, Any]], job: Job | None,
             seconds: float = 0.0) -> Any:  # fmt: skip
        program = self.package.read(self.package.manifest.entry_backend)
        if program is None:
            raise Problem("This addon has no program.")
        question = {
            "group": group, "name": name, "data": data, "files": files,
            "settings": self._settings(), "language": language(),
        }  # fmt: skip
        try:
            result = self.runner.run(self.context, self.name, program, self._services, question, {file["ref"] for file in files}, job, seconds)  # fmt: skip
        except Crash:
            type(self).crashed(self.id, True)
            raise
        type(self).crashed(self.id, False)
        return result

    def _work(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        try:
            result = self._run(
                "tasks", params["name"], params["data"], params["files"], job, params["seconds"]
            )
        finally:
            self.places.library.stop(self.id, job.id)
        job.progress(job.total, job.total)
        return {"answer": result}

    # --- For other addons and the homepage. No program of the addon runs for these. ---

    def find_files(self, search: str, kinds: Sequence[str], start: int, limit: int) -> FilePage:
        wanted = [kind for kind in kinds if kind in self.capabilities.offer_files]
        if not wanted:
            return FilePage([], 0)
        found = self.places.library.find(self.id, search, wanted, start, limit)
        return FilePage([{**file, "thumb": ""} for file in found["files"]], found["total"])

    def locate_file(self, item_id: str) -> OfferedFile | None:
        try:
            found = self.places.library.about(self.id, item_id)
            if found["kind"] not in self.capabilities.offer_files:
                return None
            return OfferedFile(self.places.library.path(self.id, item_id), found["name"])
        except Problem:
            return None

    def keep_file(self, name: str, path: Path) -> str:
        found = self.places.library.add(self.id, name, path)
        self.context.tell_pages({"kept": found["id"]})
        return str(found["name"])

    def glance(self, name: str) -> Glance | None:
        return self.places.shown.get(self.id, name)

    def plan_reminders(self, now: float) -> None:
        if self.capabilities.notifications:
            self._told.plan(now)

    def dated_items(self, feed: str, first: date, last: date) -> Sequence[DatedItem]:
        return self._told.dated(feed, first, last)

    def find_items(self, query: Query) -> Sequence[Found]:
        return self._told.find(query)

    def measured(self, measure: str, first: date, last: date) -> Mapping[date, float]:
        return self._told.measured(measure, first, last)

    def figures(self) -> Figures | None:
        return self._told.figures()

    def shared_item(self, kind: str, item: str) -> SharedItem | None:
        return self._told.shared_item(item)

    def pack_shared(self, job: Job, kind: str, item: str) -> Parcel:
        return self._told.pack(item)

    def unpack_shared(self, job: Job, parcel: Parcel) -> str:
        self._told.unpack(parcel, secrets.token_hex(8))
        return ""

    def may_rest(self) -> bool:
        return self._told.may_rest()

    @classmethod
    def sign(cls) -> str:
        found = cls.places.shown.get(cls.id, "") if cls.capabilities.badge else None
        return found.value if found else ""

    def close(self) -> None:
        self.places.library.stop(self.id)


def read_steps(package: Package) -> list[str]:
    steps = []
    for name in package.manifest.migrations:
        data = package.read(name)
        try:
            steps.append((data or b"").decode())
        except UnicodeDecodeError as exc:
            raise Problem(t("“{name}” is no text with SQL.", name=name)) from exc
    return steps


def make(package: Package, runner: Runner, places: Places, crashed: Callable[[str, bool], None]) -> type[Guest]:  # fmt: skip
    """Create the class for an installed addon."""
    catalogs = {
        language: package.words(language, "program")
        for language in languages()
        if f"locales/{language}.json" in package.files
    }
    manifest = in_every_language(package.manifest, lambda text: by_others(text, catalogs))
    wants = manifest.capabilities
    programs: tuple[str, ...] = ("deno",) if manifest.entry_backend else ()
    if "ffmpeg" in wants.required_binaries:
        programs += ("ffmpeg", "ffprobe")
    members = {
        "package": package, "runner": runner, "places": places, "crashed": staticmethod(crashed),
        "id": PREFIX + manifest.id, "service_place": f"veil-addon-{manifest.id}",
        "notifies": manifest.notifications, "calendar_feeds": manifest.dates, "measures": manifest.measures, "tells_figures": wants.measures,
        "can_search": wants.search, "shares": (Shareable(SHARED_KIND, whole=True),) if wants.sharing else (),
        "frame": Frame(secrets.token_urlsafe(24), manifest.entry_frontend.rpartition("/")[2], package.page_file, f"{package.page_folder}/style.css" in package.files, package.page_words, tuple(action.public() for action in manifest.pad_actions)),
    }  # fmt: skip
    addon = cast(type[Guest], type("InstalledAddon", (Guest,), members))
    addon.use(replace(
        manifest, id=PREFIX + manifest.id, capabilities=replace(wants, required_binaries=programs),
        offered_kinds=wants.offer_files, keeps_files=wants.keep_files,
    ))  # fmt: skip
    return addon
