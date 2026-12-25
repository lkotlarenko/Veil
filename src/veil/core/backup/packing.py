# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Collects everything that goes into a backup, and writes it."""

from __future__ import annotations

import os
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

from veil.core.backup import archive, rebuild
from veil.core.backup.archive import Belongings, Others
from veil.core.backup.arriving import NO_SPACE
from veil.core.backup.contents import PRIVATE_SECRETS, Contents
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.filing import has_room
from veil.core.household.copies import Copies
from veil.core.jobs import Job
from veil.security.paths import new_file_flags
from veil.security.secrets import SecretStore


def size_of(database: Database) -> int:
    return int(database.read("PRAGMA page_count")[0][0] * database.read("PRAGMA page_size")[0][0])


def _file_size(path: Path) -> int:
    try:
        return path.stat().st_size
    except FileNotFoundError:
        return 0  # Somebody deleted it just now.


class Packer:
    """``everybody`` is only there for the owner. The backup of a member is about nobody else."""

    def __init__(
        self, database: Database, store: SecretStore, contents: Contents, everybody: Copies | None
    ) -> None:
        self._database = database
        self._store = store
        self._contents = contents
        self._everybody = everybody

    def measure(self) -> dict[str, Any]:
        """Measure everything that could go into a backup."""
        if self._everybody is None:
            return {**self._contents.public(size_of(self._database)), "people": 0}
        with self._everybody.rooms() as rooms:
            size = sum(size_of(database) for database in (self._database, *(room.database for room in rooms.values())))  # fmt: skip
            found = self._contents.public(size, [room.contents for room in rooms.values()])
        about = self._everybody.about()
        return {**found, "people": len(about["people"]) if about else 0}

    def write(self, job: Job, target: Path, chosen: Sequence[str], phrase: str) -> None:
        job.progress(current="Looking at what belongs to Veil")
        if self._everybody is None:
            own = self._pack(job, "own", self._database, self._store, self._contents, chosen, phrase)
            self._finish(job, target, own, None, phrase)
            return
        with self._everybody.rooms() as rooms:
            own = self._pack(job, "own", self._database, self._store, self._contents, chosen, phrase)
            packed = {
                name: self._pack(job, name, room.database, room.secrets, room.contents, chosen, phrase)
                for name, room in rooms.items()
            }
            about = self._everybody.about()
            self._finish(job, target, own, Others(about, packed) if about else None, phrase)

    def _pack(self, job: Job, name: str, database: Database, store: SecretStore, contents: Contents,
              chosen: Sequence[str], phrase: str) -> Belongings:  # fmt: skip
        """Collect what one person has."""
        listed = [(title, path) for kind in chosen for title, path in self._whole(job, name, contents, kind)]
        copy = job.folder / f"{name}.db"
        os.close(os.open(copy, new_file_flags(), 0o600))
        database.copy_to(copy)
        found = {}
        if phrase:
            names = [name for name in store.names() if not name.startswith(PRIVATE_SECRETS)]
            found = {name: value for name in names if (value := store.get(name))}
        if self._everybody is not None and name == "own":
            self._everybody.complete(copy)
            found |= self._everybody.secrets() if phrase else {}
        rebuild.strip(copy, contents.left_out())
        if copy.stat().st_size > archive.MAX_DATABASE:
            raise Problem("The saved data is too large for a backup.")
        return Belongings(copy, listed, found if phrase else None)

    def _finish(self, job: Job, target: Path, own: Belongings, others: Others | None, phrase: str) -> None:
        everybody = [own, *(others.people.values() if others else ())]
        paths = [
            path for having in everybody for path in (having.database, *(path for _, path in having.files))
        ]
        if len(paths) > archive.MAX_FILES:
            raise Problem("There are too many files for one backup. Choose fewer.")
        size, done = sum(_file_size(path) for path in paths), 0
        if not has_room(job.folder, size):
            raise Problem(NO_SPACE, status=507)

        def check(count: int) -> None:
            nonlocal done
            done += count
            job.check(count)
            job.progress(part=done / max(1, size), current="Writing the backup")

        archive.write(
            target, own, passphrase=phrase, check=check, others=others, member=self._everybody is None
        )
        for having in everybody:
            having.database.unlink()

    def _whole(self, job: Job, person: str, contents: Contents, kind: str) -> Iterator[tuple[str, Path]]:
        """The files of one kind. Those that change while they are in use are copied first."""
        copier = self._contents.copiers.get(kind)
        for number, (title, path, size) in enumerate(contents.files[kind].walk()):
            if copier:
                job.check()
                if not has_room(job.folder, size):
                    raise Problem(NO_SPACE, status=507)
                copy = job.folder / f"copy-{person}-{number}"
                copier(path, copy)
                path = copy
            yield title, path
