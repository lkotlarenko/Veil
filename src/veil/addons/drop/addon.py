# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Drop: put a file in on one device, and get it on any other that is logged in."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from veil.addons.drop.store import MIGRATION, DropStore, Part
from veil.core.contract import Addon, AddonContext, Call, Capabilities, FileReply, Reply, Route
from veil.core.errors import Problem
from veil.core.inputs import FilePage, InputFile, OfferedFile
from veil.core.jobs import Job, JobHandler
from veil.core.media.work import FileTool, Made
from veil.core.media_types import FILE_KINDS, KINDS, local_type
from veil.core.settings import Setting

GIGABYTE = 1000**3
MAX_GIGABYTES = 10_000
MAX_NAME = 1000
DAY = 86400.0
KEEP: dict[str, float | None] = {"Until I delete them": None, "24 hours": DAY, "7 days": 7 * DAY}


class DropAddon(Addon):
    id = "drop"
    name = "Drop"
    description = "Drop files here to grab them on any device."
    icon = "inbox"
    category = "devices"
    settings_schema = (
        Setting("capacity", "number", "Room for files", default=2, minimum=1, maximum=MAX_GIGABYTES,
                presets=(1, 2, 5, 10), unit="GB",
                help="Veil always leaves at least 1 GB of the disk free, even if less fits into Drop then."),
        Setting("keep", "choice", "Keep files", default="Until I delete them", choices=tuple(KEEP),
                help="After a change, files that are there already get the whole new time."),
    )  # fmt: skip
    capabilities = Capabilities(storage=True, shared_folders=True, input_files=True)
    offers_files = True
    offered_kinds = FILE_KINDS
    keeps_files = True
    migrations = (MIGRATION,)

    def __init__(self, context: AddonContext) -> None:
        super().__init__(context)
        settings = context.settings
        self.store = DropStore(
            context.database,
            context.storage,
            capacity=lambda: int(settings.get("capacity")) * GIGABYTE,
            keep=lambda: KEEP[settings.get("keep")],
            changed=context.tell_pages,
        )
        settings.checks["capacity"] = self._check_capacity
        settings.on_change.append(self._setting_changed)
        self.tool = FileTool(context, "save", "Saving", "Dropped", KINDS, self._make)

    @property
    def routes(self) -> Sequence[Route]:
        return (
            Route("GET", "files", lambda call: self.store.public()),
            Route(
                "POST",
                "start",
                lambda call: self.store.start(call.text("name", MAX_NAME), call.data.get("size")),
            ),
            Route("POST", "part/{id}", upload=self.receive),
            Route("GET", "sent/{id}", lambda call: {"sent": self.store.progress(call.params["id"])}),
            Route("POST", "finish", lambda call: {"file": self.store.finish(call.text("id", 32))}),
            Route("POST", "cancel", self.cancel),
            Route("POST", "remove", self.remove),
            Route("GET", "download/{id}", self.download),
            Route("GET", "media/{id}", self.media),
            Route("POST", "save", self.save),
        )

    @property
    def job_handlers(self) -> Mapping[str, JobHandler]:
        return {self.tool.kind: self.tool.handler()}

    def close(self) -> None:
        self.store.close()

    # --- Settings ---

    def _check_capacity(self, value: Any) -> None:
        most = self.store.largest_capacity() // GIGABYTE
        if value > most:
            raise Problem(
                f"The disk of this computer only has room for {most} GB in Drop. Choose less, or free some space."
                if most
                else "The disk of this computer is almost full. Free some space first."
            )

    def _setting_changed(self, name: str) -> None:
        if name == "keep":
            self.store.keep_changed()
        else:
            self.context.tell_pages()

    # --- Files ---

    def receive(self, call: Call, length: int) -> Part:
        start = call.text("from", 15)
        if not start.isascii() or not start.isdigit():
            raise Problem("Veil could not read this request.")
        return self.store.receive(call.params["id"], int(start), length, call.text("sum", 64))

    def cancel(self, call: Call) -> Reply:
        self.store.cancel(call.text("id", 32))
        return {}

    def remove(self, call: Call) -> Reply:
        ids = call.data.get("ids")
        if not isinstance(ids, list) or not all(isinstance(item, str) for item in ids):
            raise Problem("Choose at least one file.")
        self.store.remove(ids)
        return {}

    def download(self, call: Call) -> Reply:
        """Send a file only as a download of unknown type, so that no browser ever opens it as a page of Veil."""
        found = self.store.find(call.params["id"])
        if found is None:
            raise Problem("The file no longer exists.", status=404)
        return FileReply(found.path, "application/octet-stream", found.name)

    def media(self, call: Call) -> Reply:
        """Send a picture, video or sound to look at. Everything else stays a download."""
        found = self.store.find(call.params["id"])
        mime = local_type(found.name) if found is not None else None
        if found is None or mime is None:
            raise Problem("The file cannot be shown.", status=404)
        return FileReply(found.path, mime)

    # --- Other addons ---

    def find_files(self, search: str, kinds: Sequence[str], start: int, limit: int) -> FilePage:
        words = search.casefold().split()
        items = [
            {**file, "thumb": ""}
            for file in self.store.public()["files"]
            if file["kind"] in kinds and all(word in file["name"].casefold() for word in words)
        ]
        return FilePage(items[start : start + limit], len(items))

    def locate_file(self, item_id: str) -> OfferedFile | None:
        return self.store.find(item_id)

    def keep_file(self, name: str, path: Path) -> str:
        return self.store.add(name, path)

    def save(self, call: Call) -> Reply:
        """Copy pictures, videos and sound into a folder that another addon shares."""
        if not call.text("folder", 64):
            raise Problem("Choose a folder.")
        files = self.context.inputs.open_all(call.data.get("files"), KINDS)
        return {"job": self.tool.submit(call, {}, sum(file.size for file in files)).snapshot()}

    def _make(self, job: Job, file: InputFile, folder: Path, options: dict[str, Any],
              tell: Callable[[float], None]) -> Made:  # fmt: skip
        """There is nothing to make: the file is copied as it is."""
        job.check(file.size)
        return Made(file.path, Path(file.name).suffix)
