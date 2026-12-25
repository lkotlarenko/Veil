# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What has to be known about addons by other people while there are none. Released migrations never change."""

from __future__ import annotations

from veil.core.database import Migration

OWNER = "community"
MAX_PACKAGE = 20 * 1024**2
MAX_UNPACKED = 40 * 1024**2
DATA: Migration = (
    "CREATE TABLE community_data (addon TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL,"
    " PRIMARY KEY (addon, key)) WITHOUT ROWID",
)
MORE: Migration = (
    "CREATE TABLE community_files (addon TEXT NOT NULL, id TEXT NOT NULL, name TEXT NOT NULL, kind TEXT NOT NULL,"
    " size INTEGER NOT NULL, created REAL NOT NULL, PRIMARY KEY (addon, id)) WITHOUT ROWID",
    # The last thing that each addon wants to show on the homepage. The row without a name is its sign in the bar.
    "CREATE TABLE community_shown (addon TEXT NOT NULL, name TEXT NOT NULL, value TEXT NOT NULL, text TEXT NOT NULL,"
    " path TEXT NOT NULL, part REAL, PRIMARY KEY (addon, name)) WITHOUT ROWID",
)
MIGRATIONS: tuple[Migration, ...] = (
    ("CREATE TABLE community_repositories (url TEXT PRIMARY KEY, name TEXT NOT NULL, address TEXT NOT NULL, added REAL NOT NULL)",
     # ``about`` is the description that the owner confirmed. ``source`` is the list that it came from, or nothing.
     "CREATE TABLE community_addons (id TEXT PRIMARY KEY, source TEXT NOT NULL, sha256 TEXT NOT NULL, folder TEXT NOT NULL,"
     " about TEXT NOT NULL, files TEXT NOT NULL, trouble TEXT NOT NULL, installed REAL NOT NULL)",
     # To whom saved data belongs: the installed addons, and removed ones whose data the owner kept.
     "CREATE TABLE community_kept (id TEXT PRIMARY KEY, name TEXT NOT NULL, source TEXT NOT NULL)",
     *DATA),
    MORE,
)  # fmt: skip
