# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Builds new data from a backup, next to the present data. A backup is treated like a file of a stranger."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from veil.core.backup import archive, rebuild
from veil.core.backup.archive import DATABASE, Archive
from veil.core.backup.arriving import NO_SPACE
from veil.core.backup.contents import OWN_ROWS, PRIVATE_SECRETS, Contents
from veil.core.backup.packing import size_of
from veil.core.backup.swap import Group, Swap
from veil.core.database import Database, Migration
from veil.core.errors import Problem
from veil.core.filing import has_room
from veil.core.household.copies import Copies, drop_hosts
from veil.core.jobs import Job
from veil.security.files import private_folder
from veil.security.secrets import SecretStore


class Preparer:
    """``everybody`` is only there for the owner. A member restores the own profile and nothing else."""

    def __init__(self, database: Database, store: SecretStore, contents: Contents,
                 steps: Mapping[str, Sequence[Migration]], swap: Swap, everybody: Copies | None) -> None:  # fmt: skip
        self._database = database
        self._secrets = store
        self._contents = contents
        self._steps = steps
        self._swap = swap
        self._everybody = everybody

    def prepare(self, job: Job, found: Archive) -> dict[str, Any]:
        """Build everything next to the present data, so that a restart only has to change places."""
        about, new = found.about.public(), self._swap.begin()
        # Somebody else's data, such as the people in the backup of an owner, never comes into the profile of a member.
        people = found.about.people if self._everybody is not None else []
        starts = ["", *(f"people/{person}/" for person in people)]
        media = {person: self._media(found, person) for person in ("", *people)}
        databases = [found.about.files[start + DATABASE][0] for start in starts]
        total = sum(databases) + sum(
            found.about.files[entry.name][0] for each in media.values() for entry in each
        )
        # A database is there three times for a moment.
        if not has_room(new, total + 2 * max(databases) + size_of(self._database)):
            raise Problem(NO_SPACE, status=507)
        done = 0

        def check(count: int) -> None:
            nonlocal done
            done += count
            job.check(count)
            job.progress(part=min(1.0, done / max(1, total)), current="Checking the backup")

        def bring(
            person: str, target: Path, database: Database, store: SecretStore, contents: Contents
        ) -> bool:
            """Put together the data of one person. Return whether there were any secrets."""
            source = job.folder / DATABASE
            found.unpack(f"people/{person}/{DATABASE}" if person else DATABASE, source, check)
            rebuild.rebuild(job, source, target / DATABASE, self._steps, contents.left_out())
            source.unlink()
            sealed = {
                name: store.seal(name, value) for name, value in found.secrets(person).items()
                if value and not name.startswith(PRIVATE_SECRETS) and len(name) <= 200
            }  # fmt: skip
            brought = {entry.files for entry in media[person]}
            rebuild.finish(target / DATABASE, database.path, contents.stays(brought), OWN_ROWS, sealed)
            return bool(sealed)

        sealed = bring("", new, self._database, self._secrets, self._contents)
        brought = {entry.files for entry in media[""]}
        groups, moved, places = self._contents.groups(brought), [DATABASE], {"": new}
        if self._everybody is None or found.about.member:
            drop_hosts(new / DATABASE)  # The backup of a member cannot say anything about a computer.
        if self._everybody is not None and not found.about.member:
            self._everybody.prepare(new / self._everybody.host, found.household(), people)
            moved.append(self._everybody.host)
            for person in people:
                below = self._everybody.place(person)
                places[person] = private_folder(new / below)
                with self._everybody.room_for(person, new / below, job.folder / "spare.db") as (room, known):
                    sealed |= bring(person, new / below, room.database, room.secrets, room.contents)
                    drop_hosts(new / below / DATABASE)
                    kinds = {entry.files for entry in media[person]}
                    if known:
                        groups += room.contents.groups(kinds, below + "/")
                        moved.append(f"{below}/{DATABASE}")
                    else:
                        groups.append(Group(person, below, flat=False))
                for ending in ("", "-wal", "-shm"):
                    (job.folder / f"spare.db{ending}").unlink(missing_ok=True)
                brought |= kinds
        flat = {group.name: group.flat for group in self._contents.groups(())}
        folders = {group.name: group.place for group in self._contents.groups(())}
        for person, entries in media.items():
            for entry in entries:
                if flat[entry.files] and "/" in entry.path:
                    raise archive.Damaged
                target = places[person] / folders[entry.files] / entry.path
                private_folder(target.parent)
                found.unpack(entry.name, target, check)
        about = {**about, "brought": sorted(brought), "secrets": sealed, "profiles": people}
        self._swap.ready(groups, about, moved)
        return about

    def _media(self, found: Archive, person: str) -> list[archive.Media]:
        """The files of a person that belong to addons of this version."""
        return [entry for entry in found.media(person) if entry.files in self._contents.files]
