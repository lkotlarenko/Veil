# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The backups at a service. They all lie in one folder that belongs to Veil, and their names say what they are."""

from __future__ import annotations

import re
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from veil import __version__
from veil.core.backup.archive import CHUNK, ENDING
from veil.core.services.base import ServiceProblem
from veil.core.services.folder import ScopedFolder

FOLDER = "veil-backups"
MAX_LISTED = 1000
COMPARED = 1024 * 1024  # Bytes of the beginning and of the end that are read again after sending.
_NAME = re.compile(
    r"veil-(\d{8}-\d{6})-(\d{1,4}\.\d{1,4}\.\d{1,4})-(files|settings)-(locked|open)-([0-9a-f]{16})-[0-9a-f]{8}"
    + re.escape(ENDING)
)


@dataclass(frozen=True)
class Snapshot:
    name: str
    created: float
    version: str
    has_files: bool
    encrypted: bool
    owner: str
    size: int

    def public(self, own: str) -> dict[str, Any]:
        return {
            "name": self.name, "created": self.created, "version": self.version, "files": self.has_files,
            "encrypted": self.encrypted, "own": self.owner == own, "size": self.size,
        }  # fmt: skip


def new_name(owner: str, files: bool, encrypted: bool, now: float) -> str:
    moment = datetime.fromtimestamp(now, UTC).strftime("%Y%m%d-%H%M%S")
    kind, lock = "files" if files else "settings", "locked" if encrypted else "open"
    return f"veil-{moment}-{__version__}-{kind}-{lock}-{owner}-{secrets.token_hex(4)}{ENDING}"


def read_name(name: str, size: int = 0) -> Snapshot | None:
    """Return what a name says, or nothing if Veil did not give it."""
    if not (match := _NAME.fullmatch(name)):
        return None
    try:
        created = datetime.strptime(match[1], "%Y%m%d-%H%M%S").replace(tzinfo=UTC).timestamp()
    except ValueError:
        return None
    return Snapshot(name, created, match[2], match[3] == "files", match[4] == "locked", match[5], size)


def snapshots(folder: ScopedFolder) -> list[Snapshot]:
    """Return the backups at the service, newest first. Other files are not mentioned and never touched."""
    found = []
    for entry in folder.list():
        if snapshot := read_name(entry.name, entry.size):
            found.append(snapshot)
            if len(found) >= MAX_LISTED:
                break
    return sorted(found, key=lambda item: (item.created, item.name), reverse=True)


def _read(folder: ScopedFolder, name: str, start: int, end: int) -> bytes:
    data = bytearray()
    with folder.download(name, start, end) as download:
        while len(data) < end - start and (piece := download.read(CHUNK)):
            data += piece
    return bytes(data)


def send(folder: ScopedFolder, name: str, path: Path, tell: Callable[[int], None]) -> None:
    """Store a backup, and read its beginning and its end again to be sure."""
    size = path.stat().st_size
    with path.open("rb") as source:
        folder.upload(name, source, size, tell)
        for start in dict.fromkeys((0, max(0, size - COMPARED))):
            end = min(size, start + COMPARED)
            source.seek(start)
            if _read(folder, name, start, end) != source.read(end - start):
                folder.delete(name)  # It has a name of its own, so this is certainly the new one.
                raise ServiceProblem("The backup did not arrive undamaged.", later=True)


def prune(folder: ScopedFolder, newest: str, owner: str, keep: int) -> int:
    """Delete the oldest backups of this computer. ``newest`` was just stored, and has to be on the list."""
    own = [snapshot for snapshot in snapshots(folder) if snapshot.owner == owner]
    if newest not in {snapshot.name for snapshot in own}:
        return 0  # The service does not show what is really there. Deleting could be a mistake.
    old = [snapshot for snapshot in own if snapshot.name != newest][max(1, keep) - 1 :]
    for snapshot in old:
        folder.delete(snapshot.name)
    return len(old)


def fetch(folder: ScopedFolder, name: str, target: Path, check: Callable[[int], None]) -> None:
    """Load a backup into a new file."""
    with folder.download(name) as download, target.open("xb") as out:
        while data := download.read(CHUNK):
            check(len(data))
            out.write(data)
