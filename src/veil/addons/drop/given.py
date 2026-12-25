# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Single files of the own Drop that somebody shares with another person."""

from __future__ import annotations

from veil.addons.drop.about import AboutDrop
from veil.addons.drop.store import DropStore
from veil.core.contract import Addon
from veil.core.errors import Problem
from veil.core.inputs import OfferedFile
from veil.core.media_types import kind_of, local_type
from veil.core.sharing import COPY, MODES, SharedFile, SharedItem

FILE = "file"  # Every shared thing is one file, so it needs no other name.


class SharedDropFiles(AboutDrop, Addon):
    store: DropStore
    small: int  # Up to this size, a file comes back from its service at once.

    def shared_item(self, kind: str, item: str) -> SharedItem | None:
        row = self.store.row(item)
        if row is None:
            return None
        # What no browser can show, people can only save.
        modes = MODES if local_type(row["name"]) else (COPY,)
        return SharedItem(row["name"], FILE, files=(SharedFile(FILE, row["name"], kind_of(row["name"]) or "", row["size"]),), modes=modes)  # fmt: skip

    def shared_file(self, kind: str, item: str, file_id: str, *, small: bool) -> OfferedFile | None:
        row = self.store.row(item)
        if row is not None and not row["here"]:
            if row["size"] > self.small:
                raise Problem("This file is at a storage service. Ask the person who shared it to bring it to this computer.", status=409)  # fmt: skip
            self.store.cloud.fetch(row, lambda count: None)
        return self.store.find(item)
