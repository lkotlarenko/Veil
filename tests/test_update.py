# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Data of released versions keeps working. The layouts below are copies and must never change."""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

import pytest

from tests.conftest import booru_of
from tests.helpers import FakeWeb, finish
from veil.addons.drop.addon import DropAddon
from veil.addons.editor.addon import EditorAddon
from veil.addons.gallery.addon import GalleryAddon
from veil.app import Application
from veil.core.folders import Folders

VERSION_0_11 = """
CREATE TABLE migrations (component TEXT, number INTEGER, applied_at REAL, PRIMARY KEY (component, number));
INSERT INTO migrations VALUES ('secrets', 1, 0), ('settings', 1, 0), ('jobs', 1, 0), ('tool/booru', 1, 0);
CREATE TABLE secrets (name TEXT PRIMARY KEY, sealed BLOB NOT NULL) WITHOUT ROWID;
CREATE TABLE vault (id TEXT PRIMARY KEY, keeper TEXT NOT NULL, sealed BLOB NOT NULL);
CREATE TABLE settings (owner TEXT NOT NULL, name TEXT NOT NULL, value TEXT NOT NULL,
  PRIMARY KEY (owner, name)) WITHOUT ROWID;
CREATE TABLE jobs (id TEXT PRIMARY KEY, tool TEXT NOT NULL, kind TEXT NOT NULL, title TEXT NOT NULL,
  state TEXT NOT NULL, params TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
  done INTEGER NOT NULL DEFAULT 0, total INTEGER NOT NULL DEFAULT 0, result TEXT NOT NULL DEFAULT '{}',
  file TEXT NOT NULL DEFAULT '', size INTEGER NOT NULL DEFAULT 0, error TEXT NOT NULL DEFAULT '',
  created REAL NOT NULL, finished REAL, expires REAL);
CREATE INDEX jobs_by_state ON jobs (state, created);
CREATE TABLE booru_sources (id TEXT PRIMARY KEY, alias TEXT NOT NULL, source_url TEXT NOT NULL,
  source_img_path TEXT NOT NULL, api TEXT NOT NULL DEFAULT '', api_host TEXT NOT NULL DEFAULT '',
  api_requires_key INTEGER NOT NULL DEFAULT 0, enabled INTEGER NOT NULL DEFAULT 1) WITHOUT ROWID;
"""

# What 0.12.0 added.
VERSION_0_12 = """
ALTER TABLE jobs RENAME COLUMN tool TO addon;
CREATE TABLE gallery_saved (relative TEXT PRIMARY KEY, created REAL NOT NULL) WITHOUT ROWID;
CREATE TABLE booru_saved (source TEXT NOT NULL, url TEXT NOT NULL, item TEXT NOT NULL,
  created REAL NOT NULL, PRIMARY KEY (source, url)) WITHOUT ROWID;
CREATE TABLE booru_pinned (source TEXT NOT NULL, tags TEXT NOT NULL, created REAL NOT NULL,
  PRIMARY KEY (source, tags)) WITHOUT ROWID;
CREATE TABLE booru_avoid (source TEXT PRIMARY KEY, tags TEXT NOT NULL) WITHOUT ROWID;
INSERT INTO migrations VALUES ('jobs', 2, 0), ('tool/gallery', 1, 0), ('tool/booru', 2, 0);
"""

# What 0.13.0 added. 0.14.0 has the same layout.
VERSION_0_13 = """
CREATE TABLE gallery_folders (id INTEGER PRIMARY KEY, path TEXT NOT NULL UNIQUE);
CREATE TABLE gallery_media (id INTEGER PRIMARY KEY AUTOINCREMENT, folder INTEGER NOT NULL, relative TEXT NOT NULL,
  directory TEXT NOT NULL, sort_name TEXT NOT NULL, search TEXT NOT NULL, mime TEXT NOT NULL, size INTEGER NOT NULL,
  modified REAL NOT NULL, broken INTEGER NOT NULL DEFAULT 0, UNIQUE (folder, relative));
CREATE INDEX gallery_by_directory ON gallery_media (folder, directory);
CREATE INDEX gallery_by_time ON gallery_media (modified);
DROP TABLE gallery_saved;
CREATE TABLE gallery_saved (folder INTEGER NOT NULL, relative TEXT NOT NULL, created REAL NOT NULL,
  PRIMARY KEY (folder, relative)) WITHOUT ROWID;
INSERT INTO migrations VALUES ('tool/gallery', 2, 0);
"""

# What 0.15.0 added. 0.16.0 has the same layout.
VERSION_0_15 = """
CREATE TABLE editor_presets (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE,
  version INTEGER NOT NULL, recipe TEXT NOT NULL);
INSERT INTO migrations VALUES ('tool/editor', 1, 0);
"""


def test_everything_of_0_11_is_kept(folders: Folders, web: FakeWeb, tmp_path: Path) -> None:
    media = tmp_path / "media"
    media.mkdir()
    (media / "a.jpg").write_bytes(b"picture")
    params = {"name": "mine.zip", "items": [["a.jpg", "a.jpg"]]}
    folders.create()
    with sqlite3.connect(folders.data / "veil.db") as old:
        old.executescript(VERSION_0_11)
        old.execute("INSERT INTO settings VALUES ('gallery', 'folder', ?)", (json.dumps(str(media)),))
        old.execute(
            "INSERT INTO booru_sources (id, alias, source_url, source_img_path) VALUES ('one', 'One',"
            " 'https://one.example/index.php?page=post&s=list&tags=all', 'https://one.example/images/')"
        )
        old.execute(
            "INSERT INTO jobs (id, tool, kind, title, state, params, created) VALUES (?, 'gallery', 'export',"
            " 'Waiting', 'queued', ?, ?)",
            ("a" * 32, json.dumps(params), time.time()),
        )
    old.close()
    app = Application(folders, outbound=web.client(), announce=lambda code: None)
    try:
        app.start()
        job = finish(app.jobs, "a" * 32)
        assert (job.addon, job.state, job.done) == ("gallery", "succeeded", 1)
        sources = booru_of(app).sources.public()
        assert [source["alias"] for source in sources] == ["One"]
    finally:
        app.close()


def test_the_folder_and_saved_files_of_0_12_are_kept(folders: Folders, web: FakeWeb, tmp_path: Path) -> None:
    media = tmp_path / "media"
    (media / "sub").mkdir(parents=True)
    for name in ("a.jpg", "sub/b.jpg", "c.jpg"):
        (media / name).write_bytes(b"picture")
    folders.create()
    with sqlite3.connect(folders.data / "veil.db") as old:
        old.executescript(VERSION_0_11 + VERSION_0_12)
        old.execute("INSERT INTO settings VALUES ('gallery', 'folder', ?)", (json.dumps(str(media)),))
        old.execute("INSERT INTO settings VALUES ('gallery', 'name', '\"Mine\"')")
        old.execute("INSERT INTO gallery_saved VALUES ('a.jpg', 1), ('sub/b.jpg', 2)")
    old.close()
    app = Application(folders, outbound=web.client(), announce=lambda code: None)
    try:
        app.start()
        gallery = app.addons.addons["gallery"]
        assert isinstance(gallery, GalleryAddon)
        assert gallery.context.folders("folders") == [media.resolve()]
        gallery.index.scan(lambda: None, lambda seen: None)
        saved = gallery.index.describe(gallery.index.find(saved=True))
        assert [item["name"] for item in saved if item] == ["b.jpg", "a.jpg"]
        assert gallery.index.count() == 3
    finally:
        app.close()


def test_folders_saved_files_and_tasks_of_0_13_and_0_14_are_kept(
    folders: Folders, web: FakeWeb, tmp_path: Path
) -> None:
    media = [tmp_path / "one", tmp_path / "two"]
    for folder in media:
        folder.mkdir()
        (folder / "a.jpg").write_bytes(b"picture")
    folders.create()
    with sqlite3.connect(folders.data / "veil.db") as old:
        old.executescript(VERSION_0_11 + VERSION_0_12 + VERSION_0_13)
        paths = [str(folder.resolve()) for folder in media]
        old.execute("INSERT INTO settings VALUES ('gallery', 'folders', ?)", (json.dumps(paths),))
        old.executemany("INSERT INTO gallery_folders VALUES (?, ?)", [(1, paths[0]), (2, paths[1])])
        old.execute("INSERT INTO gallery_saved VALUES (2, 'a.jpg', 1)")
        old.execute(
            "INSERT INTO jobs (id, addon, kind, title, state, params, created) VALUES (?, 'gallery', 'export',"
            " 'Waiting', 'queued', ?, ?)",
            ("b" * 32, json.dumps({"name": "mine.zip", "files": [["a.jpg", 2, "a.jpg"]]}), time.time()),
        )
    old.close()
    app = Application(folders, outbound=web.client(), announce=lambda code: None)
    try:
        app.start()
        assert finish(app.jobs, "b" * 32).state == "succeeded"
        gallery = app.addons.addons["gallery"]
        assert isinstance(gallery, GalleryAddon)
        gallery.index.scan(lambda: None, lambda seen: None)
        assert gallery.index.count() == 2 and len(gallery.index.find(saved=True)) == 1
        assert [folder.name for folder in app.addons.addons["compressor"].context.shared.all()] == [
            "one",
            "two",
        ]
        assert app.addons.addons["downloader"].context.settings.get("enabled") is False
    finally:
        app.close()


def test_a_database_of_0_14_gets_a_place_for_presets(folders: Folders, web: FakeWeb) -> None:
    """There is a backup first, and presets are still there after the next start."""
    folders.create()
    with sqlite3.connect(folders.data / "veil.db") as old:
        old.executescript(VERSION_0_11 + VERSION_0_12 + VERSION_0_13)
    old.close()
    for start in (1, 2):
        app = Application(folders, outbound=web.client(), announce=lambda code: None)
        try:
            app.start()
            editor = app.addons.addons["editor"]
            assert isinstance(editor, EditorAddon)
            if start == 1:
                editor.presets.create("Mine", {"contrast": 20})
            own = [(preset["name"], preset["recipe"]) for preset in editor.presets.all() if preset["own"]]
            assert own == [("Mine", {"contrast": 20})]
        finally:
            app.close()
        assert len(list(folders.data.rglob("veil-*-before-update.db"))) == 1


@pytest.mark.parametrize(
    "layout",
    [VERSION_0_11, VERSION_0_11 + VERSION_0_12, VERSION_0_11 + VERSION_0_12 + VERSION_0_13,
     VERSION_0_11 + VERSION_0_12 + VERSION_0_13 + VERSION_0_15],
    ids=["0.11", "0.12", "0.13", "0.16"],
)  # fmt: skip
def test_every_older_version_gets_a_place_for_dropped_files(
    folders: Folders, web: FakeWeb, layout: str
) -> None:
    folders.create()
    with sqlite3.connect(folders.data / "veil.db") as old:
        old.executescript(layout)
        old.execute("INSERT INTO settings VALUES ('veil', 'look_for_updates', 'true')")
    old.close()
    file_id = ""
    for start in (1, 2):
        app = Application(folders, outbound=web.client(), announce=lambda code: None)
        try:
            drop = app.addons.addons["drop"]
            assert isinstance(drop, DropAddon)
            assert (drop.context.settings.get("capacity"), app.settings.get("look_for_updates")) == (2, True)
            if start == 1:
                file_id = drop.store.start("empty.txt", 0)["id"]
                drop.store.finish(file_id)
            assert [file["id"] for file in drop.store.public()["files"]] == [file_id]
        finally:
            app.close()
    (backup,) = folders.data.rglob("veil-*-before-update.db")
    with sqlite3.connect(backup) as before:
        assert not before.execute("SELECT 1 FROM sqlite_master WHERE name = 'drop_files'").fetchall()
    before.close()


def test_the_data_of_0_16_has_exactly_this_layout(folders: Folders, web: FakeWeb) -> None:
    """What this version makes for a new user is what an update makes from 0.16.0."""

    def tables(folder: Folders, layout: str) -> dict[str, list[str]]:
        folder.create()
        if layout:
            with sqlite3.connect(folder.data / "veil.db") as old:
                old.executescript(layout)
            old.close()
        app = Application(folder, outbound=web.client(), announce=lambda code: None)
        try:
            names = [
                row["name"]
                for row in app.database.read("SELECT name FROM sqlite_master WHERE type = 'table'")
            ]
            return {
                name: [row["name"] for row in app.database.read(f"PRAGMA table_info({name})")]
                for name in names
            }
        finally:
            app.close()

    other = Folders(
        *(
            path.with_name(f"new-{path.name}")
            for path in (folders.data, folders.cache, folders.logs, folders.before)
        )
    )
    assert tables(other, "") == tables(folders, VERSION_0_11 + VERSION_0_12 + VERSION_0_13 + VERSION_0_15)
