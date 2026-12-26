# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Data of released versions keeps working. The layouts below are copies and must never change."""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

import pytest

from tests.comics import cbz, choose, works
from tests.conftest import booru_of
from tests.helpers import FakeWeb, finish
from veil.addons.cards.addon import CardsAddon
from veil.addons.drop.addon import DropAddon
from veil.addons.editor.addon import EditorAddon
from veil.addons.folio.addon import FolioAddon
from veil.addons.gallery.addon import GalleryAddon
from veil.addons.gallery.choice import Choice
from veil.app import Application
from veil.core.folders import Folders
from veil.security.files import private_folder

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

# What 0.17.0 and 0.19.0 added. 0.18.0 has the layout of 0.17.0.
VERSION_0_19 = """
CREATE TABLE drop_files (id TEXT PRIMARY KEY, name TEXT NOT NULL, size INTEGER NOT NULL, state TEXT NOT
  NULL, created REAL NOT NULL, expires REAL) WITHOUT ROWID;
CREATE TABLE cards_decks (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, key TEXT NOT NULL
  UNIQUE, options TEXT, created REAL NOT NULL);
CREATE TABLE cards_models (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, kind TEXT NOT NULL,
  fields TEXT NOT NULL, templates TEXT NOT NULL, mark TEXT NOT NULL UNIQUE);
CREATE TABLE cards_notes (id INTEGER PRIMARY KEY AUTOINCREMENT, guid TEXT NOT NULL UNIQUE, model INTEGER NOT
  NULL REFERENCES cards_models (id), fields TEXT NOT NULL, html INTEGER NOT NULL, tags TEXT NOT NULL, title
  TEXT NOT NULL, search TEXT NOT NULL, created REAL NOT NULL, changed REAL NOT NULL);
CREATE TABLE cards_cards (id INTEGER PRIMARY KEY AUTOINCREMENT, note INTEGER NOT NULL REFERENCES cards_notes
  (id) ON DELETE CASCADE, deck INTEGER NOT NULL REFERENCES cards_decks (id), number INTEGER NOT NULL,
  position INTEGER NOT NULL, flag INTEGER NOT NULL DEFAULT 0, revision INTEGER NOT NULL DEFAULT 0, state
  INTEGER NOT NULL DEFAULT 0, due REAL NOT NULL DEFAULT 0, step INTEGER NOT NULL DEFAULT 0, days INTEGER NOT
  NULL DEFAULT 0, stability REAL, difficulty REAL, last REAL, reps INTEGER NOT NULL DEFAULT 0, lapses
  INTEGER NOT NULL DEFAULT 0, suspended INTEGER NOT NULL DEFAULT 0, buried REAL NOT NULL DEFAULT 0, UNIQUE
  (note, number));
CREATE INDEX cards_by_deck ON cards_cards (deck, suspended, state, due, buried);
CREATE INDEX cards_by_position ON cards_cards (deck, state, position);
CREATE TABLE cards_reviews (id INTEGER PRIMARY KEY AUTOINCREMENT, card INTEGER NOT NULL, deck INTEGER NOT
  NULL, at REAL NOT NULL, day INTEGER NOT NULL, rating INTEGER NOT NULL, state INTEGER NOT NULL, days
  INTEGER NOT NULL, next INTEGER NOT NULL, took INTEGER NOT NULL, undo TEXT);
CREATE INDEX cards_reviews_by_day ON cards_reviews (day, deck, state, rating);
CREATE INDEX cards_reviews_by_card ON cards_reviews (card);
CREATE TABLE cards_media (id TEXT PRIMARY KEY, name TEXT NOT NULL, key TEXT NOT NULL UNIQUE, type TEXT NOT
  NULL, size INTEGER NOT NULL, sha TEXT NOT NULL, created REAL NOT NULL) WITHOUT ROWID;
CREATE INDEX cards_media_by_sha ON cards_media (sha);
CREATE TABLE cards_uses (note INTEGER NOT NULL, media TEXT NOT NULL, PRIMARY KEY (note, media)) WITHOUT
  ROWID;
CREATE INDEX cards_uses_by_media ON cards_uses (media);
INSERT INTO migrations VALUES ('tool/cards', 1, 0), ('tool/drop', 1, 0);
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
        saved = gallery.index.describe(gallery.index.find(Choice(saved=True)))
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
        assert gallery.index.count() == 2 and len(gallery.index.find(Choice(saved=True))) == 1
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


def test_the_data_of_older_versions_gets_exactly_this_layout(folders: Folders, web: FakeWeb) -> None:
    """What this version makes for a new user is what an update makes from 0.16.0 and 0.19.0."""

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

    def place(name: str) -> Folders:
        old = (folders.data, folders.cache, folders.logs, folders.before)
        return Folders(*(path.with_name(f"{name}-{path.name}") for path in old))

    version_0_16 = VERSION_0_11 + VERSION_0_12 + VERSION_0_13 + VERSION_0_15
    expected = tables(place("new"), "")
    assert tables(folders, version_0_16) == expected
    assert tables(place("later"), version_0_16 + VERSION_0_19) == expected


def test_cards_and_dropped_files_of_0_19_are_kept(folders: Folders, web: FakeWeb, tmp_path: Path) -> None:
    """Folio gets its own tables, and nothing else changes. There is a copy from before the update."""
    folders.create()
    with sqlite3.connect(folders.data / "veil.db") as old:
        old.executescript(VERSION_0_11 + VERSION_0_12 + VERSION_0_13 + VERSION_0_15 + VERSION_0_19)
        old.execute(
            "INSERT INTO drop_files VALUES (?, 'a.txt', 5, 'ready', ?, NULL)", ("c" * 32, time.time())
        )
        old.execute("INSERT INTO cards_decks (name, key, created) VALUES ('Words', 'words', 1)")
    old.close()
    stored = private_folder(folders.files / "drop") / ("c" * 32)
    stored.write_bytes(b"hello")
    shelf = cbz(tmp_path / "comics" / "Moon.cbz").parent
    for _start in (1, 2):
        app = Application(folders, outbound=web.client(), announce=lambda code: None)
        try:
            drop, cards, folio = (app.addons.addons[name] for name in ("drop", "cards", "folio"))
            assert isinstance(drop, DropAddon) and isinstance(cards, CardsAddon)
            assert isinstance(folio, FolioAddon)
            assert [file["name"] for file in drop.store.public()["files"]] == ["a.txt"]
            assert stored.read_bytes() == b"hello"
            assert [deck.name for deck in cards.decks.all()] == ["Words"]
            assert folio.context.settings.get("extensions") is False
            choose(folio, shelf)
            assert list(works(folio)) == ["Moon"]
        finally:
            app.close()
    (backup,) = folders.data.rglob("veil-*-before-update.db")
    with sqlite3.connect(backup) as before:
        assert not before.execute("SELECT 1 FROM sqlite_master WHERE name LIKE 'folio_%'").fetchall()
        assert before.execute("SELECT name FROM cards_decks").fetchall() == [("Words",)]
    before.close()


def test_what_folio_stores_goes_with_the_rest(folders: Folders, web: FakeWeb) -> None:
    """Updates copy no comics, and an uninstall that deletes the data also deletes them. See Folders.files."""
    app = Application(folders, outbound=web.client(), announce=lambda code: None)
    try:
        context = app.addons.addons["folio"].context
        assert context.storage.is_relative_to(folders.files.resolve())
        assert context.cache.is_relative_to(folders.cache.resolve())
    finally:
        app.close()
