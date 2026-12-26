# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Everything in Health from and for other programs.

``.json`` has all of it, in a form that is easy to read for other programs. ``.csv`` and ``.xlsx`` have a row for each value. An import is
looked at first: the same steps run without writing anything. What is there already is left out, and an import can be taken back.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from veil.addons.health.checked import (  # fmt: skip
    COLOURS,
    ICONS,
    KINDS,
    MARKS,
    METRICS,
    PRESSURE,
    WATER,
    day_of,
    key,
    line,
    moment_of,
    number,
    time_of,
    wall,
    words,
)
from veil.addons.health.diary import ALWAYS, Diary
from veil.addons.health.habits import BUILD, QUIT, Habits, last_milestone
from veil.addons.health.schema import (  # fmt: skip
    MAX_A_DAY,
    MAX_HABITS,
    MAX_NAME,
    MAX_NOTE,
    MAX_RUNS,
    MAX_TRACKERS,
    MAX_URGES,
    MAX_VALUES,
)
from veil.addons.health.tables import NOTE, Bundle, read_tables
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.i18n import N, day_text, t
from veil.core.jobs import Job
from veil.core.media.pictures import ask_for_picture
from veil.core.sheets.cells import Cell
from veil.core.sheets.reading import SheetReader
from veil.core.sheets.xlsx_writer import Sheet
from veil.core.workers import WorkerPool

FORMAT, VERSION = "veil-health", 1
SCRIPT = Path(__file__).resolve().with_name("export_worker.py")
MEMORY = 768 * 1024**2
TIMEOUT = 1200.0  # The records of many years are several gigabytes.
MAX_JSON = 64 * 1024**2
HEADS = (N("Day"), N("Time"), N("What"), N("Value"), N("Unit"), N("Note"))
_BROKEN = N("This file could not be read. It may be damaged, or be something else than its name says.")
_STRANGE = N("Veil knows no health data in this file. It reads the export of Apple Health and Health Connect, tables and its own files.")  # fmt: skip
PROBLEMS = {
    b"": _BROKEN, b"?broken": _BROKEN, b"?format": _STRANGE,
    b"?locked": N("This file is protected with a password. Unpack it first, and choose the file that was inside."),
    b"?large": N("This file is too large."),
}  # fmt: skip


@dataclass
class Outcome:
    source: str
    whole: bool
    more: bool
    skipped: int
    known: int
    new: dict[str, int]
    first: str
    last: str
    batch: int = 0
    trackers: Sequence[int | str] = ()
    habits: Sequence[int | str] = ()


class FileReader:
    """Opens files of strangers. The large and dangerous ones only in processes with little memory and time."""

    def __init__(self) -> None:
        self._tables = SheetReader()
        self._workers = WorkerPool(SCRIPT, parallel=1, memory=MEMORY)

    def close(self) -> None:
        self._tables.close()
        self._workers.close()

    def read(self, path: Path, kind: str, own: Mapping[str, str], job: Job) -> Bundle:
        if kind == "export":
            data = ask_for_picture(self._workers, {"path": str(path), "folder": str(job.folder)}, job, TIMEOUT, PROBLEMS)  # fmt: skip
            found = json.loads(data)
            return Bundle(
                found["source"], [(what, day, time, value, second, "") for what, day, time, value, second in found["values"]], [("sleep", day, hours) for day, hours in found["sleep"]],
                whole=found["whole"], more=found["more"],
            )  # fmt: skip
        if path.suffix.lower() == ".json":
            return _own_file(path)
        bundle = read_tables(self._tables.read(path, job), own)
        if not bundle.values and not bundle.marks and not bundle.notes:
            raise Problem(_STRANGE)
        return bundle


def _dicts(value: object, most: int) -> list[dict[str, Any]]:
    return [one for one in value[:most] if isinstance(one, dict)] if isinstance(value, list) else []


def _own_file(path: Path) -> Bundle:
    if path.stat().st_size > MAX_JSON:
        raise Problem(PROBLEMS[b"?large"])
    try:
        given = json.loads(path.read_bytes())
    except (ValueError, RecursionError):
        raise Problem(_BROKEN) from None
    if not isinstance(given, dict) or given.get("format") != FORMAT:
        raise Problem(_STRANGE)
    if given.get("version") != VERSION:
        raise Problem("This file comes from a newer version of Veil. Update Veil first.")
    bundle = Bundle("veil")
    values: Any = [
        (one.get("what"), one.get("day"), one.get("time"), one.get("value"), one.get("second"), one.get("note", ""))
        for one in _dicts(given.get("values"), MAX_VALUES)
    ]  # fmt: skip
    bundle.values = values
    bundle.marks = [(one.get("what"), one.get("day"), one.get("value")) for one in _dicts(given.get("days"), MAX_VALUES)]  # type: ignore[misc]  # fmt: skip
    bundle.notes = {
        str(one.get("day")): str(one.get("text")) for one in _dicts(given.get("notes"), MAX_VALUES)
    }
    bundle.trackers = list(_dicts(given.get("trackers"), MAX_TRACKERS))
    bundle.goals = list(_dicts(given.get("goals"), 1000))
    bundle.habits = list(_dicts(given.get("habits"), MAX_HABITS))
    return bundle


class Importer:
    def __init__(self, database: Database, diary: Diary, habits: Habits) -> None:
        self._database, self._diary, self._habits = database, diary, habits

    def run(self, job: Job, bundle: Bundle, *, write: bool) -> Outcome:
        """Write everything that is new, or only say what would happen."""
        outcome = Outcome(bundle.source, bundle.whole, bundle.more, bundle.skipped, 0, {}, "", "")
        with self._database.transaction():
            rows = self._database.read("SELECT MAX(COALESCE((SELECT MAX(batch) FROM health_values), 0), COALESCE((SELECT MAX(batch) FROM health_marks), 0), COALESCE((SELECT MAX(batch) FROM health_notes), 0)) AS last")  # fmt: skip
            outcome.batch = rows[0]["last"] + 1
            names, outcome.trackers = self._trackers(bundle, write)
            days = [
                *self._values(job, bundle, outcome, write),
                *self._marks(job, bundle, names, outcome, write),
            ]
            for given, text in bundle.notes.items():
                self._note(given, text, outcome, write)
            outcome.habits = self._all_habits(bundle, write)
            if write:
                self._goals(bundle)
        outcome.first, outcome.last = min(days, default=""), max(days, default="")
        return outcome

    def _values(self, job: Job, bundle: Bundle, outcome: Outcome, write: bool) -> Iterator[str]:
        known: Counter[tuple[str, str, str, float]] = Counter()
        a_day: Counter[tuple[str, str]] = Counter()
        for row in self._database.read("SELECT what, day, time, value FROM health_values"):
            known[row["what"], row["day"], row["time"], row["value"]] += 1
            a_day[row["what"], row["day"]] += 1
        room, today = MAX_VALUES - sum(known.values()), self._diary.today()
        for index, (what, given_day, given_time, given, given_second, note) in enumerate(bundle.values):
            if index % 1000 == 0:
                job.check()
                job.progress(done=index)
            try:
                metric = METRICS[what]
                day, clock = day_of(given_day, today).isoformat(), time_of(given_time)
                value = number(given, metric)
                second = float(given_second) if what == PRESSURE and isinstance(given_second, int | float) and 20 <= given_second < value else None  # fmt: skip
            except (Problem, KeyError, TypeError):
                outcome.skipped += 1
                continue
            if what == PRESSURE and second is None:
                outcome.skipped += 1
                continue
            same = (what, day, clock, value)
            if known[same] > 0:
                known[same] -= 1
                outcome.known += 1
                continue
            if room <= 0 or a_day[what, day] >= MAX_A_DAY:
                outcome.more = True
                continue
            room -= 1
            a_day[what, day] += 1
            outcome.new[what] = outcome.new.get(what, 0) + 1
            if write:
                self._database.write("INSERT INTO health_values (what, day, time, value, second, note, batch) VALUES (?, ?, ?, ?, ?, ?, ?)", what, day, clock, value, second, words(note, MAX_NOTE), outcome.batch)  # fmt: skip
            yield day

    def _marks(self, job: Job, bundle: Bundle, names: Mapping[str, str], outcome: Outcome, write: bool) -> Iterator[str]:  # fmt: skip
        """What is once a day. A day that somebody wrote down already keeps its value."""
        known = {
            (row["what"], row["day"]) for row in self._database.read("SELECT what, day FROM health_marks")
        }
        today = self._diary.today()
        kinds = {tracker["what"]: tracker["kind"] for tracker in self._diary.trackers()}
        for index, (given_what, given_day, given) in enumerate(bundle.marks):
            if index % 1000 == 0:
                job.check()
            what = names.get(given_what, given_what) if isinstance(given_what, str) else ""
            try:
                day = day_of(given_day, today).isoformat()
                if what in MARKS:
                    value = number(given, MARKS[what])
                elif (what in kinds or what in names.values()) and isinstance(given, int | float) and abs(given) <= 1e9:  # fmt: skip
                    value = float(given)
                    if kinds.get(what, "number") != "number" and not 0 <= value <= 5:
                        raise Problem("")
                else:
                    raise Problem("")
            except Problem:
                outcome.skipped += 1
                continue
            if (what, day) in known:
                outcome.known += 1
                continue
            known.add((what, day))
            if len(known) > MAX_VALUES:
                outcome.more = True
                break
            shown = what if what in MARKS else "own"
            outcome.new[shown] = outcome.new.get(shown, 0) + 1
            if write:
                self._database.write("INSERT INTO health_marks (what, day, value, batch) VALUES (?, ?, ?, ?)", what, day, value, outcome.batch)  # fmt: skip
            yield day

    def _note(self, given_day: str, text: str, outcome: Outcome, write: bool) -> None:
        try:
            day = day_of(given_day, self._diary.today()).isoformat()
        except Problem:
            outcome.skipped += 1
            return
        if self._database.read("SELECT 1 FROM health_notes WHERE day = ?", day):
            outcome.known += 1
        elif text := words(text, MAX_NOTE):
            outcome.new[NOTE] = outcome.new.get(NOTE, 0) + 1
            if write:
                self._database.write(
                    "INSERT INTO health_notes (day, text, batch) VALUES (?, ?, ?)", day, text, outcome.batch
                )

    def _trackers(self, bundle: Bundle, write: bool) -> tuple[dict[str, str], list[int | str]]:
        """What the trackers of the file are called here. Those that nobody has here are made."""
        known = {(one["name"].casefold(), one["kind"]): one["what"] for one in self._diary.trackers()}
        names, made = {}, []
        for given in _dicts(bundle.trackers, MAX_TRACKERS):
            name, kind, what = line(given.get("name"), MAX_NAME), given.get("kind"), given.get("what")
            if not name or kind not in KINDS or not isinstance(what, str) or what in MARKS or what in METRICS:
                continue
            if (name.casefold(), kind) not in known:
                if len(known) >= MAX_TRACKERS:
                    continue
                number_ = self._diary.save_tracker({"name": name, "kind": kind, "unit": given.get("unit"), **_looks(given)}) if write else 0  # fmt: skip
                known[name.casefold(), kind] = f"t{number_}" if write else f"new:{name}"
                made.append(number_ or name)
            names[what] = known[name.casefold(), kind]
        return names, made

    def _goals(self, bundle: Bundle) -> None:
        """The goals of a file only count if there are none yet."""
        if self._database.read("SELECT 1 FROM health_goals LIMIT 1"):
            return
        for given in _dicts(bundle.goals, 1000):
            what, since = given.get("what"), given.get("since")
            try:
                begins = since if since == ALWAYS else day_of(since).isoformat()
                metric = METRICS[what] if isinstance(what, str) else None
                low, high = (
                    None
                    if given.get(name) is None or metric is None
                    else number(given[name], replace(metric, high=10_000) if what == WATER else metric)
                    for name in ("low", "high")
                )
            except (Problem, KeyError):
                continue
            self._database.write("INSERT OR REPLACE INTO health_goals (what, since, low, high) VALUES (?, ?, ?, ?)", what, begins, low, high)  # fmt: skip

    def _all_habits(self, bundle: Bundle, write: bool) -> list[int | str]:
        known = {(one["name"].casefold(), one["kind"]) for one in self._habits.all()}
        made: list[int | str] = []
        for given in _dicts(bundle.habits, MAX_HABITS):
            name, kind = line(given.get("name"), MAX_NAME), given.get("kind")
            if not name or kind not in {QUIT, BUILD} or (name.casefold(), kind) in known or len(known) >= MAX_HABITS:  # fmt: skip
                continue
            known.add((name.casefold(), kind))
            made.append(self._habit(name, given) if write else name)
        return made

    def _habit(self, name: str, given: Mapping[str, Any]) -> int:
        now = self._diary.now()
        try:
            began = moment_of(given.get("began"), now)
        except Problem:
            began = now
        habit = self._habits.save({"name": name, "kind": given["kind"], "began": wall(began), "archived": given.get("archived") is True, "reason": given.get("reason"), "helps": given.get("helps"), **_looks(given)})  # fmt: skip
        for run in _dicts(given.get("before"), MAX_RUNS):
            try:
                start, end = moment_of(run.get("began"), now), moment_of(run.get("ended"), now)
            except Problem:
                continue
            if start <= end <= began:
                self._database.write("INSERT INTO health_runs (habit, began, ended, note) VALUES (?, ?, ?, ?)", habit, wall(start), wall(end), words(run.get("note"), MAX_NOTE))  # fmt: skip
        for urge in _dicts(given.get("cravings"), MAX_URGES):
            try:
                at, strength = moment_of(urge.get("at"), now), urge.get("strength")
            except Problem:
                continue
            if type(strength) is int and 1 <= strength <= 5:
                self._database.write("INSERT INTO health_urges (habit, at, strength, trigger, note) VALUES (?, ?, ?, ?, ?)", habit, wall(at), strength, line(urge.get("trigger"), MAX_NAME), words(urge.get("note"), MAX_NOTE))  # fmt: skip
        days = given.get("days")
        for day in days[:40_000] if isinstance(days, list) and given["kind"] == BUILD else ():
            try:
                self._habits.tick({"id": habit, "day": day, "done": True})
            except Problem:
                continue
        self._habits.told(habit, last_milestone((now - began).days))
        return habit

    def undo(self, data: Mapping[str, Any]) -> int:
        """Take an import back, with the trackers and habits that it made."""
        batch = key(data.get("batch"))
        with self._database.transaction():
            count = self._database.write("DELETE FROM health_values WHERE batch = ? AND batch != 0", batch)
            count += self._database.write("DELETE FROM health_marks WHERE batch = ? AND batch != 0", batch)
            count += self._database.write("DELETE FROM health_notes WHERE batch = ? AND batch != 0", batch)
            for name, remove in (("trackers", self._diary.remove_tracker), ("habits", self._habits.remove)):
                made = data.get(name)
                for one in made[:MAX_HABITS] if isinstance(made, list) else ():
                    try:
                        remove(one)
                    except Problem:
                        continue  # Somebody deleted it already.
        return count


def _looks(given: Mapping[str, Any]) -> dict[str, str]:
    icon, colour = given.get("icon"), given.get("colour")
    return {"icon": icon if icon in ICONS else "star", "colour": colour if colour in COLOURS else "teal"}


# --- Writing ---


class Exporter:
    def __init__(self, database: Database, diary: Diary, habits: Habits) -> None:
        self._database, self._diary, self._habits = database, diary, habits

    def name(self, form: str) -> str:
        return t("Health until {day}", day=day_text(self._diary.today(), year=True)) + f".{form}"

    def _rows(self, table: str, order: str) -> Iterator[Any]:
        """Piece by piece, so that a long history needs no memory."""
        start, size = 0, 2000
        while rows := self._database.read(f"SELECT * FROM {table} ORDER BY {order} LIMIT ? OFFSET ?", size, start):  # noqa: S608 - fixed names  # fmt: skip
            yield from rows
            start += size

    def table(self, job: Job) -> Iterator[Sequence[Cell]]:
        yield [t(head) for head in HEADS]
        own = {one["what"]: one for one in self._diary.trackers()}
        for index, row in enumerate(self._rows("health_values", "day, time, id")):
            if index % 500 == 0:
                job.check()
                job.progress(done=index)
            metric = METRICS[row["what"]]
            value: Cell = (
                _exact(row["value"]) if row["second"] is None else f"{row['value']:.0f}/{row['second']:.0f}"
            )
            yield [
                date.fromisoformat(row["day"]),
                row["time"],
                t(metric.label),
                value,
                metric.unit,
                row["note"],
            ]
        for row in self._rows("health_marks", "day, what"):
            mark, tracker = MARKS.get(row["what"]), own.get(row["what"])
            if mark or tracker:
                label, unit = (t(mark.label), mark.unit) if mark else (tracker["name"], tracker["unit"]) if tracker else ("", "")  # fmt: skip
                yield [date.fromisoformat(row["day"]), "", label, _exact(row["value"]), unit, ""]
        for row in self._rows("health_notes", "day"):
            yield [date.fromisoformat(row["day"]), "", t("Note"), "", "", row["text"]]

    def sheets(self, job: Job) -> list[Sheet]:
        habits: list[Sequence[Cell]] = [[t("Habit"), t("From"), t("Until"), t("Days"), t("Note")]]
        for habit in self._habits.all():
            habits.append([habit["name"], _moment_cell(habit["began"]), "", habit["days"], habit["reason"]])
            habits += [[habit["name"], _moment_cell(run["began"]), _moment_cell(run["ended"]), run["days"], run["note"]] for run in self._habits.one(habit["id"])["runs"]]  # fmt: skip
        return [Sheet(t("Health"), self.table(job), (12, 8, 20, 12, 9, 40)), Sheet(t("Habits"), habits, (24, 17, 17, 8, 40))]  # fmt: skip

    def document(self, job: Job) -> Iterable[str]:
        """The pieces of the JSON file. All times are those of the clock on the wall."""
        yield f'{{"format": "{FORMAT}", "version": {VERSION}, "made": "{wall(self._diary.now())}",\n'
        units = {what: metric.unit for what, metric in {**METRICS, **MARKS}.items()}
        yield f'"units": {json.dumps(units)},\n'
        trackers = [{name: one[name] for name in ("what", "name", "kind", "unit", "icon", "colour", "archived")} for one in self._diary.trackers()]  # fmt: skip
        yield f'"trackers": {_dump(trackers)},\n"values": ['
        yield from self._list(job, "health_values", "day, time, id", ("what", "day", "time", "value", "second", "note"))  # fmt: skip
        yield '],\n"days": ['
        yield from self._list(job, "health_marks", "day, what", ("what", "day", "value"))
        yield '],\n"notes": ['
        yield from self._list(job, "health_notes", "day", ("day", "text"))
        yield f'],\n"goals": {_dump([dict(row) for row in self._rows("health_goals", "what, since")])},\n"habits": ['  # fmt: skip
        for index, habit in enumerate(self._habits.all()):
            days = [row["day"] for row in self._database.read("SELECT day FROM health_ticks WHERE habit = ? ORDER BY day", habit["id"])]  # fmt: skip
            urges = [dict(row) for row in self._database.read("SELECT at, strength, trigger, note FROM health_urges WHERE habit = ? ORDER BY at", habit["id"])]  # fmt: skip
            runs = [dict(row) for row in self._database.read("SELECT began, ended, note FROM health_runs WHERE habit = ? ORDER BY ended", habit["id"])]  # fmt: skip
            about = {name: habit[name] for name in ("name", "kind", "began", "reason", "helps", "icon", "colour", "archived")}  # fmt: skip
            yield f"{',' if index else ''}\n{_dump({**about, 'before': runs, 'cravings': urges, 'days': days})}"
        yield "]}\n"

    def _list(self, job: Job, table: str, order: str, names: Sequence[str]) -> Iterator[str]:
        for index, row in enumerate(self._rows(table, order)):
            if index % 500 == 0:
                job.check()
            yield f"{',' if index else ''}\n{_dump({name: row[name] for name in names if row[name] not in (None, '')})}"  # fmt: skip


def _dump(value: object) -> str:
    return json.dumps(value, ensure_ascii=False)


def _exact(value: float) -> Decimal:
    return Decimal(f"{value:.3f}".rstrip("0").rstrip("."))


def _moment_cell(text: str) -> str:
    return datetime.fromisoformat(text).strftime("%Y-%m-%d %H:%M")
