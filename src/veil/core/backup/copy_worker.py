# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Copies the rows of a database that somebody else could have made, in a process of its own.

It gets one line of JSON: ``source``, ``target`` and ``tables``, which are the columns of each table. The target has
these tables already, made by Veil. So nothing but plain rows comes over, and a broken file can only end this
process. The answer is ``{"finished": true}`` or ``{"problem": "..."}``. This file imports nothing of Veil.
"""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path
from typing import Any

MEMORY = 1024**3
MAX_VALUE = 64 * 1024**2  # Bytes of one value.


def limit_resources() -> None:
    """Let the system end this process if it needs too much. Windows does this from outside."""
    if sys.platform == "win32":
        return
    import resource

    for kind, value in ((resource.RLIMIT_AS, MEMORY), (resource.RLIMIT_CORE, 0)):
        try:
            resource.setrlimit(kind, (value, value))
        except (OSError, ValueError):
            pass  # macOS does not support every limit.


def quoted(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def versions(source: str) -> dict[str, Any]:
    """Return how far each part of Veil had come."""
    database = open_strange(source)
    rows = database.execute(
        "SELECT component, MAX(number) FROM migrations GROUP BY component LIMIT 1000"
    ).fetchall()
    return {"versions": {str(name): int(number) for name, number in rows}}


def open_strange(source: str) -> sqlite3.Connection:
    database = sqlite3.connect(f"{Path(source).as_uri()}?mode=ro&immutable=1", uri=True, isolation_level=None)
    protect(database)
    return database


def protect(database: sqlite3.Connection) -> None:
    database.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, MAX_VALUE)
    for pragma in ("trusted_schema = OFF", "cell_size_check = ON", "mmap_size = 0", "cache_size = -8192"):
        database.execute(f"PRAGMA {pragma}")


def copy(source: str, target: str, tables: dict[str, list[str]]) -> dict[str, Any]:
    database = sqlite3.connect(Path(target).as_uri(), uri=True, isolation_level=None)
    database.execute("PRAGMA foreign_keys = OFF")
    database.execute("ATTACH DATABASE ? AS old", (f"{Path(source).as_uri()}?mode=ro&immutable=1",))
    protect(database)
    if [row[0] for row in database.execute("PRAGMA old.integrity_check(1)")] != ["ok"]:
        return {"problem": "damaged"}
    # Only real tables. A view or a virtual table could do more than return rows.
    real = {
        name for name, sql in database.execute("SELECT name, sql FROM old.sqlite_master WHERE type = 'table'")
        if isinstance(sql, str) and sql.upper().startswith("CREATE TABLE")
    }  # fmt: skip
    database.execute("BEGIN")
    for table, columns in tables.items():
        if table not in real:
            return {"problem": "damaged"}
        there = [row[1] for row in database.execute(f"PRAGMA old.table_xinfo({quoted(table)})")]
        plain = [row[1] for row in database.execute(f"PRAGMA old.table_info({quoted(table)})")]
        if there != plain or set(there) != set(columns):
            return {"problem": "damaged"}
        names = ", ".join(map(quoted, columns))
        database.execute(f"DELETE FROM main.{quoted(table)}")  # noqa: S608 - quoted names
        fill = f"INSERT INTO main.{quoted(table)} ({names}) SELECT {names} FROM old.{quoted(table)}"  # noqa: S608
        database.execute(fill)
    database.execute("COMMIT")
    database.close()
    return {"finished": True}


def main() -> None:
    limit_resources()
    task = json.loads(sys.stdin.readline())
    try:
        answer = (
            copy(task["source"], task["target"], task["tables"])
            if "tables" in task
            else versions(task["source"])
        )
    except (sqlite3.Error, ValueError, TypeError, OverflowError, MemoryError):
        answer = {"problem": "damaged"}
    sys.stdout.write(json.dumps(answer) + "\n")


if __name__ == "__main__":
    main()
