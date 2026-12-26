# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Reads what Apple Health and Health Connect save, in a separate process. See core/workers.py for the protocol.

Such a file can be very large, broken, or made to attack the program that opens it. So this process gets little memory and time, reads
the file piece by piece, and only answers with numbers, days and times. An XML file never gets to define anything: whatever stands
before its content is skipped without being read. A database is opened read-only, and SQLite may do nothing but read plain tables.
"""

from __future__ import annotations

import json
import re
import sqlite3
import sys
import zipfile
import zlib
from collections.abc import Callable, Iterator
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import IO, Any
from xml.parsers import expat

# This file is started alone, without anything of Veil. Let it find the rest of the source.
sys.path.append(str(Path(__file__).resolve().parents[3]))

from veil.core.media.picture_worker import Refused, serve

PIECE = 1024**2
MAX_XML = 16 * 1024**3
MAX_BASE = 1024**3
MAX_HEAD = 4 * 1024**2  # What may stand before the content of an XML file.
MAX_FOUND = 300_000
MAX_NIGHTS = 400_000
MAX_ENTRIES = 200_000
MAX_DEPTH = 100
ROOT = b"<HealthData"
_MOMENT = re.compile(r"(\d{4}-\d\d-\d\d)[ T]([01]\d|2[0-3]):([0-5]\d)")
_KG = {"kg": 1.0, "g": 0.001, "lb": 0.45359237, "st": 6.35029318, "oz": 0.028349523125}
_CM = {"cm": 1.0, "m": 100.0, "mm": 0.1, "in": 2.54, "ft": 30.48}
_ML = {"ml": 1.0, "l": 1000.0, "fl_oz_us": 29.5735295625, "fl_oz_imp": 28.4130625, "cup_us": 236.5882365, "cup_imp": 284.130625, "pt_us": 473.176473, "pt_imp": 568.26125}  # fmt: skip
_NONE = {"count/min": 1.0, "mmhg": 1.0, "%": 1.0}
QUANTITY = "HKQuantityTypeIdentifier"
APPLE = {
    "BodyMass": ("weight", _KG), "BodyFatPercentage": ("fat", _NONE), "WaistCircumference": ("waist", _CM), "Height": ("height", _CM),
    "RestingHeartRate": ("pulse", _NONE), "DietaryWater": ("water", _ML), "BloodPressureSystolic": ("systolic", _NONE),
    "BloodPressureDiastolic": ("diastolic", _NONE),
}  # fmt: skip
NIGHT = "HKCategoryTypeIdentifierSleepAnalysis"
# Table, column and a rule for the unit. Google says nowhere how the file is built, so what it says decides, and not what was expected.
CONNECT: dict[str, tuple[str, str, Callable[[float], float]]] = {
    "weight_record_table": ("weight", "weight", lambda value: value / 1000 if value > 700 else value),
    "body_fat_record_table": ("fat", "percentage", lambda value: value),
    "height_record_table": ("height", "height", lambda value: value * 100 if value < 3 else value),
    "resting_heart_rate_record_table": ("pulse", "beats_per_minute", lambda value: value),
    "hydration_record_table": ("water", "volume", lambda value: value * 1000 if value < 20 else value),
}
PRESSURES = "blood_pressure_record_table"
NIGHTS = "sleep_session_record_table"


class Found:
    """What the file has, without what is there twice, such as from a watch and a phone."""

    def __init__(self) -> None:
        self.values: list[tuple[str, str, str, float, float | None]] = []
        self.more = False
        self._seen: set[tuple[str, str, str, float]] = set()
        self._nights: list[tuple[datetime, datetime]] = []
        self._pressures: dict[tuple[str, str], dict[str, float]] = {}

    def add(self, what: str, day: str, clock: str, value: float, second: float | None = None) -> None:
        if what in {"systolic", "diastolic"}:
            if len(self._pressures) < MAX_FOUND:
                self._pressures.setdefault((day, clock), {})[what] = value
            return
        value = round(value, 3)
        same = (what, day, clock, value)
        if value != value or same in self._seen:
            return
        if len(self.values) >= MAX_FOUND:
            self.more = True
            return
        self._seen.add(same)
        self.values.append((*same, second))

    def sleep(self, begin: datetime, end: datetime) -> None:
        if timedelta() < end - begin <= timedelta(hours=24):
            if len(self._nights) < MAX_NIGHTS:
                self._nights.append((begin, end))
            else:
                self.more = True

    def answer(self, source: str, whole: bool) -> bytes:
        for (day, clock), pair in sorted(self._pressures.items()):
            if len(pair) == 2:
                self.add("pressure", day, clock, pair["systolic"], pair["diastolic"])
        hours: dict[date, float] = {}
        until = datetime.min
        for begin, end in sorted(self._nights):
            begin = max(begin, until)  # Two devices can tell of the same night.
            if end > begin:
                night = (
                    begin + timedelta(hours=6)
                ).date()  # From six in the evening on, it is the night to the next day.
                hours[night] = hours.get(night, 0) + (end - begin).total_seconds() / 3600
                until = end
        nights = [(day.isoformat(), round(min(24.0, sum_), 2)) for day, sum_ in sorted(hours.items())]
        return json.dumps({"source": source, "values": self.values, "sleep": nights, "whole": whole, "more": self.more}).encode()  # fmt: skip


def _moment(text: str) -> tuple[str, str] | None:
    found = _MOMENT.match(text)
    return (found[1], f"{found[2]}:{found[3]}") if found else None


def _number(text: str) -> float | None:
    try:
        return float(text) if len(text) < 40 else None
    except ValueError:
        return None


# --- Apple Health ---


def read_apple(file: IO[bytes]) -> bytes:
    """Read ``export.xml``. If it breaks off in the middle, as some versions of iOS write it, what came before still counts."""
    head = b""
    while ROOT not in head:
        piece = file.read(PIECE)
        if not piece or len(head) > MAX_HEAD:
            raise Refused("format")
        head += piece
    found, depth, total = Found(), 0, len(head)

    def refuse(*_details: Any) -> None:
        raise Refused("broken")

    def begin(name: str, given: dict[str, str]) -> None:
        nonlocal depth
        depth += 1
        if depth > MAX_DEPTH:
            raise Refused("broken")
        if name == "Record":
            _record(found, given)

    def end(_name: str) -> None:
        nonlocal depth
        depth -= 1

    parser = expat.ParserCreate("utf-8")
    parser.StartElementHandler, parser.EndElementHandler = begin, end
    # The start of the file is gone, so there can be none of these any more. This only makes sure.
    parser.StartDoctypeDeclHandler = parser.EntityDeclHandler = refuse
    whole, piece = True, head[head.index(ROOT) :]
    try:
        while piece:
            parser.Parse(piece, False)
            piece = file.read(PIECE)
            total += len(piece)
            if total > MAX_XML:
                raise Refused("large")
        parser.Parse(b"", True)
    except expat.ExpatError as exc:
        whole = False
        if not found.values and not found._nights:
            raise Refused("broken") from exc
    return found.answer("apple", whole)


def _record(found: Found, given: dict[str, str]) -> None:
    kind, begin = given.get("type", ""), _moment(given.get("startDate", ""))
    if begin is None:
        return
    if kind == NIGHT:
        end = _moment(given.get("endDate", ""))
        if end and "Asleep" in given.get("value", ""):
            found.sleep(datetime.fromisoformat("T".join(begin)), datetime.fromisoformat("T".join(end)))
        return
    known, value = APPLE.get(kind.removeprefix(QUANTITY)), _number(given.get("value", ""))
    if known is None or value is None:
        return
    what, units = known
    factor = units.get(given.get("unit", "").replace(" ", "").lower())
    if factor is not None:
        # Apple writes a fifth as 0.2 %.
        found.add(what, *begin, value * (100 if what == "fat" and value <= 1 else factor))


# --- Health Connect ---


def open_base(path: Path) -> sqlite3.Connection:
    """Open it read-only, and allow nothing but reading plain tables."""
    base = sqlite3.connect(f"{path.as_uri()}?mode=ro&immutable=1", uri=True, isolation_level=None)
    for limit, value in ((sqlite3.SQLITE_LIMIT_LENGTH, PIECE), (sqlite3.SQLITE_LIMIT_ATTACHED, 0), (sqlite3.SQLITE_LIMIT_TRIGGER_DEPTH, 0)):  # fmt: skip
        base.setlimit(limit, value)
    base.text_factory = lambda data: data.decode("utf-8", "replace")
    for pragma in ("trusted_schema = OFF", "query_only = ON", "cell_size_check = ON", "mmap_size = 0", "cache_size = -16384"):  # fmt: skip
        base.execute(f"PRAGMA {pragma}")
    allowed = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ}
    base.set_authorizer(
        lambda action, name, *_: (
            sqlite3.SQLITE_OK
            if action in allowed or (action, name) == (sqlite3.SQLITE_PRAGMA, "table_xinfo")
            else sqlite3.SQLITE_DENY
        )
    )
    return base


def _rows(base: sqlite3.Connection, tables: set[str], table: str, columns: tuple[str, ...]) -> Iterator[tuple[Any, ...]]:  # fmt: skip
    """The rows of a table, if it is there and has these columns. All names come from this file, and none from the database."""
    if table in tables:
        try:
            yield from base.execute(f"SELECT {', '.join(columns)} FROM {table} LIMIT {MAX_NIGHTS}")  # noqa: S608 - fixed names
        except sqlite3.OperationalError:
            return


def _wall(millis: object, offset: object) -> datetime | None:
    """The clock on the wall at that place."""
    if not isinstance(millis, int) or not 0 < millis < 10**14:
        return None
    shift = offset if isinstance(offset, int) and abs(offset) <= 86400 else 0
    return datetime.fromtimestamp(millis / 1000 + shift, UTC).replace(tzinfo=None)


def read_connect(path: Path) -> bytes:
    try:
        # A file that stays open cannot be deleted on Windows.
        with closing(open_base(path)) as base:
            return _read_base(base)
    except sqlite3.DatabaseError as exc:
        raise Refused("broken") from exc


def _read_base(base: sqlite3.Connection) -> bytes:
    found = Found()
    # A view or a virtual table could do more than give rows, so only real tables count.
    tables = {
        name for name, sql in base.execute("SELECT name, sql FROM sqlite_master WHERE type = 'table' LIMIT 2000")
        if isinstance(name, str) and isinstance(sql, str) and re.match(r"\s*CREATE\s+TABLE\b", sql, re.IGNORECASE)
    }  # fmt: skip
    wanted = tables & {*CONNECT, PRESSURES, NIGHTS}
    # SQLite asks nobody before it runs the functions of a computed column. A real export has none.
    if not wanted or any(row[6] for table in wanted for row in base.execute(f"PRAGMA table_xinfo({table})")):
        raise Refused("format")
    for table, (what, column, convert) in CONNECT.items():
        rows = list(_rows(base, tables, table, ("time", "zone_offset", column))) or _rows(base, tables, table, ("start_time", "start_zone_offset", column))  # fmt: skip
        for millis, offset, value in rows:
            if (at := _wall(millis, offset)) and isinstance(value, int | float):
                found.add(what, f"{at:%Y-%m-%d}", f"{at:%H:%M}", convert(value))
    for millis, offset, high, low in _rows(base, tables, PRESSURES, ("time", "zone_offset", "systolic", "diastolic")):  # fmt: skip
        if (at := _wall(millis, offset)) and isinstance(high, int | float) and isinstance(low, int | float):  # fmt: skip
            found.add("pressure", f"{at:%Y-%m-%d}", f"{at:%H:%M}", float(high), float(low))
    for begins, shift, ends, end_shift in _rows(base, tables, NIGHTS, ("start_time", "start_zone_offset", "end_time", "end_zone_offset")):  # fmt: skip
        begin, end = _wall(begins, shift), _wall(ends, end_shift)
        if begin and end:
            found.sleep(begin, end)
    return found.answer("connect", True)


# --- Files ---


def _unpack(archive: zipfile.ZipFile, entry: zipfile.ZipInfo, target: Path) -> None:
    left = MAX_BASE
    with archive.open(entry) as source, target.open("xb") as file:
        while piece := source.read(PIECE):
            left -= len(piece)
            if left < 0:
                raise Refused("large")
            file.write(piece)


def do(task: dict[str, Any]) -> bytes:
    path = Path(task["path"])
    with path.open("rb") as file:
        start = file.read(16)
        file.seek(0)
        if start == b"SQLite format 3\0":
            return read_connect(path)
        if start[:4] != b"PK\x03\x04":
            return read_apple(file)
        try:
            archive = zipfile.ZipFile(file)
            entries = [entry for entry in archive.infolist() if not entry.is_dir()]
            if len(entries) > MAX_ENTRIES:
                raise Refused("large")
            bases = [entry for entry in entries if entry.filename.lower().endswith(".db")]
            # The name of the file is in the language of the phone. The one with "cda" has the same in another format.
            texts = [
                entry
                for entry in entries
                if entry.filename.lower().endswith(".xml") and "cda" not in entry.filename.lower()
            ]
            chosen = max(bases or texts, key=lambda entry: entry.file_size, default=None)
            if chosen is None:
                raise Refused("format")
            if chosen.flag_bits & 1:
                raise Refused("locked")
            if chosen.compress_type not in {zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED}:
                raise Refused("broken")
            if bases:
                target = Path(task["folder"]) / "base.db"
                _unpack(archive, chosen, target)
                return read_connect(target)
            with archive.open(chosen) as inner:
                return read_apple(inner)
        except (zipfile.BadZipFile, zlib.error, EOFError, OSError, ValueError) as exc:
            raise Refused("broken") from exc


if __name__ == "__main__":
    serve(do, MAX_BASE)
