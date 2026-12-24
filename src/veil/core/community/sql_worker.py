# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Works on the database of one addon by other people, in a process of its own. See core/workers.py for the protocol.

The SQL comes from the addon, so it is not trusted. SQLite asks ``_guard`` about everything that a statement
wants to do. Only the tables of this one file are allowed: no other files, no settings of SQLite, no extensions
and no virtual tables. Time, memory, the size of the file and the length of an answer have limits. This file
imports nothing of Veil.
"""

from __future__ import annotations

import base64
import json
import sqlite3
import sys
import time
from pathlib import Path
from typing import Any

MAX_SIZE = 500 * 1024**2
MAX_ROWS = 10_000
MAX_ANSWER = 16 * 1024**2
MAX_VALUE = 8 * 1024**2
MAX_SQL = 100_000
SECONDS = 10.0
BUSY = 5.0
PAGE = 4096
DEFENSIVE = 1010  # The number of this switch in SQLite. Python has a name for it since 3.12.
_BYTES = "$bytes"

_READS = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_RECURSIVE}
_CHANGES = {
    sqlite3.SQLITE_INSERT, sqlite3.SQLITE_UPDATE, sqlite3.SQLITE_DELETE, sqlite3.SQLITE_REINDEX, sqlite3.SQLITE_ANALYZE,
    sqlite3.SQLITE_CREATE_INDEX, sqlite3.SQLITE_CREATE_TABLE, sqlite3.SQLITE_CREATE_TRIGGER, sqlite3.SQLITE_CREATE_VIEW,
    sqlite3.SQLITE_CREATE_TEMP_INDEX, sqlite3.SQLITE_CREATE_TEMP_TABLE, sqlite3.SQLITE_CREATE_TEMP_TRIGGER,
    sqlite3.SQLITE_CREATE_TEMP_VIEW, sqlite3.SQLITE_DROP_INDEX, sqlite3.SQLITE_DROP_TABLE, sqlite3.SQLITE_DROP_TRIGGER,
    sqlite3.SQLITE_DROP_VIEW, sqlite3.SQLITE_DROP_TEMP_INDEX, sqlite3.SQLITE_DROP_TEMP_TABLE,
    sqlite3.SQLITE_DROP_TEMP_TRIGGER, sqlite3.SQLITE_DROP_TEMP_VIEW, sqlite3.SQLITE_ALTER_TABLE,
}  # fmt: skip
# Everything that only calculates. Functions that load code or read files are not in the list.
_CALCULATES = (
    "abs avg changes char coalesce concat concat_ws count cume_dist date datetime dense_rank first_value format glob"
    " group_concat hex ifnull iif instr julianday json json_array json_array_length json_error_position json_extract"
    " json_group_array json_group_object json_insert json_object json_patch json_pretty json_quote json_remove json_replace"
    " json_set json_type json_valid -> ->> lag last_insert_rowid last_value lead length like likelihood likely lower ltrim max"
    " min nth_value ntile nullif octet_length percent_rank printf quote random randomblob rank replace round row_number"
    " rtrim sign soundex sqlite_version strftime string_agg substr substring subsec sum time timediff total total_changes"
    " trim typeof unhex unicode unixepoch unlikely upper zeroblob acos acosh asin asinh atan atan2 atanh ceil ceiling cos"
    " cosh degrees exp floor ln log log10 log2 mod pi pow power radians sin sinh sqrt tan tanh trunc"
    # ALTER TABLE uses these by itself. SQLite lets nobody else call them.
    " sqlite_rename_table sqlite_rename_column sqlite_rename_test sqlite_rename_quotefix sqlite_drop_column sqlite_fail"
    " sqlite_add_constraint sqlite_drop_constraint sqlite_find_constraint"
)
_FUNCTIONS = frozenset(_CALCULATES.split())
# Questions about the own tables, and a delay of checks that a step may need.
_PRAGMAS = frozenset("table_info table_xinfo table_list index_list index_info index_xinfo foreign_key_list foreign_key_check defer_foreign_keys".split())  # fmt: skip  # noqa: SIM905 - easier to read
# Of the tables that belong to SQLite, only these are about the own data.
_TABLES = frozenset("sqlite_master sqlite_schema sqlite_temp_master sqlite_temp_schema sqlite_sequence sqlite_stat1 sqlite_stat4".split())  # fmt: skip  # noqa: SIM905 - easier to read
_LIMITS = {
    sqlite3.SQLITE_LIMIT_LENGTH: MAX_VALUE, sqlite3.SQLITE_LIMIT_SQL_LENGTH: MAX_SQL, sqlite3.SQLITE_LIMIT_COLUMN: 500,
    sqlite3.SQLITE_LIMIT_EXPR_DEPTH: 200, sqlite3.SQLITE_LIMIT_COMPOUND_SELECT: 50, sqlite3.SQLITE_LIMIT_ATTACHED: 0,
    sqlite3.SQLITE_LIMIT_FUNCTION_ARG: 50, sqlite3.SQLITE_LIMIT_LIKE_PATTERN_LENGTH: 1000,
    sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER: 1000, sqlite3.SQLITE_LIMIT_TRIGGER_DEPTH: 20, sqlite3.SQLITE_LIMIT_WORKER_THREADS: 0,
}  # fmt: skip


class Refused(Exception):
    """Something that the addon must hear. The text is for its author."""


def limit_resources(memory: int) -> None:
    """Let the system end this process if it needs too much. Windows does this from outside."""
    if sys.platform == "win32":
        return
    import resource

    for kind, value in ((resource.RLIMIT_AS, memory), (resource.RLIMIT_CORE, 0), (resource.RLIMIT_FSIZE, 2 * MAX_SIZE)):  # fmt: skip
        try:
            resource.setrlimit(kind, (value, value))
        except (OSError, ValueError):
            pass  # macOS does not support every limit.


def _guard(action: int, first: str | None, second: str | None, place: str | None, inner: str | None) -> int:
    if action == sqlite3.SQLITE_READ:
        inner_table = (first or "").lower().startswith(("sqlite_", "dbstat")) and (
            first or ""
        ).lower() not in _TABLES
        return sqlite3.SQLITE_DENY if inner_table else sqlite3.SQLITE_OK
    if action in _READS:
        return sqlite3.SQLITE_OK
    if action in _CHANGES:
        # The table that describes all others can only be changed by statements that create something.
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_FUNCTION and (second or "").lower() in _FUNCTIONS:
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_PRAGMA and (first or "").lower() in _PRAGMAS:
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


class Work:
    """One connection for one question. Everything in it happens completely or not at all."""

    def __init__(self, path: str, room: int = MAX_SIZE) -> None:
        """``room`` is how many bytes the file may grow. Without any, reading and deleting still work."""
        self._end = time.monotonic() + SECONDS
        self._base = sqlite3.connect(path, timeout=BUSY, isolation_level=None)
        for limit, value in _LIMITS.items():
            self._base.setlimit(limit, value)
        if hasattr(self._base, "setconfig"):  # Since Python 3.12.
            self._base.setconfig(DEFENSIVE, True)
        for pragma in (
            "trusted_schema = OFF", "cell_size_check = ON", "mmap_size = 0", "cache_size = -8192", "temp_store = MEMORY",
            "foreign_keys = ON", "secure_delete = ON", "journal_mode = DELETE",
        ):  # fmt: skip
            self._base.execute(f"PRAGMA {pragma}")
        pages = int(self._base.execute("PRAGMA page_count").fetchone()[0])
        self._base.execute(f"PRAGMA max_page_count = {max(1, min(MAX_SIZE // PAGE, pages + room // PAGE))}")
        self._base.set_progress_handler(lambda: time.monotonic() > self._end, 10_000)

    def __enter__(self) -> Work:
        self._base.execute("BEGIN IMMEDIATE")
        return self

    def __exit__(self, kind: object, *_: object) -> None:
        self._base.set_authorizer(None)
        try:
            if self._base.in_transaction:
                self._base.execute("ROLLBACK" if kind else "COMMIT")
        finally:
            self._base.close()

    @property
    def step(self) -> int:
        return int(self._base.execute("PRAGMA user_version").fetchone()[0])

    @step.setter
    def step(self, number: int) -> None:
        self._base.set_authorizer(None)
        self._base.execute(f"PRAGMA user_version = {int(number)}")

    def run(self, statement: object, values: object, room: int) -> dict[str, Any]:
        """Run one statement of the addon. ``room`` is how long its answer may be."""
        if not isinstance(statement, str) or not isinstance(values, list):
            raise Refused("A question for the database is a text with SQL and a list of values.")
        self._base.set_authorizer(_guard)
        before = self._base.total_changes
        try:
            found = self._base.execute(statement, [_value(item) for item in values])
            names = [column[0] for column in found.description or ()]
            rows: list[dict[str, Any]] = []
            size = 0
            for row in found:
                clean = {name: _plain(value) for name, value in zip(names, row, strict=True)}
                size += len(json.dumps(clean))
                if len(rows) >= MAX_ROWS or size > room:
                    raise Refused(f"This answer is too long. Ask for less with LIMIT, up to {MAX_ROWS} rows and 16 MB at once.")  # fmt: skip
                rows.append(clean)
        except sqlite3.Error as exc:
            raise Refused(self._explain(exc)) from exc
        except (OverflowError, UnicodeError) as exc:
            raise Refused("One of the values cannot be stored.") from exc
        return {
            "rows": rows,
            "changes": self._base.total_changes - before,
            "last_id": found.lastrowid or 0,
            "size": size,
        }

    def _explain(self, exc: sqlite3.Error) -> str:
        text = str(exc)
        if time.monotonic() > self._end:
            return "The database needed too long. Ask for less at once, or add an index."
        if "not authorized" in text or "prohibited" in text or "authorization" in text:
            return "This SQL is not allowed for addons. The guide lists what is."
        if "full" in text:
            return "There is no room left for the database of this addon. Delete something first."
        return f"The database says: {text[:200]}"


def _value(item: object) -> object:
    if isinstance(item, bool):
        return int(item)
    if item is None or isinstance(item, int | float | str):
        return item
    if isinstance(item, dict) and set(item) == {_BYTES} and isinstance(item[_BYTES], str):
        try:
            return base64.b64decode(item[_BYTES], validate=True)
        except ValueError as exc:
            raise Refused("One of the values cannot be stored.") from exc
    raise Refused("Values are texts, numbers, bytes, true, false or null.")


def _plain(value: object) -> object:
    if isinstance(value, bytes):
        return {_BYTES: base64.b64encode(value).decode("ascii")}
    # JSON has no sign for these.
    if isinstance(value, float) and (value != value or value in (float("inf"), float("-inf"))):
        return None
    return value


def split(text: str) -> list[str]:
    """Cut a file with SQL into its statements."""
    found, waiting = [], ""
    for part in text.replace("\r\n", "\n").split(";")[:-1]:
        waiting += part + ";"
        if sqlite3.complete_statement(waiting):
            found.append(waiting)
            waiting = ""
    rest = waiting + text.replace("\r\n", "\n").rpartition(";")[2]
    if any(line.strip() and not line.strip().startswith("--") for line in rest.split("\n")):
        raise Refused("A statement in one of the steps does not end with a semicolon.")
    return found


def bring_up_to_date(work: Work, steps: list[str]) -> int:
    """Do the steps that are missing. Return how many there were before."""
    done = work.step
    if done > len(steps):
        raise Refused("The saved data comes from a newer version of this addon. Update it first.")
    for number, text in enumerate(steps[done:], start=done + 1):
        for statement in split(text):
            try:
                work.run(statement, [], MAX_ANSWER)
            except Refused as exc:
                raise Refused(f"Step {number} of its database does not work. {exc}") from exc
    if done < len(steps):
        work.step = len(steps)
    return done


def answer(task: dict[str, Any]) -> dict[str, Any]:
    path = Path(task["path"])
    if "copy" in task:  # A copy that is whole, even if somebody writes at the same time.
        source = sqlite3.connect(f"{path.as_uri()}?mode=rw", uri=True, timeout=BUSY)
        target = sqlite3.connect(task["copy"])
        try:
            source.backup(target)
        finally:
            target.close()
            source.close()
        return {"answer": None}
    with Work(str(path), int(task.get("room", MAX_SIZE))) as work:
        if "steps" in task:
            return {"answer": bring_up_to_date(work, task["steps"])}
        if work.step != task["step"]:
            return {"behind": True}
        found: list[dict[str, Any]] = []
        room = MAX_ANSWER
        for statement, values in task["statements"]:
            found.append(work.run(statement, values, room))
            room -= found[-1].pop("size")
        return {"answer": found}


def main() -> None:
    limit_resources(int(sys.argv[1]))
    for line in sys.stdin.buffer:
        try:
            result = answer(json.loads(line))
        except Refused as exc:
            result = {"problem": str(exc)}
        except sqlite3.OperationalError as exc:
            busy = "locked" in str(exc)
            result = {"problem": "The database of this addon is busy. Please try again." if busy else "The database of this addon cannot be opened."}  # fmt: skip
        except sqlite3.Error:
            result = {"problem": "The database of this addon is damaged."}
        except MemoryError:
            result = {"problem": "The database needed too much memory. Ask for less at once."}
        data = json.dumps(result).encode()
        sys.stdout.buffer.write(len(data).to_bytes(4, "big") + data)
        sys.stdout.buffer.flush()


if __name__ == "__main__":
    main()
