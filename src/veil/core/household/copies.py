# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What the backup of the owner holds besides the owner's own data: the services of the computer, and all people.

Everybody else only makes backups of the own profile and never meets this file. Members may use Veil meanwhile. Their
databases are read through a second connection, which sees everything as it was at one moment.
"""

from __future__ import annotations

import base64
import binascii
import re
import shutil
import sqlite3
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from veil.core.backup.contents import Contents
from veil.core.database import Database, Migration
from veil.core.errors import Problem
from veil.core.folders import Folders
from veil.core.household.host import HOSTS, NAME
from veil.core.household.people import (
    COLOURS,
    MAX_GRANTS,
    MAX_PEOPLE,
    MEMBER,
    OWNER,
    People,
    Profile,
    clean_name,
)
from veil.core.household.portraits import is_portrait
from veil.core.i18n import t
from veil.security.files import private_folder
from veil.security.secrets import KeyKeeper, SecretStore

SERVICES = "service/"  # How the names of secrets of services begin.
_ID = re.compile(r"[0-9a-f]{32}")


@dataclass(frozen=True)
class Room:
    """The data of a member, opened for a copy or for the way back from one."""

    folder: Path
    database: Database
    secrets: SecretStore
    contents: Contents


def drop_hosts(path: Path) -> None:
    """Delete everything from a database that only the database of a computer may say."""
    with closing(sqlite3.connect(path, isolation_level=None)) as database:
        for table, rows in HOSTS.items():
            database.execute(f"DELETE FROM {table} WHERE {rows}")  # noqa: S608 - fixed names


class Copies:
    def __init__(
        self, host: Database, host_secrets: SecretStore, people: People, folders: Folders,
        keepers: Callable[[Path], list[KeyKeeper]], contents: Callable[[Path], Contents],
        steps: Mapping[str, Sequence[Migration]],
    ) -> None:  # fmt: skip
        self._host = host
        self._secrets = host_secrets
        self._people = people
        self._folders = folders
        self._keepers = keepers
        self._contents = contents
        self._steps = steps

    # --- The computer ---

    def complete(self, copy: Path) -> None:
        """Add to a copy of the owner's database what belongs to the computer. Before 1.6.0, all of it was there."""
        with closing(sqlite3.connect(copy, isolation_level=None)) as database:
            database.execute("BEGIN")
            for table, condition in HOSTS.items():
                if table == "secrets":
                    continue  # They go into an encrypted backup in their own way.
                for row in self._host.read(f"SELECT * FROM {table} WHERE {condition}"):  # noqa: S608 - fixed names
                    names, marks = ", ".join(row.keys()), ", ".join("?" * len(row))
                    database.execute(f"INSERT OR REPLACE INTO {table} ({names}) VALUES ({marks})", tuple(row))  # noqa: S608
            database.execute("COMMIT")

    def secrets(self) -> dict[str, str]:
        """The secrets of the services. Private keys never leave the computer."""
        names = [name for name in self._secrets.names() if name.startswith(SERVICES)]
        return {name: value for name in names if (value := self._secrets.get(name))}

    # --- The people ---

    def _place(self, profile_id: str) -> Path:
        return self._folders.of_member(profile_id).data

    def _members(self) -> list[str]:
        return [profile.id for profile in self._people.all() if profile.role == MEMBER]

    def about(self) -> dict[str, Any] | None:
        """Say who the people are. Passwords stay here, like the one of the owner."""
        everybody = self._people.all()
        if len(everybody) < 2:
            return None
        return {
            "owner": {"name": everybody[0].name, "colour": everybody[0].colour, **self._picture(everybody[0])},
            "people": [
                {"id": profile.id, "name": profile.name, "colour": profile.colour, "active": profile.active,
                 **self._picture(profile), "folders": [[grant.addon, str(grant.folder), grant.change] for grant in self._people.grants(profile.id)]}
                for profile in everybody[1:]
            ],
        }  # fmt: skip

    def _picture(self, profile: Profile) -> dict[str, str]:
        data = self._people.picture(profile.id, profile.picture) if profile.picture else None
        return {"picture": base64.b64encode(data).decode("ascii")} if data else {}

    def _open(self, folder: Path, path: Path) -> Room:
        database = Database(path)
        try:
            database.migrate(self._steps)
        except BaseException:
            database.close()
            raise
        return Room(folder, database, SecretStore(database, self._keepers(folder)), self._contents(folder))

    @contextmanager
    def rooms(self) -> Iterator[dict[str, Room]]:
        """Open the data of all members who have some."""
        opened: dict[str, Room] = {}
        try:
            for profile_id in self._members():
                folder = self._place(profile_id)
                if (folder / "veil.db").is_file():
                    opened[profile_id] = self._open(folder, folder / "veil.db")
            yield opened
        finally:
            for room in opened.values():
                room.database.close()

    @contextmanager
    def room_for(self, profile_id: str, new: Path, spare: Path) -> Iterator[tuple[Room, bool]]:
        """Open the data that a member has here. Somebody who has none yet gets a new key, which waits in ``new``."""
        folder = self._place(profile_id)
        known = profile_id in self._members() and (folder / "veil.db").is_file()
        room = self._open(folder, folder / "veil.db") if known else self._open(private_folder(new), spare)
        try:
            yield room, known
        finally:
            room.database.close()

    def place(self, profile_id: str) -> str:
        """Where the data of a member is, below the data of the owner."""
        return self._place(profile_id).relative_to(self._folders.data).as_posix()

    @property
    def host(self) -> str:
        return (self._folders.household / NAME).relative_to(self._folders.data).as_posix()

    def prepare(self, new: Path, said: Any, brought: Sequence[str]) -> None:
        """Write the next database of the computer. It keeps its certificates, its network switch and all passwords.

        The services come with the database of the owner, see ``host.py``. People who are not in the backup stay.
        """
        private_folder(new.parent)
        self._host.copy_to(new)
        with closing(Database(new)) as database:
            with database.transaction():
                database.write("DELETE FROM services")
                database.write("DELETE FROM community_repositories")
                database.write("DELETE FROM secrets WHERE substr(name, 1, ?) = ?", len(SERVICES), SERVICES)
                database.write("DELETE FROM settings WHERE owner = 'veil' AND name = 'look_for_updates'")
                if said is not None:
                    _bring(database, _checked(said), brought)
            database.write("PRAGMA wal_checkpoint(TRUNCATE)")

    def forget(self, profile_id: str, *roots: Path) -> None:
        """Delete a member from data that waits next to the present one, and from copies that were made before updates."""
        for root in roots:
            shutil.rmtree(root / self.place(profile_id), ignore_errors=True)
        waiting = [root / self.host for root in roots if (root / self.host).is_file()]
        for path in [*waiting, *(self._folders.household / "backups").glob("*.db")]:
            with closing(Database(path)) as database:
                database.write("DELETE FROM profiles WHERE id = ? AND role = ?", profile_id, MEMBER)
                database.scrub()


def _checked(said: Any) -> dict[str, Any]:
    """Believe nothing of what a backup says about people."""
    from veil.core.backup.archive import Damaged

    try:
        owner, people = said["owner"], said["people"]
        if not isinstance(people, list) or len(people) >= MAX_PEOPLE:
            raise Damaged
        clean = []
        for person in [owner, *people]:
            if person["colour"] not in COLOURS:
                raise Damaged
            folders = person.get("folders", [])
            if len(folders) > MAX_GRANTS or not all(
                isinstance(addon, str) and len(addon) < 40 and isinstance(path, str) and len(path) < 5000
                and isinstance(change, bool) for addon, path, change in folders
            ):  # fmt: skip
                raise Damaged
            picture = base64.b64decode(person.get("picture", ""), validate=True)
            if picture and not is_portrait(picture):
                raise Damaged
            clean.append(
                {
                    "picture": picture,
                    "name": clean_name(person["name"]),
                    "colour": person["colour"],
                    "folders": folders,
                }
            )
        for person, found in zip(people, clean[1:], strict=True):
            if not _ID.fullmatch(person["id"]) or not isinstance(person["active"], bool):
                raise Damaged
            found |= {"id": person["id"], "active": person["active"]}
    except (KeyError, TypeError, ValueError, AttributeError, binascii.Error) as exc:
        raise Damaged from exc
    except Problem as exc:
        raise Damaged from exc
    if len({person["id"] for person in clean[1:]}) != len(people):
        raise Damaged
    return {"owner": clean[0], "people": clean[1:]}


def _bring(database: Database, said: dict[str, Any], brought: Sequence[str]) -> None:
    from veil.core.backup.archive import Damaged

    here = People(database)
    if not set(brought) <= {person["id"] for person in said["people"]}:
        raise Damaged
    for person in said["people"]:
        known = {profile.id: profile for profile in here.all()}
        old = known.pop(person["id"], None)
        if old is not None and old.role == OWNER:
            raise Damaged
        taken = {profile.name for profile in known.values()}
        name, number = person["name"], 2
        while here.is_taken(name, person["id"]) or name in taken:
            name, number = f"{person['name'][:36]} {number}", number + 1
        if old is None:
            if len(known) >= MAX_PEOPLE:
                raise Problem(t("Veil can hold up to {most} profiles. Delete one first.", most=MAX_PEOPLE))
            here.admit(person["id"], name, person["colour"], person["active"])
        else:
            here.change(old.id, name, person["colour"])
            # Whoever was switched off here since then stays out.
            here.switch(old.id, old.active and person["active"])
        here.bring_grants(person["id"], person["folders"])
        here.set_picture(person["id"], person["picture"])
    owner = said["owner"]
    if not here.is_taken(owner["name"], here.owner.id):
        here.change(here.owner.id, owner["name"], owner["colour"])
        here.set_picture(here.owner.id, owner["picture"])
