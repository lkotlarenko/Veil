# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Health data from and for other programs. Files that attack Veil must not get anywhere.

The files here are made by hand after public descriptions. No export of a real phone was available.
"""

from __future__ import annotations

import csv
import io
import json
import sqlite3
import zipfile
from collections.abc import Callable, Iterator, Sequence
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from tests.conftest import Serve
from tests.helpers import finish
from tests.test_health import API, Body, body, clock  # noqa: F401 - fixtures
from tests.test_inputs import upload
from veil.addons.health import exchange, export_worker
from veil.core.media.picture_worker import Refused
from veil.core.sheets.cells import looks_like_formula

DTD = b"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE HealthData [
<!-- HealthKit Export Version: 14 -->
<!ELEMENT HealthData (ExportDate,Me,(Record|Workout)*)>
<!ATTLIST HealthData locale CDATA #REQUIRED>
<!ATTLIST Record type CDATA #REQUIRED unit CDATA #IMPLIED value CDATA #IMPLIED>
]>
"""


class Files(Body):
    def put(self, name: str, data: bytes) -> str:
        return str(upload(self.browser, name, data).json["file"]["ref"])

    def run(self, path: str, **data: Any) -> Any:
        return finish(self.app.jobs, self.post(path, **data)["job"]["id"], 60)

    def bring(self, name: str, data: bytes, *, write: bool = True) -> Any:
        job = self.run("import", file=self.put(name, data), write=write)
        assert job.state == "succeeded", job.error
        return job.result

    def refused(self, name: str, data: bytes) -> str:
        job = self.run("import", file=self.put(name, data), write=True)
        assert job.state == "failed", job.result
        assert self.get("body")["newest"] == {}
        return str(job.error)

    def export(self, form: str) -> bytes:
        job = self.run("export", format=form)
        assert job.state == "succeeded", job.error
        return bytes((job.folder / job.file).read_bytes())


@pytest.fixture
def files(body: Body) -> Files:  # noqa: F811 - the fixture
    return Files(body.app, body.browser, body.clock)


def record(kind: str, value: object, unit: str = "", start: str = "2026-03-01 07:30:00 +0100", end: str = "") -> str:  # fmt: skip
    return f'<Record type="{kind}" sourceName="Watch" unit="{unit}" startDate="{start}" endDate="{end or start}" value="{value}"/>'  # fmt: skip


def quantity(name: str, value: object, unit: str, start: str = "2026-03-01 07:30:00 +0100") -> str:
    return record(f"HKQuantityTypeIdentifier{name}", value, unit, start)


def apple(*records: str, head: bytes = DTD, tail: bytes = b"</HealthData>") -> bytes:
    return head + b'<HealthData locale="en_US">\n' + "\n".join(records).encode() + tail


def zipped(**parts: bytes) -> bytes:
    file = io.BytesIO()
    with zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in parts.items():
            archive.writestr(name.replace("__", "/").replace("_dot_", "."), data)
    return file.getvalue()


# --- Apple Health ---


def test_apple_health(files: Files) -> None:
    night, core = "HKCategoryTypeIdentifierSleepAnalysis", "HKCategoryValueSleepAnalysisAsleepCore"
    data = apple(
        quantity("BodyMass", 154.32, "lb"), quantity("BodyMass", 154.32, "lb"), quantity("BodyFatPercentage", 0.215, "%"),
        quantity("DietaryWater", 0.25, "L"), quantity("DietaryWater", 8, "fl_oz_us", "2026-03-01 09:00:00 +0100"),
        quantity("RestingHeartRate", 58, "count/min"), quantity("Height", 1.8, "m"), quantity("StepCount", 900, "count"),
        quantity("BloodPressureSystolic", 121, "mmHg"), quantity("BloodPressureDiastolic", 79, "mmHg"),
        record(night, core, start="2026-02-28 23:00:00 +0100", end="2026-03-01 03:00:00 +0100"),
        record(night, core, start="2026-03-01 02:00:00 +0100", end="2026-03-01 06:30:00 +0100"),
        record(night, "HKCategoryValueSleepAnalysisInBed", start="2026-02-28 22:00:00 +0100", end="2026-03-01 08:00:00 +0100"),
    )  # fmt: skip
    dry = files.bring("export.xml", data, write=False)
    assert files.get("body")["newest"] == {}
    outcome = files.bring("export.zip", zipped(apple_health_export__Exportar_dot_xml=data, apple_health_export__export_cda_dot_xml=b"<x/>" * 9000))  # fmt: skip
    assert outcome["new"] == dry["new"] == {"weight": 1, "fat": 1, "water": 2, "pulse": 1, "height": 1, "pressure": 1, "sleep": 1}  # fmt: skip
    newest = files.get("body")["newest"]
    assert newest["weight"] | {"day": "2026-03-01", "time": "07:30", "value": 70.0} == newest["weight"]
    assert newest["fat"]["value"] == 21.5
    assert (newest["pressure"]["value"], newest["pressure"]["second"]) == (121, 79)
    day = files.get("day?day=2026-03-01")
    assert day["marks"] == {"sleep": 7.5}, "two devices tell of the same night"
    assert sorted(one["value"] for one in day["values"] if one["what"] == "water") == [237, 250]


def test_what_is_there_already_comes_only_once(files: Files) -> None:
    data = apple(quantity("BodyMass", 70, "kg"))
    files.bring("export.xml", data)
    again = files.bring("export.xml", data)
    assert (again["new"], again["known"]) == ({}, 1)
    assert len(files.get("values?what=weight")["values"]) == 1


def test_an_import_can_be_taken_back(files: Files) -> None:
    files.post("add", what="weight", value=80)
    outcome = files.bring("export.xml", apple(quantity("BodyMass", 70, "kg")))
    assert files.post("import/undo", batch=outcome["batch"], trackers=[], habits=[])["count"] == 1
    assert [one["value"] for one in files.get("values?what=weight")["values"]] == [80]
    for wrong in (0, None, -1, "0", True):
        assert files.post("import/undo", batch=wrong)["count"] == 0
    assert files.get("body")["newest"]["weight"]["value"] == 80


def test_a_file_that_breaks_off_still_counts(files: Files) -> None:
    broken = apple(quantity("BodyMass", 70, "kg"), '<WorkoutStatistics startDate="a" startDate="b"/>', quantity("BodyMass", 90, "kg"))  # fmt: skip
    outcome = files.bring("export.xml", broken)
    assert (outcome["whole"], outcome["new"]) == (False, {"weight": 1})


def test_a_broken_start_of_the_file_is_no_problem(files: Files) -> None:
    """Some versions of iOS wrote a list of parts that is no XML."""
    assert files.bring("export.xml", apple(quantity("BodyMass", 70, "kg"), head=b"<!DOCTYPE HealthData [ <!ATTLIST oops ]>"))["new"]  # fmt: skip


SECRET = "SECRET-OF-THIS-COMPUTER"


@pytest.mark.parametrize("before", [
    '<!DOCTYPE HealthData [<!ENTITY x SYSTEM "file://{path}">]>',
    '<!DOCTYPE HealthData [<!ENTITY % p SYSTEM "file://{path}"> %p;]>',
    '<!DOCTYPE HealthData SYSTEM "file://{path}">',
    '<!DOCTYPE HealthData [<!ENTITY x "70">]>',
    '<!DOCTYPE HealthData [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;"><!ENTITY x "&b;&b;&b;&b;&b;&b;&b;&b;">]>',
])  # fmt: skip
def test_nothing_that_a_file_defines_is_ever_used(files: Files, tmp_path: Path, before: str) -> None:
    secret = tmp_path / "secret.txt"
    secret.write_text(SECRET)
    data = apple(quantity("BodyMass", "&x;", "kg"), head=before.replace("{path}", secret.as_posix()).encode())
    problem = files.refused("export.xml", data)
    assert SECRET not in problem
    assert str(tmp_path) not in problem


def test_a_second_document_type_later_in_the_file_is_refused(files: Files) -> None:
    files.refused("export.xml", b'<HealthData><!DOCTYPE a [<!ENTITY x "7">]>' + quantity("BodyMass", "&x;0", "kg").encode() + b"</HealthData>")  # fmt: skip


def test_strange_values_are_left_out(files: Files) -> None:
    data = apple(
        *(quantity("BodyMass", value, "kg") for value in ("nan", "inf", "-1", "1e400", "abc", "", "9" * 60)), quantity("BodyMass", 70, "stones"),
        quantity("BodyMass", 70, "kg", "2099-01-01 00:00:00"), quantity("BodyMass", 70, "kg", "yesterday"), quantity("BodyMass", 71, "kg"),
    )  # fmt: skip
    assert files.bring("export.xml", data)["new"] == {"weight": 1}


@pytest.mark.parametrize(("name", "data"), [
    ("a.xml", b"<html></html>"), ("a.xml", b"\0" * 5000), ("a.xml", b"<HealthData" + b"<a>" * 500), ("a.zip", b"PK\x03\x04nothing"),
    ("a.zip", zipped(readme_dot_txt=b"hello")), ("a.zip", zipped(b_dot_db=b"no database")), ("a.zip", zipped(b_dot_xml=b"<x/>")), ("a.json", b"[" * 100_000),
    ("a.json", b'{"format": "veil-health", "version": 99}'), ("a.json", b'{"format": "other"}'), ("a.json", b"[]"), ("a.csv", b"a,b\n1,2\n"),
])  # fmt: skip
def test_files_that_are_something_else_say_so(files: Files, name: str, data: bytes) -> None:
    assert files.refused(name, data).endswith((".", "first."))


def test_a_huge_file_in_a_small_one_ends(files: Files, monkeypatch: pytest.MonkeyPatch) -> None:
    """One name that never ends would need all of the memory."""
    monkeypatch.setattr(exchange, "MEMORY", 200 * 1024**2)
    files.addon._files._workers._memory = 200 * 1024**2
    files.refused("a.zip", zipped(b_dot_xml=b'<HealthData a="' + b"a" * (400 * 1024**2)))


# --- Health Connect ---


def connect(path: Path, *statements: tuple[str, Sequence[Any]]) -> bytes:
    with closing(sqlite3.connect(path)) as base:
        for sql, values in statements:
            base.execute(sql, values)
        base.commit()
    return path.read_bytes()


def millis(text: str) -> int:
    return int(datetime.fromisoformat(text).replace(tzinfo=UTC).timestamp() * 1000)


def test_health_connect(files: Files, tmp_path: Path) -> None:
    at = millis("2026-03-01T06:30")
    data = connect(
        tmp_path / "a.db",
        ("CREATE TABLE weight_record_table (row_id INTEGER PRIMARY KEY, time INTEGER, zone_offset INTEGER, weight REAL)", ()),
        ("INSERT INTO weight_record_table VALUES (1, ?, 3600, 70500.0)", (at,)),
        ("INSERT INTO weight_record_table VALUES (2, 'x', 3600, 'y')", ()),
        ("CREATE TABLE hydration_record_table (row_id INTEGER PRIMARY KEY, start_time INTEGER, start_zone_offset INTEGER, volume REAL)", ()),
        ("INSERT INTO hydration_record_table VALUES (1, ?, 3600, 0.3)", (at,)),
        ("CREATE TABLE sleep_session_record_table (start_time INTEGER, start_zone_offset INTEGER, end_time INTEGER, end_zone_offset INTEGER)", ()),
        ("INSERT INTO sleep_session_record_table VALUES (?, 3600, ?, 3600)", (millis("2026-02-28T22:00"), at)),
        ("CREATE TABLE blood_pressure_record_table (time INTEGER, zone_offset INTEGER, systolic REAL, diastolic REAL)", ()),
        ("INSERT INTO blood_pressure_record_table VALUES (?, 3600, 120, 80)", (at,)),
    )  # fmt: skip
    outcome = files.bring("Health Connect.zip", zipped(health_connect_export_dot_db=data))
    assert outcome["new"] == {"weight": 1, "water": 1, "pressure": 1, "sleep": 1}
    newest = files.get("body")["newest"]["weight"]
    assert (newest["day"], newest["time"], newest["value"]) == ("2026-03-01", "07:30", 70.5)
    assert files.get("day?day=2026-03-01")["marks"] == {"sleep": 8.5}


def test_a_database_can_do_nothing_but_give_rows(files: Files, tmp_path: Path) -> None:
    """A view with the name of a table could compute without end, and a computed column could run functions."""
    endless = "WITH RECURSIVE n (i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n) SELECT i AS time, 0 AS zone_offset, 70.0 AS weight FROM n"  # fmt: skip
    data = connect(tmp_path / "a.db", (f"CREATE VIEW weight_record_table AS {endless}", ()))
    files.refused("a.zip", zipped(a_dot_db=data))
    for number, (table, columns) in enumerate({
        "weight_record_table": "time INTEGER, zone_offset INTEGER, weight REAL AS (abs(-70000.0))",
        "blood_pressure_record_table": "time INTEGER, zone_offset INTEGER, systolic REAL, diastolic REAL AS (length(hex(zeroblob(40)))) STORED",
        "sleep_session_record_table": "start_time INTEGER, start_zone_offset INTEGER, end_time INTEGER AS (start_time + length(zeroblob(9000000))), end_zone_offset INTEGER",
    }.items()):  # fmt: skip
        data = connect(tmp_path / f"b{number}.db", (f"CREATE TABLE {table} ({columns})", ()))
        files.refused(f"b{number}.zip", zipped(a_dot_db=data))


def test_each_wall_of_the_reader_stands_alone(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The worker has several protections behind one another. This looks at each without the others."""
    path = tmp_path / "a.db"
    connect(path, ("CREATE TABLE t (a INTEGER)", ()))
    base = export_worker.open_base(path)
    assert base.execute("SELECT a FROM t").fetchall() == []
    for sql in (
        "SELECT abs(1)",
        "ATTACH ':memory:' AS more",
        "PRAGMA query_only = OFF",
        "CREATE TEMP TABLE b (a)",
        "DELETE FROM t",
    ):
        with pytest.raises(sqlite3.DatabaseError, match=r"authoriz|prohibited"):
            base.execute(sql)
    base.close()
    virtual = tmp_path / "virtual.db"
    try:
        connect(virtual, ("CREATE VIRTUAL TABLE weight_record_table USING fts5(time, zone_offset, weight)", ()))  # fmt: skip
    except sqlite3.OperationalError:
        pass  # This Python has none, so nobody can use one either.
    else:
        with pytest.raises(Refused, match="format"):
            export_worker.read_connect(virtual)
    monkeypatch.setattr(export_worker, "MAX_BASE", 1000)
    archive = zipfile.ZipFile(io.BytesIO(zipped(a_dot_db=bytes(5000))))
    with pytest.raises(Refused, match="large"):
        export_worker._unpack(archive, archive.infolist()[0], tmp_path / "large")
    found = export_worker.Found()
    for end in (datetime(2026, 3, 9, 22), datetime(2026, 3, 1, 22), datetime(2026, 2, 28)):
        found.sleep(datetime(2026, 3, 1, 22), end)
    assert json.loads(found.answer("connect", True))["sleep"] == []


# --- Tables ---


def test_a_table_with_a_column_for_each_thing(files: Files) -> None:
    table = "Data;Peso (lb);Gordura corporal (%);Água (l);Sono;Humor;Passos;Notas\n13/02/2026;154,32;21,5;1,5;7:30;4;9000;Bom dia\n14/02/2026;;;;;;;Só isto\n"  # fmt: skip
    outcome = files.bring("a.csv", table.encode())
    assert outcome["new"] == {"weight": 1, "fat": 1, "water": 1, "sleep": 1, "mood": 1, "note": 1}
    day = files.get("day?day=2026-02-13")
    assert {one["what"]: one["value"] for one in day["values"]} == {
        "weight": 70.0,
        "fat": 21.5,
        "water": 1500,
    }
    assert day["marks"] == {"sleep": 7.5, "mood": 4}
    assert files.get("day?day=2026-02-14")["note"] == "Só isto"


def test_a_table_with_a_row_for_each_thing(files: Files) -> None:
    table = b"Date,Time,Type,Value,Unit\n2026-02-13,9:15 pm,Blood pressure,121/80,mmHg\n2026-02-13,,Waist,31.5,in\n2026-02-13,,Aura,5,\n"  # fmt: skip
    outcome = files.bring("a.csv", table)
    assert outcome["new"] == {"pressure": 1, "waist": 1}
    assert outcome["skipped"] == 1
    values = {one["what"]: one for one in files.get("day?day=2026-02-13")["values"]}
    assert (values["pressure"]["time"], values["waist"]["value"]) == ("21:15", 80.0)


# --- All of it ---


def fill(files: Files) -> None:
    look = {"icon": "footprints", "colour": "green"}
    files.post("goal", what="water", low=2500)
    files.post("add", what="weight", value=70.5, note='=HYPERLINK("http://a","b")')
    files.post("add", what="pressure", value=120, second=80)
    files.drink(300)
    tracker = files.post("tracker/save", name="+Steps", kind="number", unit="steps", **look)["id"]
    files.post("check-in", day="2026-03-08", marks={"mood": 4, "sleep": 7.25, f"t{tracker}": 12.5}, note="@SUM(A1)\n-2+3")  # fmt: skip
    habit = files.habit("Smoking", began="2026-01-01T08:00", reason="Breathe", helps="Tea")
    files.post("habit/again", id=habit, at="2026-02-01T08:00", note="=1+1")
    files.post("urge", id=habit, strength=3, trigger="Coffee", note="Walked")
    build = files.habit("Stretch", kind="build")
    files.post("habit/tick", id=build, day="2026-03-08", done=True)


def told(files: Files) -> Any:
    """All that somebody sees, without the numbers of the database."""
    habits = [files.get(f"habit/{one['id']}") for one in files.get("habits")["habits"]]
    everything = {
        "days": [files.get(f"day?day={day}") for day in ("2026-03-08", "2026-03-09")], "goals": files.get("body")["goals"],
        "habits": [{name: one[name] for name in ("habit", "runs", "urges", "ticks", "triggers")} for one in habits],
    }  # fmt: skip

    def without(value: Any) -> Any:
        if isinstance(value, dict):
            return {key: without(one) for key, one in value.items() if key != "id"}
        return [without(one) for one in value] if isinstance(value, list) else value

    return without(everything)


@pytest.fixture
def other(files: Files, tmp_path: Path, serve: Serve, monkeypatch: pytest.MonkeyPatch) -> Iterator[Files]:
    """A second Veil that has nothing yet."""
    from tests.helpers import PASSWORD
    from veil.app import Application
    from veil.core.folders import Folders

    base = tmp_path / "other"
    app = Application(Folders(base, base / "cache", base / "logs", base), announce=lambda code: None)
    app.owner.set(PASSWORD)
    browser = serve(app)
    browser.login()
    yield Files(app, browser, files.clock)
    app.close()


def test_everything_can_move_to_another_veil(files: Files, other: Files) -> None:
    fill(files)
    saved = files.export("json")
    document = json.loads(saved)
    assert (document["format"], document["version"], document["units"]["weight"]) == ("veil-health", 1, "kg")
    outcome = other.bring("health.json", saved)
    assert told(other) == told(files)
    again = other.bring("health.json", saved)
    assert (again["new"], again["trackers"], again["habits"]) == ({}, [], [])
    other.post("import/undo", **{name: outcome[name] for name in ("batch", "trackers", "habits")})
    assert other.get("habits")["habits"] == other.get("habits")["trackers"] == []
    assert other.get("body")["newest"] == {}


def test_no_text_of_a_table_becomes_a_formula(files: Files) -> None:
    fill(files)
    rows = list(csv.reader(io.StringIO(files.export("csv").decode("utf-8-sig"))))
    assert len(rows) == 8
    texts = [cell for row in rows for cell in (row[2], row[5]) if cell]
    assert any("HYPERLINK" in cell for cell in texts)
    assert not [cell for cell in texts if looks_like_formula(cell)]
    book = zipfile.ZipFile(io.BytesIO(files.export("xlsx")))
    assert not [
        name for name in book.namelist() if name.startswith("xl/worksheets") and b"<f" in book.read(name)
    ]


@pytest.mark.parametrize("language", ["en", "es", "pt-BR"])
def test_the_own_table_comes_back(files: Files, other: Files, language: str) -> None:
    fill(files)
    files.browser.post("/api/language", {"language": language})
    other.post("tracker/save", name="+Steps", kind="number", unit="", icon="star", colour="teal")
    outcome = other.bring("health.csv", files.export("csv"))
    assert outcome["new"] == {
        "weight": 1,
        "pressure": 1,
        "water": 1,
        "sleep": 1,
        "mood": 1,
        "own": 1,
        "note": 1,
    }
    assert other.get("day?day=2026-03-08")["note"].startswith("@SUM")


@pytest.mark.parametrize("change", [
    lambda one: one.update(values=[{"what": "weight", "day": "2026-03-01", "time": "08:00", "value": {"a": 1}}, None, 7, {"what": ["x"]}]),
    lambda one: one.update(days=[{"what": "mood", "day": "2026-03-01", "value": 99}, {"what": {}, "day": 1}]),
    lambda one: one.update(notes={"a": 1}, trackers="x", habits=[{"name": "A", "kind": "x"}, {"name": 3}], goals=[{"what": "x"}]),
    lambda one: one.update(habits=[{"name": "A", "kind": "quit", "began": "2099-01-01T00:00", "before": [{"began": 1}], "cravings": [{"at": None}], "days": 7}]),
    lambda one: one.update(goals=[{"what": "weight", "since": "x", "low": 1}, {"what": "water", "since": "2026-01-01", "low": "1"}]),
])  # fmt: skip
def test_strange_things_in_the_own_file_are_left_out(files: Files, change: Callable[[dict[str, Any]], None]) -> None:  # fmt: skip
    document: dict[str, Any] = {"format": "veil-health", "version": 1}
    change(document)
    assert files.bring("health.json", json.dumps(document).encode())["new"] == {}
    for path in ("day", "body", "habits", "trends"):
        files.get(path)
    assert files.browser.get(f"{API}/body").json["newest"] == {}
