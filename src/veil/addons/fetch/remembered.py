# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Which folder somebody chose for the files of a website the last time."""

from __future__ import annotations

import time
from collections.abc import Iterable

from veil.core.database import Database

MAX_SITES = 500  # The oldest ones go first.
FOLDER, KEEPER, HERE = "folder", "keeper", "here"


class Remembered:
    def __init__(self, database: Database) -> None:
        self._database = database

    def all(self) -> dict[str, tuple[str, str]]:
        """The kind of the place and its id, for each site. Whether the place is still there is for the caller to find out."""
        return {
            row["site"]: (row["kind"], row["place"])
            for row in self._database.read("SELECT site, kind, place FROM fetch_sites ORDER BY site")
        }

    def keep(self, sites: Iterable[str], kind: str, place: str) -> None:
        with self._database.transaction():
            for site in dict.fromkeys(sites):
                self._database.write(
                    "INSERT OR REPLACE INTO fetch_sites (site, kind, place, chosen) VALUES (?, ?, ?, ?)",
                    site[:300], kind, place, time.time(),
                )  # fmt: skip
            self._database.write(
                "DELETE FROM fetch_sites WHERE site NOT IN (SELECT site FROM fetch_sites ORDER BY chosen DESC, site LIMIT ?)",
                MAX_SITES,
            )

    def forget(self, site: str) -> None:
        """Forget one site, or all of them without a name."""
        if site:
            self._database.write("DELETE FROM fetch_sites WHERE site = ?", site)
        else:
            self._database.write("DELETE FROM fetch_sites")
