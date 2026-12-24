# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Drop: put a file in on one device, and get it on any other that is logged in."""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from functools import partial
from pathlib import Path
from typing import Any, ClassVar

from veil.addons.drop import cloud
from veil.addons.drop.arriving import Part
from veil.addons.drop.store import MIGRATION, DropStore
from veil.core.contract import Addon, AddonContext, Call, FileReply, RemoteReply, Reply, Route
from veil.core.errors import Problem
from veil.core.finding import Found, Query, best_first
from veil.core.glances import Glance, size_text
from veil.core.inputs import FilePage, InputFile, OfferedFile
from veil.core.jobs import Job, JobHandler
from veil.core.media.work import FileTool, Made
from veil.core.media_types import KINDS, local_type

GIGABYTE = 1000**3
MAX_NAME = 1000
FETCH = "fetch"
SMALL = 64 * 1000**2
DAY = 86400.0
KEEP: dict[str, float | None] = {"Until I delete them": None, "24 hours": DAY, "7 days": 7 * DAY}


class DropAddon(Addon):
    migrations = (MIGRATION, cloud.MIGRATION)
    stays_here: ClassVar[Mapping[str, str]] = {"drop_files": "1"}  # They are only passing through.

    def __init__(self, context: AddonContext) -> None:
        super().__init__(context)
        settings = context.settings
        self.store = DropStore(
            context.database,
            context.storage,
            capacity=lambda place: int(settings.get("cloud_capacity" if place else "capacity")) * GIGABYTE,
            place=lambda: str(settings.get("place")),
            open_folder=context.service_folder,
            name_of=context.service_name,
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
            Route("POST", "fetch", self.fetch),
            Route("POST", "again", self.again),
        )

    @property
    def job_handlers(self) -> Mapping[str, JobHandler]:
        return {
            self.tool.kind: self.tool.handler(),
            FETCH: JobHandler(self._run_fetch, timeout=12 * 3600.0, max_bytes=2**50, keep=900.0),
        }

    def glance(self, name: str) -> Glance | None:
        count, used, capacity = self.store.meter()
        return Glance(
            f"{count} file{'' if count == 1 else 's'}" if count else "Empty",
            f"{size_text(used)} of {size_text(capacity)}", part=used / capacity,
        )  # fmt: skip

    def find_items(self, query: Query) -> Sequence[Found]:
        files = (file for file in self.store.public()["files"] if query.fits(file["name"]))
        return best_first((Found(file["name"], f"file/{file['id']}", size_text(file["size"])) for file in files), query)  # fmt: skip

    def services_in_use(self) -> Collection[str]:
        return self.store.services()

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
        return self._reply(call.params["id"], "application/octet-stream", download=True)

    def media(self, call: Call) -> Reply:
        """Send a picture, video or sound to look at. Everything else stays a download."""
        row = self.store.row(call.params["id"])
        mime = local_type(row["name"]) if row is not None else None
        if mime is None:
            raise Problem("The file cannot be shown.", status=404)
        return self._reply(call.params["id"], mime, download=False)

    def _reply(self, file_id: str, mime: str, *, download: bool) -> Reply:
        """Send a file from this computer, or pass it on from its service while it arrives."""
        if (found := self.store.find(file_id)) is not None:
            return FileReply(found.path, mime, found.name if download else "")
        row = self.store.row(file_id)
        if row is None or row["here"]:
            raise Problem("The file no longer exists.", status=404)
        return RemoteReply(
            row["size"], mime, partial(self.store.cloud.read, row), row["name"] if download else ""
        )

    # --- Files at a service ---

    def again(self, call: Call) -> Reply:
        """Ask a service at once that did not answer."""
        self.store.cloud.again()
        return {}

    def fetch(self, call: Call) -> Reply:
        """Bring a file back to this computer, so that other tools can use it."""
        row = self.store.row(call.text("id", 32))
        if row is None:
            raise Problem("The file no longer exists.", status=404)
        if row["here"]:
            return {"job": None}
        title = f"Getting “{row['name']}” from {self.context.service_name(row['service'])}"
        return {"job": self.context.submit(FETCH, {"id": row["id"]}, title=title, total=100).snapshot()}

    def _run_fetch(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        row = self.store.row(params["id"])
        if row is None:
            raise Problem("The file no longer exists.", status=404)
        done = 0

        def tell(count: int) -> None:
            nonlocal done
            done += count
            job.check()
            job.progress(done * 100 // max(1, row["size"]))

        self.store.cloud.fetch(row, tell)
        return {"id": row["id"]}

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
        """A small file at a service comes back at once. For a large one, people see the progress in Drop."""
        found = self.store.find(item_id)
        row = self.store.row(item_id) if found is None else None
        if row is None or row["here"]:
            return found
        if row["size"] > SMALL:
            name = self.context.service_name(row["service"])
            raise Problem(
                f"“{row['name']}” is at {name}. Open Drop and choose “Bring to this computer” first.",
                status=409,
            )
        self.store.cloud.fetch(row, lambda count: None)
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
