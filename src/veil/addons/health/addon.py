# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Health: what somebody writes down about their body and their days. It never judges, and only gives tips if asked."""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping, Sequence
from datetime import date, datetime, timedelta
from typing import Any

from veil.addons.health.about import CHECK_IN, DRINK, MILESTONE
from veil.addons.health.advice import Advice, known
from veil.addons.health.checked import (
    COLOURS,
    ENERGY,
    GONE,
    ICONS,
    MARKS,
    METRICS,
    MOOD,
    PRESSURE,
    SLEEP,
    WATER,
)
from veil.addons.health.diary import DAY, Diary
from veil.addons.health.exchange import Exporter, FileReader, Importer
from veil.addons.health.given import SharedHabits
from veil.addons.health.habits import BUILD, MILESTONES, Habits, milestone_text
from veil.addons.health.tools import HealthTools
from veil.core.calendar_feeds import DatedItem
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.figures import Columns, Details, Figures, Number, Point
from veil.core.finding import Found, Query, best_first
from veil.core.glances import Glance
from veil.core.i18n import N, day_text, many, number_text, t
from veil.core.job import Job, JobHandler
from veil.core.notifications.notes import Action, Note, Reminder
from veil.core.routes import Call, Reply, Route
from veil.core.sheets.cells import write_csv
from veil.core.sheets.xlsx_writer import write_xlsx
from veil.core.times import check_time, read_time

SPANS = (7, 30, 90, 365, 0)  # Days. 0 stands for all of them.
SMOOTH = 7  # Days of the moving average.
STALE = 3600.0  # Veil was off at the time of a reminder. After this, nobody needs it any more.
MAX_NOTES = 2000  # Notes that a search looks at, the newest first.
OUNCE, ROOM = 29.5735295625, 256 * 1024**2
MOODS = (N("Very bad"), N("Bad"), N("Fine"), N("Good"), N("Very good"))
FILE_KINDS = ("export", "table", "text")


class HealthAddon(SharedHabits, HealthTools):
    def __init__(self, context: AddonContext, clock: Callable[[], float] = time.time) -> None:
        super().__init__(context)
        self._clock = clock
        for name in ("water_from", "water_until", "check_in_at"):
            context.settings.checks[name] = check_time
        self.diary = Diary(context.database, clock)
        self.habits = Habits(context.database, self.diary.now)
        self.importer = Importer(context.database, self.diary, self.habits)
        self.exporter = Exporter(context.database, self.diary, self.habits)
        self._files = FileReader()

    def close(self) -> None:
        self._files.close()

    @property
    def job_handlers(self) -> Mapping[str, JobHandler]:
        return {
            "import": JobHandler(run=self._run_import, timeout=3600.0, max_bytes=8 * ROOM),
            "export": JobHandler(run=self._run_export, timeout=1800.0, max_bytes=2 * ROOM),
        }

    @property
    def routes(self) -> Sequence[Route]:
        diary, habits, changing = self.diary, self.habits, self._changing
        return (
            Route("GET", "day", self._day),
            Route("GET", "body", lambda call: {**self._basics(), "newest": diary.newest(), "goals": self._goals()}),
            Route("GET", "values", lambda call: diary.listed(call.text("what", 20), call.text("before", 40))),
            Route("GET", "trends", self._trends),
            Route("GET", "tips", self._tips),
            Route("POST", "tips", changing(self._switch_tips)),
            Route("GET", "habits", lambda call: {**self._basics(), "habits": habits.all()}),
            Route("GET", "habit/{id}", lambda call: {**self._basics(), **habits.one(call.params["id"])}),
            Route("POST", "add", changing(lambda call: {"id": diary.add(call.data)})),
            Route("POST", "remove", changing(_plain(lambda data: diary.remove(data.get("id"))))),
            Route("POST", "check-in", changing(_plain(diary.check_in))),
            Route("POST", "goal", changing(_plain(diary.set_goal))),
            Route("POST", "cups", changing(_plain(lambda data: diary.save_cups(data.get("cups"))))),
            Route("POST", "tracker/save", changing(lambda call: {"id": diary.save_tracker(call.data)})),
            Route("POST", "tracker/remove", changing(_plain(lambda data: diary.remove_tracker(data.get("id"))))),
            Route("POST", "habit/save", changing(lambda call: {"id": habits.save(call.data)})),
            Route("POST", "habit/remove", changing(_plain(lambda data: habits.remove(data.get("id"))))),
            Route("POST", "habit/again", changing(_plain(habits.start_again))),
            Route("POST", "habit/again/undo", changing(_plain(lambda data: habits.undo_start(data.get("id"))))),
            Route("POST", "habit/tick", changing(_plain(habits.tick))),
            Route("POST", "habit/run/remove", changing(_plain(lambda data: habits.remove_run(data.get("id"))))),
            Route("POST", "urge", changing(_plain(habits.feel))),
            Route("POST", "urge/remove", changing(_plain(lambda data: habits.remove_urge(data.get("id"))))),
            Route("POST", "import", self._import),
            Route("POST", "import/undo", changing(lambda call: {"count": self.importer.undo(call.data)})),
            Route("POST", "export", self._export),
            Route("POST", "keep", lambda call: {"name": self.context.keep_result(call.text("job", 64), call.text("keeper", 50))}),
        )  # fmt: skip

    def _changing(self, handler: Callable[[Call], Reply]) -> Callable[[Call], Reply]:
        def handle(call: Call) -> Reply:
            reply = handler(call)
            self._changed()
            return reply

        return handle

    def _changed(self) -> None:
        """The pages on other devices show the new state, and the next reminder is the right one."""
        self.plan_reminders(self._clock())
        if self.diary.water_goal(self.diary.today()) <= self._drunk(self.diary.today()):
            self.context.withdraw_note(DRINK)
        if self.diary.checked_in(self.diary.today()):
            self.context.withdraw_note(CHECK_IN)
        self.context.tell_pages()

    # --- Reading ---

    def _basics(self) -> dict[str, Any]:
        settings = self.context.settings
        return {
            "today": self.diary.today().isoformat(), "now": self.diary.now().strftime("%H:%M"), "icons": ICONS, "colours": COLOURS,
            "pounds": settings.get("weight_unit") != "Kilograms and centimeters", "ounces": settings.get("drink_unit") != "Milliliters",
            "trackers": self.diary.trackers(), "milestones": MILESTONES,
        }  # fmt: skip

    def _goals(self) -> dict[str, list[float | None]]:
        today = self.diary.today()
        found = {what: list(self.diary.goal(what, today)) for what in METRICS}
        return {what: goal for what, goal in found.items() if goal != [None, None]} | {WATER: [self.diary.water_goal(today), None]}  # fmt: skip

    def _tips(self, call: Call) -> Reply:
        """Suggestions, only for somebody who asked for them."""
        basics = self._basics()
        if not self.context.settings.get("tips"):
            return {**basics, "on": False, "tips": [], "goals": {}}
        advice = Advice(
            known(self.diary, self.habits.all()), pounds=basics["pounds"], ounces=basics["ounces"]
        )
        return {**basics, "on": True, "tips": [vars(tip) for tip in advice.all()], "goals": self._goals()}

    def _switch_tips(self, call: Call) -> Reply:
        on = call.data.get("on") is True
        if on and call.data.get("understood") is not True:
            raise Problem("Please confirm first that you read what the tips are.")
        self.context.settings.set("tips", on)
        return {}

    def _day(self, call: Call) -> Reply:
        """Everything for the first page: one day, and how the habits go."""
        today = self.diary.today()
        try:
            day = date.fromisoformat(call.text("day", 10)) if call.text("day", 10) else today
        except ValueError:
            raise Problem(GONE, status=404) from None
        if not day.year >= 1900 or day > today:
            raise Problem(GONE, status=404)
        return {
            **self._basics(), **self.diary.day(day), "cups": self.diary.cups(), "streak": self.diary.water_streak(),
            "newest": self.diary.newest(), "habits": [habit for habit in self.habits.all() if not habit["archived"]],
        }  # fmt: skip

    def _trends(self, call: Call) -> Reply:
        """One line over time, with its average, and beside it the numbers of another tool."""
        what, days, today = call.text("what", 20) or MOOD, call.number("days", 30), self.diary.today()
        trackers = {tracker["what"] for tracker in self.diary.trackers()}
        if what not in {*METRICS, *MARKS, *trackers} or days not in SPANS:
            raise Problem(GONE, status=404)
        first = today - timedelta(days=days - 1) if days else date(1900, 1, 1)
        # The average of the first day needs the days before it.
        values = self.diary.daily(what, first - timedelta(days=SMOOTH) if days else first, today)
        shown = {day: value for day, value in values.items() if day >= first}
        lower = self.diary.lower(first, today) if what == PRESSURE else {}
        beside, others = None, self.context.other_measures
        source, _, measure = call.text("beside", 80).partition(".")
        if source and (found := others.read(source, measure, first, today)) is not None:
            beside = [[day.isoformat(), value] for day, value in found.items()]
        return {
            **self._basics(), "what": what, "days": days, "used": self._used(),
            "points": [{"day": day.isoformat(), "value": value, "mean": _mean(values, day), "low": lower.get(day)} for day, value in shown.items()],
            "goal": [self.diary.water_goal(today), None] if what == WATER else list(self.diary.goal(what, today)),
            "others": others.offered(), "beside": beside,
        }  # fmt: skip

    def _used(self) -> list[str]:
        """What has any value at all."""
        database = self.context.database
        rows = [*database.read("SELECT DISTINCT what FROM health_values"), *database.read("SELECT DISTINCT what FROM health_marks")]  # fmt: skip
        return [row["what"] for row in rows]

    def _drunk(self, day: date) -> float:
        return self.diary.daily(WATER, day, day).get(day, 0.0)

    # --- Other programs ---

    def _import(self, call: Call) -> Reply:
        (file, *_) = self.context.inputs.open_all([call.data.get("file")], FILE_KINDS)
        params = {"file": file.ref, "write": call.data.get("write") is True}
        return {"job": self.context.submit("import", params, title=t("Reading “{name}”", name=file.name)).snapshot()}  # fmt: skip

    def _run_import(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        file = self.context.inputs.open(params["file"])
        own = {tracker["name"].casefold(): tracker["what"] for tracker in self.diary.trackers()}
        job.check(0)
        outcome = self.importer.run(job, self._files.read(file.path, file.kind, own, job), write=params["write"] is True)  # fmt: skip
        if params["write"] is True:
            self._changed()
        return vars(outcome)

    def _export(self, call: Call) -> Reply:
        form = call.text("format", 5)
        if form not in {"csv", "json", "xlsx"}:
            raise Problem("Choose a format.")
        return {"job": self.context.submit("export", {"format": form}, title=t("Exporting your health data")).snapshot()}  # fmt: skip

    def _run_export(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        job.check(ROOM)
        name = self.exporter.name(params["format"])
        path = job.folder / name
        if params["format"] == "xlsx":
            with path.open("wb") as file:
                write_xlsx(file, self.exporter.sheets(job))
        else:
            with path.open("w", encoding="utf-8", newline="") as text:
                if params["format"] == "csv":
                    write_csv(text, self.exporter.table(job))
                else:
                    text.writelines(self.exporter.document(job))
        job.file = name
        return {"size": path.stat().st_size}

    # --- Reminders ---

    def settings_changed(self, name: str) -> None:
        self.plan_reminders(self._clock())

    def _at(self, day: date, name: str) -> datetime:
        hour, minute = read_time(self.context.settings.get(name)) or (9, 0)
        return datetime(day.year, day.month, day.day, hour, minute)

    def _next_drink(self, now: datetime) -> datetime:
        """The next moment at which somebody could need a drink: some hours after the last one, and never at night."""
        today = now.date()
        tomorrow = self._at(today + DAY, "water_from")
        if self._drunk(today) >= self.diary.water_goal(today):
            return tomorrow
        begin, end = self._at(today, "water_from"), self._at(today, "water_until")
        every = timedelta(hours=self.context.settings.get("water_every"))
        rows = self.context.database.read("SELECT MAX(time) AS last FROM health_values WHERE what = ? AND day = ? AND time <= ?", WATER, today.isoformat(), now.strftime("%H:%M"))  # fmt: skip
        at = max(begin, datetime.fromisoformat(f"{today}T{rows[0]['last']}") + every) if rows[0]["last"] else begin  # fmt: skip
        while at <= now:
            at += every
        return at if at <= end else tomorrow

    def plan_reminders(self, now: float) -> None:
        """One planned reminder of each kind, for the next moment at which there is something to say."""
        moment = datetime.fromtimestamp(now)
        today = moment.date()
        self.context.remind(Reminder(DRINK, N("Time for some water"), key="next-drink", at=self._next_drink(moment).timestamp(), path="today"))  # fmt: skip
        evening = self._at(today, "check_in_at")
        if evening <= moment or self.diary.checked_in(today):
            evening = self._at(today + DAY, "check_in_at")
        self.context.remind(Reminder(CHECK_IN, N("How was your day?"), key="next-check-in", at=evening.timestamp(), path="today"))  # fmt: skip
        if step := self.habits.next_moment(moment):
            self.context.remind(Reminder(MILESTONE, N("A milestone"), key="next-milestone", at=step[0].timestamp(), path="habits"))  # fmt: skip
        else:
            self.context.cancel_reminder("next-milestone")

    def reminder_due(self, reminder: Reminder) -> Note | None:
        now = self._clock()
        self.plan_reminders(now)
        today, late = self.diary.today(), now - reminder.at > STALE
        if reminder.topic == MILESTONE:
            return self._milestone_note()
        if reminder.topic == CHECK_IN:
            if self.diary.checked_in(today) or datetime.fromtimestamp(reminder.at).date() != today:
                return None
            return Note(CHECK_IN, t("How was your day?"), t("Write it down in ten seconds."), path="today", key=CHECK_IN)  # fmt: skip
        left = self.diary.water_goal(today) - self._drunk(today)
        if late or left <= 0:
            return None
        cup = self._usual_cup()
        drank = Action("drank", t("Drank {amount}", amount=self._volume(cup)))
        return Note(DRINK, t("Time for some water"), t("{amount} left until your goal of today.", amount=self._volume(left)), path="today", key=DRINK, actions=(drank,))  # fmt: skip

    def _milestone_note(self) -> Note | None:
        """One note for all milestones of now. Those that are long over are no news."""
        reached = self.habits.reached()
        for row, days in reached:
            self.habits.told(row["id"], days)
        now = self.diary.now()
        said = [
            f"{row['name']}: {milestone_text(days)}" for row, days in reached
            if now - datetime.fromisoformat(row["began"]) - timedelta(days=days) < 2 * DAY
        ]  # fmt: skip
        if not said:
            return None
        return Note(MILESTONE, t("You reached a milestone"), t("Well done. Look at it in Health."), private=", ".join(said), path="habits", key=f"{MILESTONE}:{now:%Y-%m-%d}")  # fmt: skip

    def note_action(self, key: str, action: str) -> None:
        if key == DRINK and action == "drank":
            self.diary.add({"what": WATER, "value": self._usual_cup()})
            self._changed()

    def _usual_cup(self) -> int:
        """What somebody drank last, or the first cup."""
        rows = self.context.database.read("SELECT value FROM health_values WHERE what = ? ORDER BY id DESC LIMIT 1", WATER)  # fmt: skip
        return round(rows[0]["value"]) if rows else int(self.diary.cups()[0]["amount"])

    def _volume(self, amount: float) -> str:
        if self.context.settings.get("drink_unit") != "Milliliters":
            return f"{number_text(round(amount / OUNCE))} fl oz"
        return f"{number_text(round(amount))} ml" if amount < 1000 else f"{number_text(round(amount / 1000, 1), 1)} l"  # fmt: skip

    # --- For other parts of Veil ---

    def dated_items(self, feed: str, first: date, last: date) -> Sequence[DatedItem]:
        if feed == "milestones":
            return [
                DatedItem(t("Milestone: {time}", time=milestone_text(days)), day, path=f"habit/{row['id']}", icon="flame", done=day <= self.diary.today())
                for row, day, days in self.habits.milestones(first, last)
            ]  # fmt: skip
        if feed == "water":
            drunk = self.diary.daily(WATER, first, last)
            return [DatedItem(t("Water goal reached"), day, text=self._volume(amount), path=f"day/{day}", icon="glass-water", done=True) for day, amount in drunk.items() if amount >= self.diary.water_goal(day)]  # fmt: skip
        marks = {what: self.diary.daily(what, first, last) for what in MARKS}
        found = []
        for day in sorted({day for days in marks.values() for day in days}):
            said = []
            if (hours := marks[SLEEP].get(day)) is not None:
                said.append(t("{hours} hours of sleep", hours=number_text(round(hours, 1), 1)))
            if mood := marks[MOOD].get(day):
                said.append(t("Mood: {word}", word=t(MOODS[int(mood) - 1])))
            if energy := marks[ENERGY].get(day):
                said.append(t("Energy: {number} of 5", number=int(energy)))
            found.append(DatedItem(" · ".join(said), day, path=f"day/{day}", icon="smile"))
        return found

    def measured(self, measure: str, first: date, last: date) -> Mapping[date, float]:
        found = self.diary.daily(measure, first, last)
        return {day: value / 1000 for day, value in found.items()} if measure == WATER else found

    def find_items(self, query: Query) -> Sequence[Found]:
        rows = self.context.database.read("SELECT day, text FROM health_notes ORDER BY day DESC LIMIT ?", MAX_NOTES)  # fmt: skip
        found = [Found(habit["name"], f"habit/{habit['id']}", t("Habit"), "flame") for habit in self.habits.all() if query.fits(habit["name"])]  # fmt: skip
        found += [Found(one["name"], f"trends/{one['what']}", t("Custom tracker"), "chart-line") for one in self.diary.trackers() if query.fits(one["name"])]  # fmt: skip
        found += [Found(row["text"][:80], f"day/{row['day']}", day_text(date.fromisoformat(row["day"]), year=True), "smile") for row in rows if query.fits(row["text"])]  # fmt: skip
        return best_first(found, query)

    def glance(self, name: str) -> Glance | None:
        """The names of habits stay out of the homepage, because other people may see it as well."""
        today = self.diary.today()
        if name == "water":
            goal, drunk = self.diary.water_goal(today), self._drunk(today)
            return Glance(self._volume(drunk), t("of {goal} today", goal=self._volume(goal)), "today", min(1.0, drunk / goal))  # fmt: skip
        if name == "days":
            done = self.diary.checked_in(today)
            return Glance(t("Written down") if done else t("How are you?"), t("Thank you for looking after yourself") if done else t("Takes ten seconds"), "today")  # fmt: skip
        habits = [habit for habit in self.habits.all() if not habit["archived"]]
        if name == "today":
            steps = [self.diary.checked_in(today), self._drunk(today) >= self.diary.water_goal(today), *(habit["today"] for habit in habits if habit["kind"] == BUILD)]  # fmt: skip
            ready = steps.count(True)
            return Glance(t("{done} of {all} done", done=number_text(ready), all=number_text(len(steps))), t("Check-in, water and habits"), "today", ready / len(steps))  # fmt: skip
        if not habits:
            return None
        best = max(habits, key=lambda habit: habit["days"])
        return Glance(many(best["days"], "One day", "{n} days"), t("Next milestone: {time}", time=milestone_text(best["next"])), "habits", best["days"] / best["next"])  # fmt: skip

    def insight(self, first: date, last: date) -> Details:
        """How often the goal for water was reached. The names of habits and the weight stay out of the statistics."""
        drunk, streak = self.diary.daily(WATER, first, last), self.diary.water_streak()
        numbers = [
            Number(t("Days with enough water"), number_text(sum(value >= self.diary.water_goal(day) for day, value in drunk.items()))),
            Number(t("Days in a row with enough water"), number_text(streak["now"])),
            Number(t("Longest streak"), many(streak["longest"], "One day", "{n} days")),
        ]  # fmt: skip
        habits = [habit for habit in self.habits.all() if not habit["archived"]]
        if habits:
            numbers.append(Number(t("Longest current streak"), many(max(habit["days"] for habit in habits), "One day", "{n} days")))  # fmt: skip
        return Details(numbers)

    def figures(self) -> Figures | None:
        """The names of habits and the weight stay out of the statistics."""
        today = self.diary.today()
        streak = self.diary.water_streak()
        drunk = self.diary.daily(WATER, today - timedelta(days=13), today)
        checked = len(self.diary.daily(MOOD, today - timedelta(days=29), today).keys() | self.diary.daily(SLEEP, today - timedelta(days=29), today).keys())  # fmt: skip
        habits = [habit for habit in self.habits.all() if not habit["archived"]]
        if not drunk and not checked and not habits and not streak["reached"]:
            return None
        numbers = [Number(t("Days in a row with enough water"), number_text(streak["now"])), Number(t("Check-ins in the last 30 days"), number_text(checked))]  # fmt: skip
        if habits:
            numbers.append(Number(t("Longest current streak"), many(max(habit["days"] for habit in habits), "One day", "{n} days")))  # fmt: skip
        points = [Point((day := today - timedelta(days=back)).isoformat(), drunk.get(day, 0) / 1000) for back in range(13, -1, -1)]  # fmt: skip
        return Figures(numbers, Columns(t("Water of each day"), points, "l") if drunk else None)


def _mean(values: Mapping[date, float], day: date) -> float:
    """The average of a week that ends with this day. Days without a value do not count."""
    week = [values[one] for back in range(SMOOTH) if (one := day - timedelta(days=back)) in values]
    return sum(week) / len(week)


def _plain(do: Callable[[dict[str, Any]], object]) -> Callable[[Call], Reply]:
    def handle(call: Call) -> Reply:
        do(call.data)
        return {}

    return handle
