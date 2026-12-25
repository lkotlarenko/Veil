# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What the own Drop of a person and the one of the household have in common."""

from __future__ import annotations

from functools import partial

from veil.addons.drop.store import DropStore
from veil.core.contract import Call, FileReply, RemoteReply, Reply
from veil.core.errors import Problem
from veil.core.media_types import local_type

GIGABYTE = 1000**3
MAX_NAME = 1000
DAY = 86400.0
KEEP: dict[str, float | None] = {"Until I delete them": None, "24 hours": DAY, "7 days": 7 * DAY}


def check_start(call: Call) -> int:
    start = call.text("from", 15)
    if not start.isascii() or not start.isdigit():
        raise Problem("Veil could not read this request.")
    return int(start)


def check_ids(call: Call) -> list[str]:
    ids = call.data.get("ids")
    if not isinstance(ids, list) or not all(isinstance(item, str) for item in ids):
        raise Problem("Choose at least one file.")
    return ids


def reply_with(store: DropStore, call: Call, *, download: bool) -> Reply:
    """Send a file from this computer, or pass it on from its service while it arrives.

    As a download it has an unknown type, so that no browser ever opens it as a page of Veil. Only pictures, videos and
    sounds can be looked at.
    """
    file_id = call.params["id"]
    row = store.row(file_id)
    mime = "application/octet-stream" if download else local_type(row["name"]) if row is not None else None
    if mime is None:
        raise Problem("The file cannot be shown.", status=404)
    if (found := store.find(file_id)) is not None:
        return FileReply(found.path, mime, found.name if download else "")
    if row is None or row["here"]:
        raise Problem("The file no longer exists.", status=404)
    return RemoteReply(row["size"], mime, partial(store.cloud.read, row), row["name"] if download else "")
