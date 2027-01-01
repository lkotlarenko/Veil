# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The tables of the Gallery. Released migrations never change."""

from __future__ import annotations

from veil.core.database import Migration

# Things from the web that are only a link have this folder. No real folder ever gets the number 0.
WEB = 0

SAVED: Migration = (
    "CREATE TABLE gallery_saved (relative TEXT PRIMARY KEY, created REAL NOT NULL) WITHOUT ROWID",
)
INDEX: Migration = (
    "CREATE TABLE gallery_folders (id INTEGER PRIMARY KEY, path TEXT NOT NULL UNIQUE)",
    "CREATE TABLE gallery_media (id INTEGER PRIMARY KEY AUTOINCREMENT, folder INTEGER NOT NULL,"
    " relative TEXT NOT NULL, directory TEXT NOT NULL, sort_name TEXT NOT NULL, search TEXT NOT NULL,"
    " mime TEXT NOT NULL, size INTEGER NOT NULL, modified REAL NOT NULL, broken INTEGER NOT NULL DEFAULT 0,"
    " UNIQUE (folder, relative))",
    "CREATE INDEX gallery_by_directory ON gallery_media (folder, directory)",
    "CREATE INDEX gallery_by_time ON gallery_media (modified)",
    # Take over the one folder and the saved files of 0.12.0 and older.
    "INSERT INTO gallery_folders (path) SELECT json_extract(value, '$') FROM settings"
    " WHERE owner = 'gallery' AND name = 'folder' AND json_extract(value, '$') <> ''",
    "INSERT INTO settings SELECT 'gallery', 'folders', json_array(path) FROM gallery_folders",
    "DELETE FROM settings WHERE owner = 'gallery' AND name IN ('folder', 'name')",
    "ALTER TABLE gallery_saved RENAME TO gallery_saved_old",
    "CREATE TABLE gallery_saved (folder INTEGER NOT NULL, relative TEXT NOT NULL, created REAL NOT NULL,"
    " PRIMARY KEY (folder, relative)) WITHOUT ROWID",
    "INSERT INTO gallery_saved SELECT id, relative, created FROM gallery_saved_old, gallery_folders",
    "DROP TABLE gallery_saved_old",
)
# What people add to their files is kept here and never written into the files. It belongs to a folder and a
# place in it, so it is still there after a drive was away for a while.
LIBRARY: Migration = (
    "ALTER TABLE gallery_media ADD COLUMN width INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE gallery_media ADD COLUMN height INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE gallery_media ADD COLUMN looked INTEGER NOT NULL DEFAULT 0",
    "CREATE TABLE gallery_stars (folder INTEGER NOT NULL, relative TEXT NOT NULL, stars INTEGER NOT NULL,"
    " PRIMARY KEY (folder, relative)) WITHOUT ROWID",
    "CREATE TABLE gallery_tags (folder INTEGER NOT NULL, relative TEXT NOT NULL, tag TEXT NOT NULL,"
    " PRIMARY KEY (folder, relative, tag)) WITHOUT ROWID",
    "CREATE INDEX gallery_by_tag ON gallery_tags (tag)",
    "CREATE TABLE gallery_albums (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE COLLATE NOCASE,"
    " created REAL NOT NULL)",
    "CREATE TABLE gallery_album_files (album INTEGER NOT NULL REFERENCES gallery_albums (id) ON DELETE CASCADE,"
    " folder INTEGER NOT NULL, relative TEXT NOT NULL, created REAL NOT NULL,"
    " PRIMARY KEY (album, folder, relative)) WITHOUT ROWID",
    "CREATE TABLE gallery_links (relative TEXT PRIMARY KEY, url TEXT NOT NULL UNIQUE) WITHOUT ROWID",
    "CREATE TABLE gallery_deleted (id TEXT PRIMARY KEY, folder INTEGER NOT NULL, relative TEXT NOT NULL,"
    " size INTEGER NOT NULL, created REAL NOT NULL) WITHOUT ROWID",
)
# Every folder inside of the chosen ones, also an empty one. ``directory`` is its place, '' for the chosen folder itself,
# and ``parent`` the place around it. Pages only know the number. Links from the web have no folders.
PLACES: Migration = (
    "CREATE TABLE gallery_places (id INTEGER PRIMARY KEY AUTOINCREMENT, folder INTEGER NOT NULL, directory TEXT NOT NULL,"
    " parent TEXT, UNIQUE (folder, directory))",
    "CREATE INDEX gallery_by_parent ON gallery_places (folder, parent, directory)",
    # From this alone, the files in a folder and everything below it are counted.
    "CREATE INDEX gallery_by_place ON gallery_media (folder, directory, mime)",
    "DROP INDEX gallery_by_directory",
    "INSERT INTO gallery_places (folder, directory) SELECT id, '' FROM gallery_folders ORDER BY id",
    # The folders of all known files, and the ones around them. rtrim() takes away the last name.
    "WITH RECURSIVE up (folder, directory) AS ("
    " SELECT DISTINCT folder, directory FROM gallery_media WHERE folder IN (SELECT id FROM gallery_folders)"
    " UNION SELECT folder, rtrim(rtrim(directory, replace(directory, '/', '')), '/') FROM up WHERE directory <> '')"
    " INSERT INTO gallery_places (folder, directory, parent)"
    " SELECT folder, directory, rtrim(rtrim(directory, replace(directory, '/', '')), '/') FROM up"
    " WHERE directory <> '' ORDER BY folder, directory",
)
# Whether a picture moves: 0 as long as nobody looked, 1 if it does, 2 if it does not.
MOTION: Migration = (
    "ALTER TABLE gallery_media ADD COLUMN moving INTEGER NOT NULL DEFAULT 0",
    "CREATE INDEX gallery_moving ON gallery_media (folder, directory) WHERE moving = 1",
)
# ``stamp`` is what a folder looked like when it was last read, so that folders without changes need no reading.
# ``complete`` is when all folders in a chosen one were last read. ``drawn`` says that a small picture was made once.
QUICK: Migration = (
    "ALTER TABLE gallery_places ADD COLUMN stamp TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE gallery_folders ADD COLUMN complete REAL NOT NULL DEFAULT 0",
    "ALTER TABLE gallery_media ADD COLUMN drawn INTEGER NOT NULL DEFAULT 0",
    "CREATE INDEX gallery_to_draw ON gallery_media (modified) WHERE drawn = 0 AND broken = 0",
    # Older versions gave up on films when a helper of Veil did not start. They get another chance.
    "UPDATE gallery_media SET broken = 0 WHERE substr(mime, 1, 6) = 'video/'",
)

# How long a video is. NULL as long as nobody looked, and 0 if nobody can tell.
LENGTHS: Migration = ("ALTER TABLE gallery_media ADD COLUMN seconds REAL",)
# When a picture was taken or a film was made, as the camera wrote it. NULL as long as nobody looked, and 0 if it does not say.
TAKEN: Migration = ("ALTER TABLE gallery_media ADD COLUMN taken REAL",)

# ``made`` marks the tags that a model wrote. What somebody took away from them never comes back by itself.
SUGGESTED: Migration = (
    "ALTER TABLE gallery_tags ADD COLUMN made INTEGER NOT NULL DEFAULT 0",
    "CREATE TABLE gallery_refused_tags (folder INTEGER NOT NULL, relative TEXT NOT NULL, tag TEXT NOT NULL,"
    " PRIMARY KEY (folder, relative, tag)) WITHOUT ROWID",
)

# ``gallery_covers`` is the moment of a video that somebody chose for its small picture. ``overview`` says whether there can be a short
# moving preview of it: 0 as long as nobody tried, and 1 if it did not work.
COVERS: Migration = (
    "CREATE TABLE gallery_covers (folder INTEGER NOT NULL, relative TEXT NOT NULL, at REAL NOT NULL,"
    " PRIMARY KEY (folder, relative)) WITHOUT ROWID",
    "ALTER TABLE gallery_media ADD COLUMN overview INTEGER NOT NULL DEFAULT 0",
)

MIGRATIONS: tuple[Migration, ...] = (
    SAVED,
    INDEX,
    LIBRARY,
    PLACES,
    MOTION,
    QUICK,
    LENGTHS,
    TAKEN,
    SUGGESTED,
    COVERS,
)
