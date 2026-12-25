# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The Drop of the whole household. It has its own files, its own room and nothing of the Drop that everybody has alone."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from veil.addons.drop import cloud
from veil.addons.drop.arriving import Part
from veil.addons.drop.keeping import GIGABYTE, KEEP, MAX_NAME, check_ids, check_start, reply_with
from veil.addons.drop.store import MIGRATION, WHO, DropStore
from veil.core.contract import AddonContext, Call, Reply, Route
from veil.core.errors import Problem
from veil.core.household.common import Common, Together
from veil.core.inputs import OfferedFile
from veil.core.services.folder import ScopedFolder
from veil.core.settings import Setting

MARK = "household-"  # How the ids of these files begin when another addon gets one.
TOGETHER = Together(
    "Household Drop",
    "A second Drop that everybody in the household can use. Everyone sees all files in it. The own Drop of each person stays private.",
    (MIGRATION, cloud.MIGRATION, WHO),
    (
        Setting("capacity", "number", "Room for the files", default=5, minimum=1, maximum=10000, presets=(2, 5, 10, 50), unit="GB",
                help="Veil always leaves at least 1 GB of the disk free, even if less fits then."),
        Setting("keep", "choice", "Delete files", default="7 days", choices=tuple(KEEP)),
    ),
)  # fmt: skip


def _no_service(service: str) -> ScopedFolder:
    raise Problem("These files stay on this computer.")


def _make(common: Common) -> DropStore:
    store = DropStore(
        common.database, common.files, capacity=lambda place: int(common.settings.get("capacity")) * GIGABYTE,
        place=lambda: "", open_folder=_no_service, name_of=lambda service: "",
        keep=lambda: KEEP[common.settings.get("keep")], changed=common.tell,
    )  # fmt: skip
    common.settings.on_change.append(lambda name: store.keep_changed() if name == "keep" else common.tell())
    return store


class SharedShelf:
    """What one person can do in the Drop of the household."""

    def __init__(self, context: AddonContext) -> None:
        self._context = context

    @property
    def is_on(self) -> bool:
        return self._context.common is not None

    @property
    def store(self) -> DropStore:
        if (common := self._context.common) is None:
            raise Problem("There is no Drop for the household. The owner of this Veil can switch it on.", status=404)  # fmt: skip
        return common.part(DropStore, _make)

    @property
    def routes(self) -> Sequence[Route]:
        return (
            Route("GET", "household/files", lambda call: self.public()),
            Route("POST", "household/start", self.start),
            Route("POST", "household/part/{id}", upload=self.receive),
            Route("GET", "household/sent/{id}", self.progress),
            Route("POST", "household/finish", self.finish),
            Route("POST", "household/cancel", self.cancel),
            Route("POST", "household/remove", self.remove),
            Route("GET", "household/download/{id}", lambda call: reply_with(self.store, call, download=True)),
            Route("GET", "household/media/{id}", lambda call: reply_with(self.store, call, download=False)),
        )

    def public(self) -> dict[str, Any]:
        """Everybody sees who added a file. Whoever did, and the owner, may delete it."""
        seat, said = self._context.seat, self.store.public()
        names: Mapping[str, str] = {who: seat.name_of(who) for who in {file["who"] for file in said["files"]}}
        files = [
            {**file, "who": names[file["who"]], "mine": seat.is_owner or file["who"] == seat.id()} for file in said["files"]
        ]  # fmt: skip
        return {**said, "files": files}

    def start(self, call: Call) -> Reply:
        return self.store.start(call.text("name", MAX_NAME), call.data.get("size"), self._context.seat.id())

    def _own(self, file_id: str) -> str:
        """Everybody only goes on with uploads that they began themselves."""
        self.store.check_sender(file_id, self._context.seat.id())
        return file_id

    def progress(self, call: Call) -> Reply:
        return {"sent": self.store.progress(self._own(call.params["id"]))}

    def finish(self, call: Call) -> Reply:
        return {"file": self.store.finish(self._own(call.text("id", 32)))}

    def receive(self, call: Call, length: int) -> Part:
        return self.store.receive(
            self._own(call.params["id"]), check_start(call), length, call.text("sum", 64)
        )

    def cancel(self, call: Call) -> Reply:
        self.store.cancel(self._own(call.text("id", 32)))
        return {}

    def remove(self, call: Call) -> Reply:
        seat = self._context.seat
        self.store.remove(check_ids(call), None if seat.is_owner else seat.id())
        return {}

    def locate(self, item_id: str) -> OfferedFile | None:
        return self.store.find(item_id.removeprefix(MARK)) if self.is_on else None
