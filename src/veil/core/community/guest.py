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
from typing import Any, ClassVar, cast

from veil.core.community.packages import Package
from veil.core.community.runner import Crash, Runner
from veil.core.community.services import Data, Services
from veil.core.contract import Addon, AddonContext, Call, Frame, Reply, Route
from veil.core.errors import Problem
from veil.core.jobs import Job, JobHandler
from veil.core.manifest import Manifest
from veil.core.media_types import FILE_KINDS

PREFIX = "x-"  # No addon of Veil begins like this, so none can ever have the same id.
MAX_GIVEN = 500
MAX_CALL = 12 * 1024**2
MAX_TASK = 2 * 1024**3
_FUNCTION = re.compile(r"[a-z][a-zA-Z0-9]{0,39}")


class Guest(Addon):
    """Base of the classes that ``make`` creates, one for each installed addon."""

    package: ClassVar[Package]
    runner: ClassVar[Runner]
    data: ClassVar[Data]
    crashed: ClassVar[Callable[[str, bool], None]]

    def __init__(self, context: AddonContext) -> None:
        super().__init__(context)
        manifest = self.package.manifest
        self._services = Services(self.id, manifest.capabilities, context, self.data)

    @property
    def routes(self) -> Sequence[Route]:
        found = [Route("POST", "ask", self.ask, MAX_CALL), Route("POST", "give", self.give)]
        if self.package.manifest.entry_backend:
            found += [Route("POST", "run", self.run, MAX_CALL), Route("POST", "task", self.start_task, MAX_CALL), Route("POST", "keep", self.keep)]  # fmt: skip
        return found

    @property
    def job_handlers(self) -> Mapping[str, JobHandler]:
        if not self.package.manifest.entry_backend:
            return {}
        return {"task": JobHandler(run=self._work, max_bytes=MAX_TASK)}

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
        params = {"name": name, "data": data, "files": [call.state[ref] for ref in wanted]}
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

    def _run(self, group: str, name: str, data: Any, files: list[dict[str, Any]], job: Job | None) -> Any:
        program = self.package.read(self.package.manifest.entry_backend)
        if program is None:
            raise Problem("This addon has no program.")
        question = {
            "group": group, "name": name, "data": data, "files": files,
            "settings": {setting: self.context.settings.get(setting) for setting in self.context.settings.schema},
        }  # fmt: skip
        try:
            result = self.runner.run(self.context, self.name, program, self._services, question, {file["ref"] for file in files}, job)  # fmt: skip
        except Crash:
            type(self).crashed(self.id, True)
            raise
        type(self).crashed(self.id, False)
        return result

    def _work(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        result = self._run("tasks", params["name"], params["data"], params["files"], job)
        job.progress(job.total, job.total)
        return {"answer": result}


def make(package: Package, runner: Runner, data: Data, crashed: Callable[[str, bool], None]) -> type[Guest]:
    """Create the class for an installed addon."""
    manifest: Manifest = package.manifest
    programs = ("deno",) if manifest.entry_backend else ()
    members = {
        "package": package, "runner": runner, "data": data, "crashed": staticmethod(crashed),
        "id": PREFIX + manifest.id,
        "frame": Frame(secrets.token_urlsafe(24), manifest.entry_frontend.rpartition("/")[2], package.page_file, f"{package.page_folder}/style.css" in package.files),
    }  # fmt: skip
    addon = cast(type[Guest], type("InstalledAddon", (Guest,), members))
    addon.use(replace(
        manifest, id=PREFIX + manifest.id, capabilities=replace(manifest.capabilities, required_binaries=programs)
    ))  # fmt: skip
    return addon
