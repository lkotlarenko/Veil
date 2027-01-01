# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The part of Veil that stands in for an addon by other people.

The rest of Veil sees a usual addon. Its routes are only for the page of Veil around the frame of the addon
(``shell/guest.js``), which passes on what the addon asks for. Nothing of the addon itself is Python.
"""

from __future__ import annotations

import json
import re
import secrets
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any, ClassVar, cast

from veil.core.agent.tools import AgentTool, ToolAnswer
from veil.core.calendar_feeds import DatedItem
from veil.core.capabilities import Capabilities, Manifest
from veil.core.community.extras import Places
from veil.core.community.packages import Package
from veil.core.community.rights import without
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
from veil.core.link_finders import FoundFile
from veil.core.media_types import FILE_KINDS, local_type
from veil.core.recognition import LIBRARY as TEXTS
from veil.core.routes import Call, FileReply, Receiver, Reply, Route
from veil.core.sharing import Parcel, Shareable, SharedItem
from veil.core.transcription import LIBRARY as SPEECH

PREFIX = "x-"  # No addon of Veil begins like this, so none can ever have the same id.
MAX_GIVEN = 500
MAX_CALL = 12 * 1024**2
MAX_TOOL = 900.0
MAX_TASK = 2 * 1024**3
LEAST_TIME, USUAL_TIME, MAX_TIME = 10, 3600, 6 * 3600  # Seconds for a task.
_FUNCTION = re.compile(r"[a-z][a-zA-Z0-9]{0,39}")


class Guest(Addon):
    """Base of the classes that ``make`` creates, one for each installed addon."""

    package: ClassVar[Package]
    runner: ClassVar[Runner]
    places: ClassVar[Places]
    rights: ClassVar[Manifest]  # Its description without what the owner took away.
    asked: ClassVar[Capabilities]  # What its description says. ``capabilities`` is what the owner left of it.
    crashed: ClassVar[Callable[[str, bool], None]]

    def __init__(self, context: AddonContext) -> None:
        super().__init__(context)
        manifest = self.rights
        self._told = Told(self.id, manifest, context, self.places.told)
        self._services = Services(self.id, manifest, context, self.places, self.steps, self._told, self.asked)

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
        if self.capabilities.language_models:
            found += [
                Route(
                    "GET",
                    "models",
                    lambda call: self._services.reading.models.offered(call.text("service", 80)),
                ),
                Route(
                    "POST",
                    "models",
                    lambda call: self._services.reading.models.choose(call.text("model", 300)),
                ),
                Route(
                    "POST",
                    "models/forget",
                    self.forget_model,
                ),
                Route("POST", "think", self.think, MAX_CALL),
            ]
        if self.capabilities.agent_tools:
            found.append(Route("POST", "tool", self.start_tool, MAX_CALL))
        if self.capabilities.folders:
            found.append(Route("GET", "folder/{id}", self.send_folder_file))
        return found

    @property
    def job_handlers(self) -> Mapping[str, JobHandler]:
        found = {}
        if self.package.manifest.entry_backend:
            found["task"] = JobHandler(run=self._work, max_bytes=MAX_TASK, timeout=MAX_TIME)
        if self.capabilities.language_models:
            found["think"] = JobHandler(
                run=self._think, max_bytes=MAX_TASK, timeout=MAX_TIME, aside=True, keep=600.0
            )
        if self.capabilities.agent_tools:
            found["tool"] = JobHandler(run=self._use_others, timeout=MAX_TOOL, aside=True, keep=600.0)
        return found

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

    def send_folder_file(self, call: Call) -> Reply:
        """A file of a chosen folder, also only for the page of Veil."""
        path = self._services.reading.path_in_folder(call.params["id"])
        return FileReply(path, local_type(path.name) or "application/octet-stream", path.name)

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
            raise Problem("No one gave these files to the addon.", status=403)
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

    def forget_model(self, call: Call) -> Reply:
        self._services.reading.models.forget(call.text("model", 300))
        return {}

    def think(self, call: Call) -> Reply:
        """Ask a language model for the page. The answer is the result of the job."""
        question = {
            name: call.data.get(name)
            for name in ("model", "turns", "temperature", "longest", "seed", "think", "stream")
        }
        self._services.reading.models.check(question["model"])
        return {"job": self.context.submit("think", {"question": question, "files": list(call.state)}, title=self.name).snapshot()}  # fmt: skip

    def _think(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        return {"answer": self._services.reading.models.ask(params["question"], params["files"], job)}

    def start_tool(self, call: Call) -> Reply:
        """Use a tool of another addon. Only the page of Veil calls this, after somebody allowed exactly this."""
        name, arguments = call.text("name", 100), call.data.get("arguments") or {}
        known = self._services.reading.tools().get(name)
        if known is None or not isinstance(arguments, dict):
            raise Problem("This tool is not there any more.", status=404)
        return {"job": self.context.submit("tool", {"name": name, "arguments": arguments}, title=known.tool.title).snapshot()}  # fmt: skip

    def _use_others(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        known = self._services.reading.tools().get(params["name"])
        if known is None:
            raise Problem("This tool is not there any more.", status=404)
        found = self.context.tools.use(job, known, params["arguments"])
        return {"answer": {"text": found.text, "title": found.title}}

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
        """The addon learns whether a service or a folder was chosen, but not which one."""
        schema, get = self.context.settings.schema, self.context.settings.get
        return {
            name: bool(get(name)) if schema[name].kind in {"service", "folders"} else get(name)
            for name in schema
        }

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

    def use_tool(self, job: Job, name: str, arguments: Mapping[str, Any]) -> ToolAnswer:
        """A language model wants something of this addon, and somebody allowed it. The work of the chat is not its own."""
        return self.answer(name, arguments)

    def answer(self, name: str, arguments: Mapping[str, Any]) -> ToolAnswer:
        """What one of its tools says. The script for authors asks this, too."""
        found = self._run("tools", name, dict(arguments), [], None)
        if isinstance(found, dict):
            texts = [found.get(key) for key in ("text", "title", "path")]
            if all(text is None or isinstance(text, str) for text in texts):
                return ToolAnswer(*(text or "" for text in texts))
        return ToolAnswer(found if isinstance(found, str) else json.dumps(found, ensure_ascii=False))

    def find_links(self, url: str) -> Sequence[FoundFile]:
        """Say where the files behind a link are. Whoever asked checks every address again."""
        found = self._run("links", "find", {"url": url}, [], None)
        if not isinstance(found, list):
            return ()
        return [
            FoundFile(one["url"], str(one.get("name") or "")[:200])
            for one in found if isinstance(one, dict) and isinstance(one.get("url"), str)
        ]  # fmt: skip

    def time_has_come(self) -> None:
        params: dict[str, Any] = {"name": "wake", "data": None, "files": [], "seconds": USUAL_TIME}
        self.context.submit("task", params, title=self.name, background=True)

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
        self._services.reading.close()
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


def make(package: Package, runner: Runner, places: Places, crashed: Callable[[str, bool], None],
         revoked: Collection[str] = ()) -> type[Guest]:  # fmt: skip
    """Create the class for an installed addon. It starts without everything in ``revoked``."""
    catalogs = {
        language: package.words(language, "program")
        for language in languages()
        if f"locales/{language}.json" in package.files
    }
    manifest = in_every_language(without(package.manifest, revoked), lambda text: by_others(text, catalogs))
    wants = manifest.capabilities
    programs: tuple[str, ...] = ("deno",) if manifest.entry_backend else ()
    if "ffmpeg" in wants.required_binaries:
        programs += ("ffmpeg", "ffprobe")
    needs = programs  # What its page cannot do without. People set up the rest when they want to use it.
    if wants.speech:
        programs += tuple(name for name in ("ffmpeg", "ffprobe", SPEECH) if name not in programs)
    if wants.read_text:
        programs += (TEXTS,)
    tools = tuple(AgentTool(tool.name, tool.title, tool.description, tool.schema, changes=tool.changes, always_ask=True) for tool in manifest.tools)  # fmt: skip
    members = {
        "rights": manifest, "asked": package.manifest.capabilities, "own_times": wants.own_times,
        "agent_tools": staticmethod(lambda: tools) if tools else None, "finds_links": wants.resolve_links,
        "package": package, "runner": runner, "places": places, "crashed": staticmethod(crashed),
        "id": PREFIX + manifest.id, "service_place": f"veil-addon-{manifest.id}",
        "notifies": manifest.notifications, "calendar_feeds": manifest.dates, "measures": manifest.measures, "tells_figures": wants.measures,
        "can_search": wants.search, "shares": (Shareable(SHARED_KIND, whole=True),) if wants.sharing else (),
        "frame": Frame(secrets.token_urlsafe(24), manifest.entry_frontend.rpartition("/")[2], package.page_file, f"{package.page_folder}/style.css" in package.files, package.page_words, tuple(action.public() for action in manifest.pad_actions), needs, wants.voice_input),
    }  # fmt: skip
    addon = cast(type[Guest], type("InstalledAddon", (Guest,), members))
    addon.use(replace(
        manifest, id=PREFIX + manifest.id, capabilities=replace(wants, required_binaries=programs),
        offered_kinds=wants.offer_files, keeps_files=wants.keep_files,
    ))  # fmt: skip
    return addon
