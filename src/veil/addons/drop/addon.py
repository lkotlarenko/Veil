# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Drop: put a file in on one device, and get it on any other that is logged in."""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from pathlib import Path
from typing import Any

from veil.addons.drop.about import KEEP
from veil.addons.drop.arriving import Part
from veil.addons.drop.given import SharedDropFiles
from veil.addons.drop.keeping import GIGABYTE, MAX_NAME, check_ids, check_start, reply_with
from veil.addons.drop.store import DropStore
from veil.addons.drop.together import MARK, SharedShelf
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.finding import Found, Query, best_first
from veil.core.glances import Glance, size_text
from veil.core.i18n import N, many, t
from veil.core.inputs import FilePage, InputFile, OfferedFile
from veil.core.job import Job, JobHandler
from veil.core.media.work import FileTool, Made
from veil.core.media_types import KINDS
from veil.core.routes import Call, Reply, Route

FETCH = "fetch"
SMALL = 64 * 1000**2


class DropAddon(SharedDropFiles):
    small = SMALL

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
            wake_at=context.wake_at,
            arrived=self._count,
        )
        self.household = SharedShelf(context)
        settings.checks["capacity"] = self._check_capacity
        settings.on_change.append(self._setting_changed)
        self.tool = FileTool(context, "save", N("Saving {what}"), "Dropped", KINDS, self._make)

    def _count(self, size: int) -> None:
        self.context.count("files")
        self.context.count("size", size)

    @property
    def routes(self) -> Sequence[Route]:
        return (
            Route("GET", "files", lambda call: {**self.store.public(), "household": self.household.is_on}),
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
            Route("GET", "download/{id}", lambda call: reply_with(self.store, call, download=True)),
            Route("GET", "media/{id}", lambda call: reply_with(self.store, call, download=False)),
            Route("POST", "save", self.save),
            Route("POST", "fetch", self.fetch),
            Route("POST", "again", self.again),
            *self.household.routes,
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
            many(count, "{n} file", "{n} files") if count else t("Empty"),
            t("{used} of {capacity}", used=size_text(used), capacity=size_text(capacity)), part=used / capacity,
        )  # fmt: skip

    def find_items(self, query: Query) -> Sequence[Found]:
        """Search in the own Drop, and in the one of the household if there is one."""
        places = [("", self.store), *([("household/", self.household.store)] if self.household.is_on else [])]
        return best_first(
            (
                Found(file["name"], f"{place}file/{file['id']}", size_text(file["size"]))
                for place, store in places for file in store.public()["files"] if query.fits(file["name"])
            ),
            query,
        )  # fmt: skip

    def services_in_use(self) -> Collection[str]:
        return self.store.services()

    def time_has_come(self) -> None:
        self.store.time_has_come()

    def may_rest(self) -> bool:
        return self.store.may_rest()

    def close(self) -> None:
        self.store.close()

    # --- Settings ---

    def _check_capacity(self, value: Any) -> None:
        most = self.store.largest_capacity() // GIGABYTE
        if value > most:
            raise Problem(
                t(
                    "The disk of this computer only has room for {most} GB in Drop. Choose less, or free some space.",
                    most=most,
                )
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
        return self.store.receive(call.params["id"], check_start(call), length, call.text("sum", 64))

    def cancel(self, call: Call) -> Reply:
        self.store.cancel(call.text("id", 32))
        return {}

    def remove(self, call: Call) -> Reply:
        self.store.remove(check_ids(call))
        return {}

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
        title = t(
            "Getting “{name}” from {service_name}",
            name=row["name"],
            service_name=self.context.service_name(row["service"]),
        )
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
        if item_id.startswith(MARK):
            return self.household.locate(item_id)
        return self._locate_own(item_id)

    def _locate_own(self, item_id: str) -> OfferedFile | None:
        """A small file at a service comes back at once. For a large one, people see the progress in Drop."""
        found = self.store.find(item_id)
        row = self.store.row(item_id) if found is None else None
        if row is None or row["here"]:
            return found
        if row["size"] > SMALL:
            name = self.context.service_name(row["service"])
            raise Problem(
                t(
                    "“{name}” is at {name2}. Open Drop and choose “Bring to this computer” first.",
                    name=row["name"],
                    name2=name,
                ),
                status=409,
            )
        self.store.cloud.fetch(row, lambda count: None)
        return self.store.find(item_id)

    def keep_file(self, name: str, path: Path) -> str:
        return str(self.store.add(name, path)["name"])

    def keep_to_share(self, name: str, path: Path) -> str:
        return str(self.store.add(name, path)["id"])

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
