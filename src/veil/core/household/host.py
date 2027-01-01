# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The database of the computer: everything that belongs to all people together, and to nobody alone.

Until 1.5.0, Veil had one user and one database. That one still belongs to the owner. What is not personal in it moves
into ``server.db`` at the start. This also happens after the owner restored an old backup, or went back to an older
version and then forward again, so it may be repeated at any time.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path

from veil.core import settings, sharing
from veil.core.community import tables as community
from veil.core.database import Database, Migration, fit
from veil.core.diagnostics import faults
from veil.core.household import activity, people
from veil.core.services import registry as services
from veil.security import secrets

NAME = "server.db"
STEPS: Mapping[str, Sequence[Migration]] = {
    "secrets": secrets.MIGRATIONS,
    "settings": settings.MIGRATIONS,
    "services": services.MIGRATIONS,
    "community": community.MIGRATIONS,
    "household": people.MIGRATIONS,
    "activity": activity.MIGRATIONS,
    "sharing": sharing.MIGRATIONS,
    "faults": faults.MIGRATIONS,
}
# What moves, and which rows of it.
HOSTS: Mapping[str, str] = {
    "settings": "(owner = 'veil' AND name IN ('network', 'look_for_updates')) OR owner = 'community'",
    "secrets": "name LIKE 'tls/%' OR name LIKE 'service/%'",
    "services": "1",
    "installation": "1",
    "community_repositories": "1",
    "community_addons": "1",
}


def open_host(folder: Path, owner: Database) -> Database:
    """Open the database of the computer. ``owner`` is the one of the owner, whose tables are up to date."""
    path = folder / NAME
    fit(path, STEPS)
    database = Database(path)
    try:
        database.migrate(STEPS)
        _take_over(owner, database)
    except BaseException:
        database.close()
        raise
    return database


def _take_over(owner: Database, host: Database) -> None:
    found = {
        table: owner.read(f"SELECT * FROM {table} WHERE {condition}")  # noqa: S608 - fixed names
        for table, condition in HOSTS.items()
    }
    if not any(found.values()):
        return
    with host.transaction():
        for row in found["services"]:
            # Whoever changed where a service is must not get the password that was meant for another place.
            host.write(
                "DELETE FROM secrets WHERE substr(name, 1, ?) = ? AND EXISTS"
                " (SELECT 1 FROM services WHERE id = ? AND (config <> ? OR type <> ?))",
                len(f"service/{row['id']}/"), f"service/{row['id']}/", row["id"], row["config"], row["type"],
            )  # fmt: skip
        for table, rows in found.items():
            for row in rows:
                names, marks = ", ".join(row.keys()), ", ".join("?" * len(row))
                host.write(f"INSERT OR REPLACE INTO {table} ({names}) VALUES ({marks})", *row)  # noqa: S608 - names of columns
    # Only now, when everything is safe in its new place. If Veil ends in between, all of this happens once more.
    with owner.transaction():
        for table, condition in HOSTS.items():
            owner.write(f"DELETE FROM {table} WHERE {condition}")  # noqa: S608 - fixed names
