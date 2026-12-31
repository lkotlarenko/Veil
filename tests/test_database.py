# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
from __future__ import annotations

import os
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from veil.core.database import MAX_BACKUPS, Database, DatabaseError, Migration
from veil.core.errors import Problem

ONE: Migration = ("CREATE TABLE things (name TEXT)", "INSERT INTO things VALUES ('first')")
TWO: Migration = ("ALTER TABLE things ADD COLUMN size INTEGER DEFAULT 7",)


def test_updates_run_once_and_make_a_backup_first(tmp_path: Path) -> None:
    path = tmp_path / "veil.db"
    database = Database(path)
    database.migrate({"a": [ONE]})
    assert not (tmp_path / "backups").exists(), "a new database needs no backup"
    database.migrate({"a": [ONE]})
    database.close()

    database = Database(path)
    database.migrate({"a": [ONE, TWO], "b": [("CREATE TABLE others (name TEXT)",)]})
    assert [tuple(row) for row in database.read("SELECT * FROM things")] == [("first", 7)]
    database.close()
    (backup,) = (tmp_path / "backups").iterdir()
    with sqlite3.connect(backup) as old:
        assert old.execute("SELECT * FROM things").fetchall() == [("first",)]
    old.close()
    if os.name == "posix":
        assert all(file.stat().st_mode & 0o077 == 0 for file in (path, backup))


def test_a_failed_update_changes_nothing(tmp_path: Path) -> None:
    database = Database(tmp_path / "veil.db")
    database.migrate({"a": [ONE]})
    with pytest.raises(sqlite3.Error):
        database.migrate({"a": [ONE, TWO, ("THIS IS NOT SQL",)]})
    assert [tuple(row) for row in database.read("SELECT * FROM things")] == [("first",)]
    database.migrate({"a": [ONE, TWO]})
    assert database.read("SELECT size FROM things")[0]["size"] == 7
    database.close()


def test_an_older_veil_refuses_newer_data(tmp_path: Path) -> None:
    database = Database(tmp_path / "veil.db")
    database.migrate({"a": [ONE, TWO]})
    with pytest.raises(DatabaseError, match="newer version"):
        database.migrate({"a": [ONE]})
    database.close()


def test_a_damaged_database_is_reported_and_kept(tmp_path: Path) -> None:
    path = tmp_path / "veil.db"
    path.write_bytes(b"this is no database" * 100)
    with pytest.raises(DatabaseError, match="damaged"):
        Database(path)
    assert path.read_bytes().startswith(b"this is no database")


def test_only_the_newest_backups_are_kept(tmp_path: Path) -> None:
    database = Database(tmp_path / "veil.db")
    made = [database.backup("test") for _ in range(MAX_BACKUPS + 3)]
    assert sorted((tmp_path / "backups").iterdir()) == sorted(made[-MAX_BACKUPS:])
    database.close()


def test_transactions_are_undone_as_a_whole(tmp_path: Path) -> None:
    database = Database(tmp_path / "veil.db")
    database.migrate({"a": [ONE]})
    with pytest.raises(RuntimeError), database.transaction():
        database.write("INSERT INTO things VALUES ('second')")
        with database.transaction():
            database.write("INSERT INTO things VALUES ('third')")
        raise RuntimeError
    assert len(database.read("SELECT * FROM things")) == 1
    database.close()


def test_a_number_that_is_too_large_is_explained(tmp_path: Path) -> None:
    database = Database(tmp_path / "veil.db")
    for ask in (database.read, database.write):
        with pytest.raises(Problem) as caught:
            ask("SELECT ?", 2**63)
        assert caught.value.status == 404
    database.close()


def test_a_loss_of_power_never_damages_the_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The other tests switch this off, because it takes time."""
    monkeypatch.undo()
    with closing(Database(tmp_path / "a.db")) as database:
        assert database.read("PRAGMA synchronous")[0][0] == 1  # Normal, together with the journal below.
        assert database.read("PRAGMA journal_mode")[0][0] == "wal"
