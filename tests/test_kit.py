# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What addons by other people can keep, send and show since version 1.3 of the kit, and attacks on all of it."""

from __future__ import annotations

import base64
import shutil
import sqlite3
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from tests.community import Repository, allow, ask, install, manifest
from tests.helpers import Browser, FakeWeb
from tests.storage_servers import DAV, S3, Storage
from tests.test_community import send_text, service
from veil.app import Application
from veil.core.community import extras, shelf, sql_worker
from veil.core.community.sql_worker import Refused, split
from veil.core.errors import Problem
from veil.core.manifest import ManifestError, check_manifest
from veil.core.media.checked import check_options
from veil.core.permissions import describe

ONE = "CREATE TABLE notes (id INTEGER PRIMARY KEY, text TEXT NOT NULL, data BLOB);\nCREATE INDEX by_text ON notes (text);"
TWO = "ALTER TABLE notes ADD COLUMN stars INTEGER NOT NULL DEFAULT 0;\nUPDATE notes SET stars = 1 WHERE text LIKE '%;%';\n-- the end;\n"
EVERYTHING = {"database": True, "library": True, "offer_files": ["text", "image"], "keep_files": True, "badge": True, "input_files": True}  # fmt: skip


FREE = {"widget"}  # It checks the names in the description instead of a right.


def about(**changes: Any) -> dict[str, Any]:
    return manifest(**{"permissions": EVERYTHING, "migrations": ["database/1.sql"], "widgets": [{"id": "today", "name": "Today"}], **changes})  # fmt: skip


@pytest.fixture
def shop(web: FakeWeb, veil: Application) -> Repository:
    allow(veil)
    return Repository(web)


@pytest.fixture
def able(shop: Repository, veil: Application) -> str:
    shop.offer(about(), {"database/1.sql": ONE})
    return install(veil)


def sql(browser: Browser, addon: str, *statements: Any) -> Any:
    listed = [[item, []] if isinstance(item, str) else list(item) for item in statements]
    return service(browser, addon, "db.run", statements=listed)


def rows(browser: Browser, addon: str, statement: str, *values: Any) -> Any:
    return sql(browser, addon, (statement, list(values)))["answer"][0]["rows"]


def add(browser: Browser, addon: str, name: str = "a.txt", data: bytes = b"hello") -> dict[str, Any]:
    reply = browser.send("POST", f"/api/addons/{addon}/library?name={name}", data, {"Content-Type": "application/octet-stream"})  # fmt: skip
    return dict(reply.json)


# --- The description ---


@pytest.mark.parametrize(
    ("changes", "said"),
    [
        ({"permissions": {"database": True}}, "at least one step"),
        ({"migrations": ["database/1.sql"]}, "at least one step"),
        ({"permissions": {"database": True}, "migrations": ["../1.sql"]}, "different files"),
        ({"permissions": {"database": True}, "migrations": ["a.sql", "a.sql"]}, "different files"),
        ({"permissions": {"offer_files": ["text"]}}, "need the permission library"),
        ({"permissions": {"library": True, "offer_files": ["backup"]}}, "offer_files"),
        ({"permissions": {"library": True, "offer_files": ["extension"]}}, "offer_files"),
        ({"permissions": {"programs": ["ffmpeg"]}}, "entry_backend"),
        ({"permissions": {"programs": ["deno"]}, "entry_backend": "b.js"}, "can use these programs: ffmpeg"),
        ({"permissions": {"programs": ["bash"]}, "entry_backend": "b.js"}, "can use these programs: ffmpeg"),
        ({"permissions": {"services": True}}, "exactly one setting"),
        ({"settings_schema": [{"name": "at", "kind": "service", "label": "At"}]}, "needs the permission services"),
        ({"gamepad_actions": [{"name": "a", "label": "A", "button": "south"}]}, "one of these buttons"),
        ({"gamepad_actions": [{"name": "a", "label": "A", "button": "west"}, {"name": "b", "label": "B", "button": "west"}]}, "only be there once"),
        ({"permissions": {"folders": ["x"]}}, "does not exist"),
        ({"permissions": {"shared_folders": True}}, "does not exist"),
    ],
)  # fmt: skip
def test_mistakes_in_the_new_parts_are_explained(changes: dict[str, Any], said: str) -> None:
    with pytest.raises(ManifestError, match=said):
        check_manifest(manifest(**changes))


def test_every_right_is_shown_with_its_risk() -> None:
    wanted = {
        **EVERYTHING,
        "services": True,
        "programs": ["ffmpeg"],
        "network": ["*"],
        "storage": True,
        "study_cards": True,
    }
    found = check_manifest(about(permissions=wanted, entry_backend="b.js", settings_schema=[{"name": "at", "kind": "service", "label": "At"}]))  # fmt: skip
    said = describe(found)
    assert len(said) == len(wanted)
    assert {want["risk"] for want in said} == {"low", "some", "high"} and all(
        want["risk_name"] for want in said
    )
    assert [want["title"] for want in said if want["strong"]] == ["Use the whole internet"]
    assert any("veil-addon-hello" in want["text"] for want in said)
    # Each right adds a line of its own, so none of them can hide.
    for right in wanted:
        less = {name: value for name, value in wanted.items() if name != right and not (right == "library" and name in {"offer_files", "keep_files"})}  # fmt: skip
        changes: dict[str, Any] = {"migrations": []} if right == "database" else {}
        if right == "badge":
            changes["widgets"] = []
        if right != "services":
            changes["settings_schema"] = [{"name": "at", "kind": "service", "label": "At"}]
        smaller = check_manifest(about(permissions=less, entry_backend="b.js", **changes))
        assert len(describe(smaller)) == len(less), right
        assert any(want["new"] for want in describe(found, smaller.capabilities)), right


def test_old_descriptions_mean_the_same_as_before() -> None:
    old = check_manifest(manifest(permissions={"network": ["a.example"], "storage": True}))
    assert [want["title"] for want in describe(old)] == ["Use the internet", "Remember things"]
    assert not old.capabilities.library and not old.capabilities.database and not old.migrations


def test_without_the_rights_nothing_works(shop: Repository, veil: Application, browser: Browser) -> None:
    shop.offer(manifest())
    addon = install(veil)
    names = set(veil.addons.addons[addon]._services._functions)  # type: ignore[attr-defined]
    assert len(names) > 25 and names > FREE
    for name in names - FREE:  # Whoever adds something for everybody has to say so here.
        reply = browser.post(f"/api/addons/{addon}/ask", {"service": name, "given": {}})
        assert reply.status == 403 and "no permission" in reply.json["error"], name
    assert service(browser, addon, "widget", name="today", state={"value": "1"})["error"]
    assert browser.post(f"/api/addons/{addon}/library", {}).status == 404
    assert browser.get(f"/api/addons/{addon}/library/{'0' * 32}").status == 404


# --- The database ---


def test_a_database_of_its_own(able: str, browser: Browser, veil: Application) -> None:
    data = base64.b64encode(b"\x00\xff").decode()
    found = sql(browser, able, ("INSERT INTO notes (text, data) VALUES (?, ?)", ["it's; fine", {"$bytes": data}]),
                ("INSERT INTO notes (text) VALUES (?)", ["日本"]), "SELECT text, data FROM notes ORDER BY id")["answer"]  # fmt: skip
    assert [item["changes"] for item in found] == [1, 1, 0] and found[1]["last_id"] == 2
    assert found[2]["rows"] == [
        {"text": "it's; fine", "data": {"$bytes": data}},
        {"text": "日本", "data": None},
    ]
    path = veil.own.guests.places.databases.path(able)
    assert path.stat().st_mode & 0o077 == 0 or sys.platform == "win32"


def test_statements_happen_completely_or_not_at_all(able: str, browser: Browser) -> None:
    said = sql(
        browser, able, "INSERT INTO notes (text) VALUES ('a')", "INSERT INTO notes (text) VALUES (NULL)"
    )
    assert "NOT NULL" in said["error"]
    assert rows(browser, able, "SELECT COUNT(*) AS n FROM notes") == [{"n": 0}]


def test_a_new_version_brings_the_tables_up_to_date(able: str, shop: Repository, veil: Application, browser: Browser) -> None:  # fmt: skip
    sql(browser, able, "INSERT INTO notes (text) VALUES ('a;b')", "INSERT INTO notes (text) VALUES ('c')")
    shop.offer(about(version="1.1.0", migrations=["database/1.sql", "database/2.sql"]), {"database/1.sql": ONE, "database/2.sql": TWO})  # fmt: skip
    install(veil)
    assert rows(browser, able, "SELECT text, stars FROM notes") == [{"text": "a;b", "stars": 1}, {"text": "c", "stars": 0}]  # fmt: skip


def test_a_new_version_with_a_broken_step_changes_nothing(able: str, shop: Repository, veil: Application, browser: Browser) -> None:  # fmt: skip
    """The step only fails with real data, so it is tried with a copy before the new version is used."""
    sql(browser, able, "INSERT INTO notes (text) VALUES ('a')", "INSERT INTO notes (text) VALUES ('a')")
    shop.offer(about(version="1.1.0", migrations=["database/1.sql", "database/2.sql"]),
               {"database/1.sql": ONE, "database/2.sql": "CREATE UNIQUE INDEX once ON notes (text);"})  # fmt: skip
    with pytest.raises(AssertionError, match="Step 2 of its database"):
        install(veil)
    assert veil.addons.addons[able].version == "1.0.0"
    assert rows(browser, able, "SELECT COUNT(*) AS n FROM notes") == [{"n": 2}]
    assert rows(browser, able, "SELECT name FROM sqlite_master WHERE name = 'once'") == []


@pytest.mark.parametrize(
    "steps",
    [
        "ATTACH 'x.db' AS x;",
        "CREATE TABLE a (x)",
        "PRAGMA writable_schema = 1;",
        "CREATE VIRTUAL TABLE v USING fts5(x);",
        "nonsense;",
        "COMMIT;",
    ],
)
def test_steps_that_do_not_work_are_refused_at_once(steps: str, shop: Repository, veil: Application) -> None:
    shop.offer(about(), {"database/1.sql": steps})
    with pytest.raises(AssertionError, match=r"Step 1|semicolon"):
        install(veil)
    assert not veil.own.guests.places.databases.path("x-hello").exists()


def test_steps_are_cut_at_the_right_places() -> None:
    trigger = "CREATE TRIGGER t AFTER INSERT ON a BEGIN INSERT INTO b VALUES (';'); DELETE FROM c; END;"
    assert split(f"CREATE TABLE a (x TEXT DEFAULT ';');\n-- a; b\n{trigger}\n") == [
        "CREATE TABLE a (x TEXT DEFAULT ';');", f"\n-- a; b\n{trigger}"
    ]  # fmt: skip
    with pytest.raises(Refused):
        split("SELECT 1")


# Everything that reaches outside of the one file, or changes how SQLite works.
HOSTILE = [
    "ATTACH '{folder}/other.db' AS other", "ATTACH ':memory:' AS other", "DETACH main", "VACUUM", "VACUUM INTO '{folder}/copy.db'",
    "PRAGMA writable_schema = 1", "PRAGMA journal_mode = WAL", "PRAGMA temp_store_directory = '{folder}'", "PRAGMA user_version = 0",
    "PRAGMA max_page_count = 99999999", "PRAGMA mmap_size = 1000000", "PRAGMA database_list", "SELECT * FROM pragma_database_list",
    "SELECT load_extension('{folder}/x.so')", "SELECT fts3_tokenizer('simple', x'0000000000000000')", "SELECT readfile('/etc/passwd')",
    "SELECT writefile('{folder}/x', 'x')", "SELECT edit('x')", "CREATE VIRTUAL TABLE v USING fts5(x)", "CREATE VIRTUAL TABLE temp.v USING rtree(a, b, c)",
    "SELECT * FROM sqlite_dbpage", "SELECT * FROM dbstat", "UPDATE sqlite_master SET sql = 'x'", "DELETE FROM sqlite_schema",
    "INSERT INTO sqlite_master VALUES ('table', 'x', 'x', 0, 'CREATE TABLE x (y)')", "COMMIT", "ROLLBACK", "BEGIN", "SAVEPOINT x",
    "SELECT 1; ATTACH '{folder}/other.db' AS other", "SELECT sqlite_rename_table('main', 0, 0, 0, 0, 0, 0)",
    "CREATE VIEW v AS SELECT load_extension('x')",
]  # fmt: skip


@pytest.mark.parametrize("statement", HOSTILE)
def test_sql_never_leaves_its_file(statement: str, able: str, browser: Browser, veil: Application, tmp_path: Path) -> None:  # fmt: skip
    rows(browser, able, "SELECT 1")
    folder = veil.own.guests.places.databases.path(able).parent
    before = sorted(path.name for path in folder.iterdir())
    said = sql(browser, able, "INSERT INTO notes (text) VALUES ('before')", statement.format(folder=folder))
    if "answer" not in said:
        assert rows(browser, able, "SELECT * FROM notes") == []  # Nothing of the question happened.
    else:  # A view may be made, but it can never be used.
        assert "error" in sql(browser, able, "SELECT * FROM v")
    assert sorted(path.name for path in folder.iterdir()) == before


def test_a_trigger_has_no_more_rights_than_a_question(able: str, browser: Browser) -> None:
    said = sql(browser, able, "CREATE TRIGGER t AFTER INSERT ON notes BEGIN SELECT load_extension('x'); END", "INSERT INTO notes (text) VALUES ('a')")  # fmt: skip
    assert "error" in said and rows(browser, able, "SELECT * FROM notes") == []


def test_sql_has_limits(able: str, browser: Browser, monkeypatch: pytest.MonkeyPatch) -> None:
    count = "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n{}) SELECT {} FROM n"
    assert "too long" in sql(browser, able, count.format(" WHERE i < 20000", "i"))["error"]
    assert "too long" in sql(browser, able, count.format(" WHERE i < 9000", "hex(zeroblob(2000)) AS x, i"))["error"]  # fmt: skip
    assert "too big" in sql(browser, able, "SELECT zeroblob(100000000)")["error"]
    assert "error" in sql(browser, able, "SELECT " + "x" * 200_000)
    begin = time.monotonic()
    assert "needed too long" in sql(browser, able, count.format("", "MAX(i)"))["error"]
    assert time.monotonic() - begin < 20
    assert rows(browser, able, "SELECT 1 AS one") == [{"one": 1}]  # It still works afterwards.
    for wrong in (None, [], [["SELECT 1"]], ["SELECT 1"], [["SELECT 1", {}]], [[1, []]], [["SELECT ?", [[1]]]], [["SELECT 1", []]] * 1001):  # fmt: skip
        assert "error" in service(browser, able, "db.run", statements=wrong)


def test_a_database_does_not_fill_the_disk(
    able: str, browser: Browser, monkeypatch: pytest.MonkeyPatch
) -> None:
    sql(browser, able, "INSERT INTO notes (text) VALUES ('kept')")
    monkeypatch.setattr(shelf, "_room", lambda folder: 2 * 1024**2)  # The rest is for others.
    big: Any = ("INSERT INTO notes (text, data) VALUES ('x', zeroblob(3000000))", [])
    assert "no room" in sql(browser, able, big)["error"]
    assert rows(browser, able, "SELECT text FROM notes") == [{"text": "kept"}]
    assert sql(browser, able, "DELETE FROM notes")["answer"][0]["changes"] == 1


def test_a_database_has_a_largest_size(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sql_worker, "MAX_SIZE", 1024**2)
    path = str(tmp_path / "a.db")
    sql_worker.answer({"path": path, "steps": [ONE]})
    with pytest.raises(Refused, match="no room"):
        sql_worker.answer({"path": path, "step": 1, "room": 10**9, "statements": [["INSERT INTO notes (text, data) VALUES ('x', zeroblob(2000000))", []]]})  # fmt: skip


def test_all_answers_together_have_a_limit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sql_worker, "MAX_ANSWER", 10_000)
    question = ["SELECT hex(zeroblob(3000)) AS x", []]
    task = {"path": str(tmp_path / "a.db"), "step": 0, "statements": [question]}
    assert len(sql_worker.answer(task)["answer"]) == 1
    with pytest.raises(Refused, match="too long"):
        sql_worker.answer({**task, "statements": [question] * 2})


def test_only_functions_that_calculate_are_allowed(tmp_path: Path) -> None:
    with sql_worker.Work(str(tmp_path / "a.db")) as work:
        for name in ("sqlite_source_id()", "sqlite_compileoption_get(0)", "sqlite_offset(1)"):
            with pytest.raises(Refused):
                work.run(f"SELECT {name}", [], 1000)
        assert work.run("SELECT upper('a') AS a, 9e999 AS b, -9e999 AS c", [], 1000)["rows"] == [{"a": "A", "b": None, "c": None}]  # fmt: skip


def test_two_walls_protect_the_tables_of_sqlite(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Each of them holds without the other one."""
    guard = sql_worker._guard
    assert guard(sqlite3.SQLITE_READ, "sqlite_dbpage", "data", "main", None) == sqlite3.SQLITE_DENY
    assert guard(sqlite3.SQLITE_READ, "DBSTAT", "name", "main", None) == sqlite3.SQLITE_DENY
    assert guard(sqlite3.SQLITE_READ, "sqlite_master", "sql", "main", None) == sqlite3.SQLITE_OK
    if sys.version_info < (3, 12):
        return  # Python can only switch on the second one since then.
    monkeypatch.setattr(sql_worker, "_guard", lambda *_: sqlite3.SQLITE_OK)
    with sql_worker.Work(str(tmp_path / "a.db")) as work:
        work.run("CREATE TABLE a (b)", [], 1000)
        work.run("PRAGMA writable_schema = 1", [], 1000)
        with pytest.raises(Refused, match="may not be modified"):
            work.run("UPDATE sqlite_master SET sql = 'x'", [], 1000)


def test_data_of_a_newer_version_is_left_alone(tmp_path: Path) -> None:
    path = str(tmp_path / "a.db")
    sql_worker.answer({"path": path, "steps": [ONE, TWO]})
    with pytest.raises(Refused, match="newer version"):
        sql_worker.answer({"path": path, "steps": [ONE]})


def test_a_new_version_is_only_tried_if_there_is_room(able: str, browser: Browser, veil: Application, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    sql(browser, able, "INSERT INTO notes (text) VALUES ('kept')")
    monkeypatch.setattr(shelf, "_room", lambda folder: 10_000)
    with pytest.raises(Problem, match="disk space"):
        veil.own.guests.places.databases.check(able, [ONE, TWO], tmp_path)
    assert not list(tmp_path.glob("trial*"))


def test_addons_never_see_the_database_of_each_other(able: str, shop: Repository, veil: Application, browser: Browser) -> None:  # fmt: skip
    sql(browser, able, "INSERT INTO notes (text) VALUES ('mine')")
    shop.offer(about(id="other", name="Other"), {"database/1.sql": ONE})
    other = install(veil, "other")
    assert rows(browser, other, "SELECT * FROM notes") == []


def test_a_damaged_database_is_explained(able: str, browser: Browser, veil: Application) -> None:
    rows(browser, able, "SELECT 1")
    veil.own.guests.places.databases.path(able).write_bytes(b"nonsense" * 1000)
    assert "damaged" in sql(browser, able, "SELECT 1")["error"]


# --- The library ---


def test_a_library_of_its_own(able: str, browser: Browser, veil: Application) -> None:
    first = add(browser, able)
    assert (first["name"], first["kind"], first["size"]) == ("a.txt", "text", 5)
    second = service(browser, able, "library.create", name="b.txt")["answer"]["id"]
    for piece in (b"one ", b"two"):
        service(browser, able, "library.write", id=second, body=base64.b64encode(piece).decode())
    assert service(browser, able, "library.list")["answer"]["total"] == 1  # Only finished files count.
    assert service(browser, able, "library.finish", id=second)["answer"]["size"] == 7
    listed = service(browser, able, "library.list", search="B", kinds=["text"])["answer"]
    assert [file["name"] for file in listed["files"]] == ["b.txt"] and listed["size"] == 12
    found = service(browser, able, "library.read", id=second, start=4, length=3)["answer"]
    assert base64.b64decode(found["body"]) == b"two"
    reply = browser.get(f"/api/addons/{able}/library/{second}")
    assert reply.body == b"one two" and "attachment" in reply.headers["Content-Disposition"]
    assert service(browser, able, "library.rename", id=second, name="c.txt")["answer"]["name"] == "c.txt"
    assert "same ending" in service(browser, able, "library.rename", id=second, name="c.png")["error"]
    service(browser, able, "library.remove", id=second)
    assert service(browser, able, "library.about", id=second)["error"]
    assert [path.name for path in veil.own.guests.places.library.folder(able).iterdir()] == [first["id"]]


def test_an_addon_can_keep_what_it_was_given(able: str, browser: Browser) -> None:
    ref = send_text(browser, b"one two three")
    assert service(browser, able, "library.keep", ref=ref)["error"] == "Nobody gave this file to the addon."
    ask(browser, able, "give", refs=[ref])
    assert service(browser, able, "library.keep", ref=ref)["answer"]["size"] == 13


@pytest.mark.parametrize("name", ["../../a.txt", "/etc/a.txt", "C:\\a.txt", "\\\\server\\a.txt", "CON.txt", ".hidden.txt", "a\u202etxt.exe.txt"])  # fmt: skip
def test_names_never_lead_out_of_the_library(
    name: str, able: str, browser: Browser, veil: Application
) -> None:
    made = service(browser, able, "library.create", name=name)["answer"]["id"]
    service(browser, able, "library.write", id=made, body="YQ==")
    found = service(browser, able, "library.finish", id=made)["answer"]
    assert not {"/", "\\", "\u202e"} & set(found["name"]) and not found["name"].startswith(".")
    assert [path.name for path in veil.own.guests.places.library.folder(able).iterdir()] == [made]


@pytest.mark.parametrize("wrong", ["../a", "", None, 5, "0" * 32, "x" * 32, ["a"], "../../../../veil.db"])
def test_strange_ids_find_nothing(wrong: Any, able: str, browser: Browser) -> None:
    for name in ("about", "read", "remove", "rename", "write", "finish"):
        assert "error" in service(browser, able, f"library.{name}", id=wrong, name="a.txt", body="YQ=="), name
    assert browser.get(f"/api/addons/{able}/library/{str(wrong).replace('/', '%2F')}").status in {400, 404}


@pytest.mark.parametrize(
    "name", ["run.exe", "page.html", "a.svg", "x.veiladdon", "x.aix", "x.aib", "nothing"]
)
def test_only_harmless_kinds_are_kept(name: str, able: str, browser: Browser) -> None:
    assert "does not know this kind" in service(browser, able, "library.create", name=name)["error"]


def test_libraries_are_kept_apart(able: str, shop: Repository, veil: Application, browser: Browser) -> None:
    mine = add(browser, able)["id"]
    open_file = service(browser, able, "library.create", name="b.txt")["answer"]["id"]
    shop.offer(about(id="other", name="Other"), {"database/1.sql": ONE})
    other = install(veil, "other")
    assert service(browser, other, "library.list")["answer"]["total"] == 0
    for name in ("about", "read", "remove"):
        assert "error" in service(browser, other, f"library.{name}", id=mine)
    assert "error" in service(browser, other, "library.write", id=open_file, body="YQ==")
    assert browser.get(f"/api/addons/{other}/library/{mine}").status == 404


def test_a_library_has_limits(able: str, browser: Browser, veil: Application, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    folder = veil.own.guests.places.library.folder(able)
    monkeypatch.setattr(shelf, "MAX_LIBRARY", 20)
    # What is still being written counts as well.
    both = [service(browser, able, "library.create", name="a.txt")["answer"]["id"] for _ in range(2)]
    said = [service(browser, able, "library.write", id=one, body=base64.b64encode(b"x" * 15).decode()) for one in both]  # fmt: skip
    assert "error" not in said[0] and "full" in said[1]["error"]
    veil.own.guests.places.library.stop(able)
    kept = add(browser, able, data=b"x" * 15)
    assert "full" in add(browser, able, data=b"x" * 6)["error"]
    monkeypatch.setattr(shelf, "MAX_FILES", 1)
    assert "full" in add(browser, able, data=b"x")["error"]
    monkeypatch.undo()
    monkeypatch.setattr(shelf, "_room", lambda folder: 0)
    assert "disk space" in add(browser, able, data=b"x")["error"]
    monkeypatch.undo()
    # Of files that nobody finishes, only a few stay open.
    opened = [service(browser, able, "library.create", name="a.txt")["answer"]["id"] for _ in range(20)]
    assert len(list(folder.iterdir())) == 1 + shelf.MAX_OPEN
    assert "error" in service(browser, able, "library.write", id=opened[0], body="YQ==")
    veil.own.guests.places.library.stop(able)
    assert [path.name for path in folder.iterdir()] == [kept["id"]]


def test_an_upload_that_breaks_off_leaves_nothing(able: str, veil: Application) -> None:
    library = veil.own.guests.places.library
    writing = library.create(able, "a.txt", 10)
    writing.write(b"half")
    with pytest.raises(Problem, match="completely"):
        writing.finish()
    writing.close()
    with pytest.raises(Problem, match="larger"):
        library.create(able, "a.txt", 3).write(b"four")
    library.stop(able)
    assert list(library.folder(able).iterdir()) == [] and library.find(able)["total"] == 0


def test_the_list_and_the_disk_come_together_after_a_crash(
    able: str, browser: Browser, veil: Application
) -> None:
    library = veil.own.guests.places.library
    lost, kept = add(browser, able)["id"], add(browser, able, "b.txt")["id"]
    (library.folder(able) / lost).unlink()
    (library.folder(able) / ("f" * 32)).write_bytes(b"x")
    (library.folder(able) / f"{'e' * 32}.part").write_bytes(b"x")
    library.clean_up()
    assert [file["id"] for file in library.find(able)["files"]] == [kept]
    assert [path.name for path in library.folder(able).iterdir()] == [kept]


# --- Other tools ---


def test_other_tools_can_use_its_files(able: str, browser: Browser, veil: Application) -> None:
    text, sound = add(browser, able), add(browser, able, "a.mp3")
    assert {"id": able, "name": "Hello", "kinds": ["text", "image"]} in browser.get("/api/files").json[
        "sources"
    ]
    listed = veil.addons.inputs.find(able, "", ["text", "audio"], 0, 10)  # fmt: skip
    assert [item["ref"] for item in listed["items"]] == [f"{able}:{text['id']}"]
    assert veil.addons.inputs.open(f"{able}:{text['id']}").name == "a.txt"
    # It only offers the kinds that the owner confirmed.
    with pytest.raises(Problem):
        veil.addons.inputs.open(f"{able}:{sound['id']}")


def test_other_tools_can_give_it_files(
    able: str, browser: Browser, veil: Application, tmp_path: Path
) -> None:
    source = tmp_path / "made.txt"
    source.write_bytes(b"made elsewhere")
    assert {"id": able, "name": "Hello"} in veil.addons.inputs.keepers()
    assert veil.addons.inputs.keep(able, "made.txt", source) == "made.txt"
    assert service(browser, able, "library.list")["answer"]["files"][0]["size"] == 14


# --- Outside of its page ---


def test_a_sign_and_a_widget(able: str, browser: Browser, veil: Application) -> None:
    def shown() -> str:
        return str(
            next(item for item in browser.get("/api/addons").json["addons"] if item["id"] == able)["badge"]
        )

    service(browser, able, "badge", text="3")
    assert shown() == "3"
    service(browser, able, "badge", text="a\u202e very long text\n")
    assert len(shown()) <= 4 and "\u202e" not in shown()
    service(browser, able, "badge", text="")
    assert shown() == ""
    service(browser, able, "widget", name="today", state={"value": "5 notes", "text": "since Monday", "path": "list/1", "part": 0.5})  # fmt: skip
    assert browser.post("/api/home", {"widgets": [f"{able}/today"]}).status == 200
    (glance,) = browser.get("/api/home/glances").json["glances"]
    assert (glance["value"], glance["text"], glance["path"], glance["part"]) == ("5 notes", "since Monday", "list/1", 0.5)  # fmt: skip
    service(browser, able, "widget", name="today", state=None)
    assert browser.get("/api/home/glances").json["glances"] == []


@pytest.mark.parametrize(
    "state",
    [
        "x",
        [],
        {"value": "1", "path": "../settings"},
        {"value": "1", "path": "a b"},
        {"value": "1", "path": "?x"},
        {"value": "1", "path": 3},
        {"value": "1", "part": 2},
        {"value": "1", "part": True},
        {"value": "1", "part": "1"},
    ],
)
def test_strange_widgets_are_refused(state: Any, able: str, browser: Browser) -> None:
    assert "error" in service(browser, able, "widget", name="today", state=state)
    assert "error" in service(browser, able, "widget", name="other", state={"value": "1"})


# --- A folder at a service ---


@pytest.fixture
def storage() -> Iterator[Storage]:
    server = Storage()
    yield server
    server.close()


@pytest.fixture(params=["s3", "webdav"])
def cloud(request: pytest.FixtureRequest, veil: Application, browser: Browser, shop: Repository, storage: Storage, monkeypatch: pytest.MonkeyPatch) -> str:  # fmt: skip
    monkeypatch.setattr("veil.core.services.base.WAITS", ())
    veil.services.client = storage.client()
    values = S3 if request.param == "s3" else DAV
    chosen = browser.post("/api/services", {"type": request.param, "name": "My cloud", "values": values}).json["id"]  # fmt: skip
    shop.offer(about(permissions={**EVERYTHING, "services": True}, settings_schema=[{"name": "place", "kind": "service", "label": "Place"}]), {"database/1.sql": ONE})  # fmt: skip
    addon = install(veil)
    assert service(browser, addon, "service.about")["answer"] == {"ready": False, "name": ""}
    assert "Choose a service" in service(browser, addon, "service.list")["error"]
    assert browser.post("/api/settings", {"addon": addon, "values": {"place": chosen}}).status == 200
    return addon


def test_one_folder_at_a_service_and_nothing_else(cloud: str, browser: Browser, veil: Application, storage: Storage) -> None:  # fmt: skip
    storage.files.update({"veil-notes/private": b"x", "holiday.jpg": b"x", "veil-addon-other/a": b"x"})
    others = dict(storage.files)
    assert service(browser, cloud, "service.about")["answer"] == {"ready": True, "name": "My cloud"}
    file = add(browser, cloud, data=b"to the cloud")
    assert service(browser, cloud, "service.send", id=file["id"], name="a.txt")["answer"]["size"] == 12
    assert storage.files["veil-addon-hello/a.txt"] == b"to the cloud"
    assert [item["name"] for item in service(browser, cloud, "service.list")["answer"]] == ["a.txt"]
    found = service(browser, cloud, "service.read", name="a.txt", start=3, length=3)["answer"]
    assert base64.b64decode(found["body"]) == b"the" and found["size"] == 12
    for wrong in ("../holiday.jpg", "../veil-notes/private", "/holiday.jpg", "..", "a/../../holiday.jpg", "%2e%2e/holiday.jpg", "veil-marker.json", ""):  # fmt: skip
        for name in ("read", "remove", "send"):
            assert "error" in service(browser, cloud, f"service.{name}", name=wrong, id=file["id"]), (
                name,
                wrong,
            )
    service(browser, cloud, "service.remove", name="a.txt")
    assert "veil-addon-hello/a.txt" not in storage.files and others.items() <= storage.files.items()


def test_a_page_moves_only_small_files_to_a_service(cloud: str, browser: Browser, storage: Storage, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    monkeypatch.setattr(extras, "SMALL", 10)
    small, large = add(browser, cloud, data=b"0123456789"), add(browser, cloud, data=b"0123456789a")
    assert "answer" in service(browser, cloud, "service.send", id=small["id"], name="small")
    assert "task" in service(browser, cloud, "service.send", id=large["id"], name="large")["error"]
    assert "veil-addon-hello/large" not in storage.files


def test_only_files_that_somebody_gave_can_be_sent_away(
    cloud: str, browser: Browser, storage: Storage
) -> None:
    """The file is there and Veil knows it, so that nothing but the missing gift stops the addon."""
    ref = send_text(browser, b"private")
    before = dict(storage.files)
    assert (
        service(browser, cloud, "service.send", ref=ref, name="a.txt")["error"]
        == "Nobody gave this file to the addon."
    )
    assert storage.files == before
    ask(browser, cloud, "give", refs=[ref])
    assert service(browser, cloud, "service.send", ref=ref, name="a.txt")["answer"]["size"] == 7
    assert storage.files["veil-addon-hello/a.txt"] == b"private"


def test_an_addon_never_learns_the_keys_of_a_service(cloud: str, browser: Browser, veil: Application, storage: Storage) -> None:  # fmt: skip
    storage.trouble = lambda method, path: 403
    said = str([service(browser, cloud, f"service.{name}", name="a.txt") for name in ("about", "list", "read", "remove")])  # fmt: skip
    chosen = veil.addons.addons[cloud].context.settings.get("place")
    guest: Any = veil.addons.addons[cloud]
    for hidden in ("test-key", "test-secret-value", "test-password-value", "secret details", str(chosen)):  # fmt: skip
        assert hidden not in said and hidden not in str(guest._settings())
    assert guest._settings() == {"place": True}


# --- FFmpeg ---


GOOD = [
    ["-vf", "scale=1280:-2,fps=30", "-c:v", "libx264", "-crf", "20", "-c:a", "copy"], ["-vn", "-af", "loudnorm=I=-16:TP=-1.5"],
    ["-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0[v]", "-map", "[v]"], ["-metadata", "title=A: b/c"], [],
]  # fmt: skip
BAD = [
    ["-i", "/etc/passwd"], ["-vf", "movie=/etc/passwd"], ["-vf", "subtitles=a.srt"], ["-vf", "scale=1:2,drawtext=textfile=/etc/passwd"],
    ["-af", "loudnorm=stats_file=/tmp/x"], ["-af", "loudnorm=-16:1:2:3:x"], ["-/filter:v", "x"], ["-vf", "scale=/w=x"], ["-f", "tee"],
    ["-vf", "scale=w='a'"], ["-vf", r"scale=1\:2"], ["-map", "0:v", "/srv/out.mp4"], ["-x264-params", "stats=/tmp/x"], ["-passlogfile", "a"],
    ["-metadata", "x=1"], ["-metadata", "title=a\nb"], ["-vf", ""], ["-dump_attachment:t", "x"], ["-c:v"], ["-y"], ["-vf", "scale=1:2\nmovie=x"],
    ["-filter_script:v", "x"], ["-vf", "scale=1:2@"], ["-progress", "http://x"], ["-preset", "/etc/x"], ["-vf", "sendcmd=f=/etc/passwd"],
    ["-vf", "scale=1:2;movie=x"], ["-af", "ametadata=mode=print:file=x"], ["-report"], ["-vf", "lut3d=x"], ["-attach", "/etc/passwd"], ["x"], [1],
    ["-vf", "scale=1280:-2"] * 50, "-an", None, {"-an": 1},
]  # fmt: skip


def test_only_known_options_reach_ffmpeg() -> None:
    options: Any
    for options in GOOD:
        assert check_options(options, "a.mp4") == options
    for options in BAD:
        with pytest.raises(Problem):
            check_options(options, "a.mp4")
    for name in ("a.sh", "a.m3u8", "a.mpd", "a", "a.ffconcat", "a.txt", "../a"):
        with pytest.raises(Problem):
            check_options([], name)
    assert check_options([], "a.jpg")[-2:] == ["-update", "1"]  # One picture, never a row of files.


# --- Going away and coming back ---


def test_uninstalling_removes_everything_it_kept(able: str, browser: Browser, veil: Application) -> None:
    from tests.test_community import traces

    add(browser, able)
    rows(browser, able, "SELECT 1")
    service(browser, able, "badge", text="1")
    root = veil.own.guests.places.databases.path(able).parents[1]
    assert {"community_files", "community_shown"} <= traces(veil, able)
    browser.post("/api/community/remove", {"addon": able, "keep_data": False})
    assert traces(veil, able) <= {"jobs"}
    assert [path for path in root.rglob("*") if able in path.name] == []


def test_kept_files_and_lists_return_with_the_addon(able: str, browser: Browser, veil: Application) -> None:
    add(browser, able)
    sql(browser, able, "INSERT INTO notes (text) VALUES ('kept')")
    veil.community.remove(able, keep_data=True)
    assert [item["id"] for item in veil.community.public()["kept"]] == [able]
    install(veil)
    assert veil.community.public()["kept"] == []
    assert service(browser, able, "library.list")["answer"]["total"] == 1
    assert rows(browser, able, "SELECT text FROM notes") == [{"text": "kept"}]
    veil.community.remove(able, keep_data=True)
    veil.community.forget_kept(able)
    assert not veil.own.guests.places.databases.path(able).exists()
    assert not (veil.own.guests.places.library._folder / able).exists()


def test_the_data_of_an_installed_addon_cannot_be_deleted_like_that_of_a_removed_one(able: str, browser: Browser, veil: Application) -> None:  # fmt: skip
    add(browser, able)
    veil.community.forget_kept(able)
    assert service(browser, able, "library.list")["answer"]["total"] == 1


def test_a_copy_is_whole_while_somebody_writes(able: str, browser: Browser, veil: Application, tmp_path: Path) -> None:  # fmt: skip
    sql(browser, able, "INSERT INTO notes (text) VALUES ('a')")
    target = tmp_path / "copy.db"
    veil.own.guests.places.databases.copy_file(veil.own.guests.places.databases.path(able), target)
    copy = sqlite3.connect(target)
    assert copy.execute("SELECT text FROM notes").fetchall() == [("a",)]
    copy.close()
    shutil.rmtree(tmp_path, ignore_errors=True)


Again = Any


@pytest.fixture
def again(web: FakeWeb) -> Iterator[Again]:
    """Start Veil again with the same folders, as after a restart."""
    started: list[Application] = []

    def start(app: Application) -> Application:
        app.close()
        started.append(Application.open(app.folders, outbound=web.client(), announce=lambda code: None))
        started[-1].start()
        return started[-1]

    yield start
    for app in started:
        app.close()


def _back(able: str, browser: Browser, veil: Application, target: Path) -> None:
    """Make a backup with everything, change everything, and prepare the backup."""
    from tests.test_backup import make, prepare

    add(browser, able, "kept.txt", b"kept")
    sql(browser, able, "INSERT INTO notes (text) VALUES ('kept')")
    path = make(browser, veil, target, files=["community/databases", "community/files"])
    sql(browser, able, "UPDATE notes SET text = 'changed'")
    for file in service(browser, able, "library.list")["answer"]["files"]:
        service(browser, able, "library.remove", id=file["id"])
    add(browser, able, "later.txt", b"later")
    assert prepare(browser, veil, path).state == "succeeded"


def _kept(app: Application, addon: str) -> tuple[list[str], Any]:
    guest: Any = app.addons.addons[addon]
    ask_it = guest._services._functions
    files = [file["name"] for file in ask_it["library.list"][1]({}, (), None)["files"]]
    return files, ask_it["db.run"][1]({"statements": [["SELECT text FROM notes", []]]}, (), None)[0]["rows"]


def test_everything_it_keeps_returns_from_a_backup(able: str, browser: Browser, veil: Application, tmp_path: Path, again: Again) -> None:  # fmt: skip
    from veil.core.backup.swap import DONE

    _back(able, browser, veil, tmp_path / "one")
    assert _kept(veil, able) == (
        ["later.txt"],
        [{"text": "changed"}],
    )  # Nothing changes before the owner says so.
    veil.backups.apply()
    new = again(veil)
    assert _kept(new, able) == (["kept.txt"], [{"text": "kept"}])
    (file,) = new.own.guests.places.library.find(able)["files"]
    assert new.own.guests.places.library.path(able, file["id"]).read_bytes() == b"kept"
    new.check_restored(lambda: True)
    assert new.swap.state == DONE
    new.backups.go_back()
    assert _kept(again(new), able) == (["later.txt"], [{"text": "changed"}])


def test_a_backup_never_gives_the_data_to_another_author(able: str, browser: Browser, veil: Application, tmp_path: Path, again: Again) -> None:  # fmt: skip
    """The backup is of a computer that had another addon with the same id."""
    veil.database.write("UPDATE community_kept SET source = 'https://other.example/addons.json'")
    _back(able, browser, veil, tmp_path / "one")
    veil.backups.apply()
    new = again(veil)
    assert _kept(new, able) == ([], [])
