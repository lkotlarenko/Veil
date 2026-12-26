# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The tables of Tunes, and how much fits into them."""

from __future__ import annotations

from veil.core.database import Migration

MAX_SONGS = 200_000
MAX_GONE = 20_000  # Songs whose file is gone, but which somebody loved, played or put into a playlist.
MAX_PLAYLISTS = 500
MAX_ENTRIES = 5000  # Songs of one playlist.
MAX_NAME = 120
MAX_DAYS = 200_000  # Rows of the listening history: one for each song and day.
MAX_SHOWS = 300
MAX_EPISODES = 3000  # Of one show. The oldest ones that nobody touched go first.

# A song keeps its row and its number when its file moves, or when it is away for a while. So hearts, playlists and the history stay.
MIGRATIONS: tuple[Migration, ...] = (
    (
        "CREATE TABLE tunes_folders (id INTEGER PRIMARY KEY, path TEXT NOT NULL UNIQUE)",
        "CREATE TABLE tunes_songs (id INTEGER PRIMARY KEY, folder INTEGER NOT NULL REFERENCES tunes_folders (id),"
        " relative TEXT NOT NULL, directory TEXT NOT NULL, size INTEGER NOT NULL, modified REAL NOT NULL,"
        " gone INTEGER NOT NULL DEFAULT 0, looked INTEGER NOT NULL DEFAULT 0, broken INTEGER NOT NULL DEFAULT 0,"
        " title TEXT NOT NULL, artist TEXT NOT NULL DEFAULT '', album TEXT NOT NULL DEFAULT '', album_artist TEXT NOT NULL DEFAULT '',"
        " genre TEXT NOT NULL DEFAULT '', year INTEGER NOT NULL DEFAULT 0, disc INTEGER NOT NULL DEFAULT 0, track INTEGER NOT NULL DEFAULT 0,"
        " seconds REAL NOT NULL DEFAULT 0, cover INTEGER NOT NULL DEFAULT 0, lead TEXT NOT NULL DEFAULT '',"
        " album_id TEXT NOT NULL DEFAULT '', artist_id TEXT NOT NULL DEFAULT '',"
        " sort TEXT NOT NULL, search TEXT NOT NULL, added REAL NOT NULL, loved REAL NOT NULL DEFAULT 0, plays INTEGER NOT NULL DEFAULT 0,"
        " played REAL NOT NULL DEFAULT 0, UNIQUE (folder, relative))",
        "CREATE INDEX tunes_songs_place ON tunes_songs (folder, directory)",
        "CREATE INDEX tunes_songs_album ON tunes_songs (album_id)",
        "CREATE INDEX tunes_songs_artist ON tunes_songs (artist_id)",
        "CREATE TABLE tunes_playlists (id INTEGER PRIMARY KEY, name TEXT NOT NULL, created REAL NOT NULL, changed REAL NOT NULL,"
        " version INTEGER NOT NULL DEFAULT 1)",
        "CREATE TABLE tunes_entries (playlist INTEGER NOT NULL REFERENCES tunes_playlists (id) ON DELETE CASCADE,"
        " position INTEGER NOT NULL, song INTEGER NOT NULL REFERENCES tunes_songs (id) ON DELETE CASCADE,"
        " PRIMARY KEY (playlist, position)) WITHOUT ROWID",
        "CREATE INDEX tunes_entries_song ON tunes_entries (song)",
        "CREATE TABLE tunes_days (day TEXT NOT NULL, song INTEGER NOT NULL REFERENCES tunes_songs (id) ON DELETE CASCADE,"
        " seconds REAL NOT NULL, plays INTEGER NOT NULL, PRIMARY KEY (day, song)) WITHOUT ROWID",
        "CREATE TABLE tunes_shows (id INTEGER PRIMARY KEY, address TEXT NOT NULL UNIQUE, title TEXT NOT NULL, author TEXT NOT NULL,"
        " about TEXT NOT NULL, link TEXT NOT NULL, picture TEXT NOT NULL, added REAL NOT NULL, checked REAL NOT NULL, problem TEXT NOT NULL DEFAULT '',"
        " speed REAL NOT NULL DEFAULT 1)",
        "CREATE TABLE tunes_episodes (id INTEGER PRIMARY KEY, show INTEGER NOT NULL REFERENCES tunes_shows (id) ON DELETE CASCADE,"
        " guid TEXT NOT NULL, title TEXT NOT NULL, about TEXT NOT NULL, link TEXT NOT NULL, address TEXT NOT NULL, mime TEXT NOT NULL,"
        " size INTEGER NOT NULL, seconds REAL NOT NULL, published REAL NOT NULL, added REAL NOT NULL, chapters TEXT NOT NULL DEFAULT '',"
        " file TEXT NOT NULL DEFAULT '', position REAL NOT NULL DEFAULT 0, done INTEGER NOT NULL DEFAULT 0, heard REAL NOT NULL DEFAULT 0,"
        " UNIQUE (show, guid))",
        "CREATE INDEX tunes_episodes_newest ON tunes_episodes (show, published)",
        "CREATE TABLE tunes_show_days (day TEXT NOT NULL, show INTEGER NOT NULL REFERENCES tunes_shows (id) ON DELETE CASCADE,"
        " seconds REAL NOT NULL, PRIMARY KEY (day, show)) WITHOUT ROWID",
    ),
)
