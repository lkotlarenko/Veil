# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The database of a backup: what goes into it, and how a new one is made from it."""

from __future__ import annotations

import json
import shutil
import sqlite3
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from contextlib import closing
from pathlib import Path
from typing import Any

from veil.core.backup.archive import Damaged
from veil.core.backup.contents import EVERY_ROW
from veil.core.database import Database, DatabaseError, Migration
from veil.core.errors import Problem
from veil.core.jobs import Job
from veil.core.packaged import part_command
from veil.core.process import ProcessError, run
from veil.core.themes import check_theme

Steps = Mapping[str, Sequence[Migration]]
MEMORY = 1024**3
TIMEOUT = 1800.0
_WORKER = Path(__file__).with_name("copy_worker.py")
_MIGRATIONS = "migrations"
ROUNDS = 20


def _quoted(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def strip(path: Path, tables: Iterable[str]) -> None:
    """Empty these tables of a copy of the database, so that nothing of them stays in the file."""
    with closing(sqlite3.connect(path, isolation_level=None)) as database:
        database.execute("PRAGMA journal_mode = DELETE")
        database.execute("PRAGMA secure_delete = ON")
        database.execute("PRAGMA foreign_keys = OFF")
        # The copy is thrown away if anything goes wrong, so nothing has to wait for the disk.
        database.execute("PRAGMA synchronous = OFF")
        there = {row[0] for row in database.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        database.execute("BEGIN")
        for table in sorted(there & set(tables)):
            database.execute(f"DELETE FROM {_quoted(table)}")  # noqa: S608 - quoted names
        database.execute("COMMIT")
        database.execute("VACUUM")


def _ask(job: Job, task: dict[str, Any]) -> dict[str, Any]:
    """Let the helper look into the database of a backup."""
    program, *options = part_command(_WORKER, ["-I", "-S", "-B", "-X", "utf8"])
    withdraw: list[Callable[[], None]] = []
    try:
        result = run(
            Path(program), options, timeout=TIMEOUT, folder=job.folder, data=json.dumps(task).encode() + b"\n",
            polite=True, memory=MEMORY, on_start=lambda process: withdraw.append(job.on_stop(process.stop)),
        )  # fmt: skip
        answer = json.loads(result.output)
    except (ProcessError, ValueError) as exc:
        job.check()
        raise Damaged from exc
    finally:
        for action in withdraw:
            action()
    job.check()
    if not isinstance(answer, dict) or "problem" in answer:
        raise Damaged
    return answer


def _columns(database: sqlite3.Connection) -> dict[str, list[str]]:
    names = [
        row[0]
        for row in database.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        )
    ]
    return {
        name: [row[1] for row in database.execute(f"PRAGMA table_info({_quoted(name)})")] for name in names
    }


def rebuild(job: Job, source: Path, target: Path, steps: Steps, left_out: Collection[str]) -> None:
    """Make a new database with the tables of the version that wrote the backup, fill it, and bring it up to date.

    The new file is made by Veil. Only rows come from the backup, never its tables, views, triggers or indexes.
    """
    said = _ask(job, {"source": str(source)}).get("versions")
    if not isinstance(said, dict) or not all(type(number) is int and number > 0 for number in said.values()):
        raise Damaged
    before = {name: int(number) for name, number in said.items() if name in steps}
    if not before or "settings" not in before:
        raise Damaged
    if any(number > len(steps[name]) for name, number in before.items()):
        raise Problem("This backup was made by a newer version of Veil. Update Veil first.")
    try:
        with closing(Database(target)) as database:
            database.migrate({name: steps[name][:number] for name, number in before.items()})
        with closing(sqlite3.connect(target, isolation_level=None)) as plain:
            plain.execute("PRAGMA journal_mode = DELETE")
            columns = _columns(plain)
        tables = {
            name: found for name, found in columns.items() if name != _MIGRATIONS and name not in left_out
        }
        _ask(job, {"source": str(source), "target": str(target), "tables": tables})
        job.check()
        with closing(Database(target)) as database:
            database.migrate(dict(steps))
            for table in set(left_out) & set(columns):
                database.write(f"DELETE FROM {_quoted(table)}")  # noqa: S608 - quoted names
            if database.read("PRAGMA integrity_check(1)")[0][0] != "ok":
                raise Damaged
    except (DatabaseError, sqlite3.Error) as exc:
        raise Damaged from exc
    finally:
        shutil.rmtree(target.parent / "backups", ignore_errors=True)  # The usual copy before an update.


def finish(
    target: Path,
    here: Path,
    stays: Mapping[str, str],
    own_rows: Mapping[str, str],
    sealed: Mapping[str, bytes],
) -> None:
    """Complete a new database with what belongs to this computer, and with the secrets of the backup.

    ``stays`` are tables that keep only rows from ``here``, and the condition for these. Of the tables in ``own_rows``,
    the rows with this condition come from here, and all others stay.
    """
    with closing(sqlite3.connect(target, isolation_level=None)) as database:
        database.execute("PRAGMA foreign_keys = OFF")
        database.execute("PRAGMA secure_delete = ON")
        database.execute("ATTACH DATABASE ? AS here", (str(here),))
        columns = _columns(database)
        database.execute("BEGIN")
        database.execute("DELETE FROM main.secrets")
        database.executemany("INSERT INTO main.secrets VALUES (?, ?)", sorted(sealed.items()))
        for table, condition in [*stays.items(), *own_rows.items()]:
            if table not in columns:
                continue
            name, names = _quoted(table), ", ".join(map(_quoted, columns[table]))
            old = EVERY_ROW if table in stays else condition
            database.execute(f"DELETE FROM main.{name} WHERE {old}")  # noqa: S608 - fixed names and conditions
            fill = f"INSERT INTO main.{name} ({names}) SELECT {names} FROM here.{name} WHERE {condition}"  # noqa: S608
            database.execute(fill)
        _remove_unreadable(database)
        # A row that points to something that stayed behind would only be in the way.
        for _ in range(ROUNDS):
            broken = {
                (row[0], row[1]) for row in database.execute("PRAGMA foreign_key_check") if row[1] is not None
            }
            for table, number in broken:
                database.execute(f"DELETE FROM main.{_quoted(table)} WHERE rowid = ?", (number,))  # noqa: S608
            if not broken:
                break
        database.execute("COMMIT")
        database.execute("DETACH DATABASE here")
        database.execute("VACUUM")


def _remove_unreadable(database: sqlite3.Connection) -> None:
    """Everything that Veil reads at its start has to be readable."""
    for table, column in (
        ("settings", "value"),
        ("themes", "theme"),
        ("services", "config"),
        ("navigation", "choices"),
        ("home", "choices"),
    ):
        database.execute(f"DELETE FROM main.{table} WHERE NOT json_valid({column})")  # noqa: S608 - fixed names
    for number, theme in database.execute("SELECT id, theme FROM main.themes").fetchall():
        try:
            check_theme(json.loads(theme))
        except ValueError:
            database.execute("DELETE FROM main.themes WHERE id = ?", (number,))
    database.execute("DELETE FROM main.services WHERE json_type(config) <> 'object'")
