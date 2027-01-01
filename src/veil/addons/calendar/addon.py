# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Calendar: appointments of this Veil, of calendars elsewhere, and dates of other addons."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Any

from veil.addons.calendar import events, ics
from veil.addons.calendar.about import SOON
from veil.addons.calendar.book import ALL, Book, Calendar, check_colour
from veil.addons.calendar.countdowns import Countdowns
from veil.addons.calendar.events import Event
from veil.addons.calendar.given import SharedEvents
from veil.addons.calendar.schema import COLOURS, MAX_DAYS, MAX_EVENTS
from veil.addons.calendar.sync import DAV, Source, Sync
from veil.addons.calendar.tools import CalendarTools
from veil.core.calendar_feeds import MAX_DAYS as FEED_DAYS
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.finding import Found, Query, best_first
from veil.core.glances import Glance
from veil.core.i18n import day_text, many, number_text, t
from veil.core.job import UNFINISHED, Job, JobHandler
from veil.core.notifications.notes import Note, Reminder
from veil.core.routes import Call, Reply, Route

NEXT = "next"  # The key of the one reminder that is planned.
AHEAD = 400  # Days in which the next reminder is looked for.
STALE = 3600.0  # After this, nobody needs to hear that something began.
MAX_BODY = 256 * 1024
MAX_FOUND = 12


class CalendarAddon(SharedEvents, CalendarTools):
    def __init__(self, context: AddonContext, clock: Callable[[], float] = time.time) -> None:
        super().__init__(context)
        self._clock = clock
        self.countdowns = Countdowns(context.database)
        self.book = Book(context.database, lambda: self._clock())
        self.sync = Sync(context, self.book, self._changed, lambda: self._clock())
        self._lock = threading.Lock()
        self._running: dict[int, str] = {}  # The task of each source.
        if not self.book.calendars():
            self.book.add_calendar(t("My calendar"), "teal")
        self._plan_update()

    def _plan_update(self) -> None:
        """Call this after every change of what is updated by itself."""
        self.context.wake_at(self.sync.next_time())

    def time_has_come(self) -> None:
        for source in self.sync.due():
            self._start(source, background=True)
        self._plan_update()

    @property
    def job_handlers(self) -> Mapping[str, JobHandler]:
        return {
            "update": JobHandler(self._run_update, parallel=2, timeout=1800.0, keep=60.0),
            "import": JobHandler(self._run_import, timeout=600.0),
        }

    @property
    def routes(self) -> Sequence[Route]:
        return (
            Route("GET", "state", self._state),
            Route("GET", "range", self._range),
            Route("GET", "event/{id}", self._event),
            Route("GET", "export", self._export),
            Route("GET", "countdowns", self._countdowns),
            Route("POST", "countdown", self._changing(self._countdown)),
            Route("POST", "countdown/remove", self._changing(self._remove_countdown)),
            Route("POST", "save", self._changing(lambda call: {"event": self.book.save(call.data)}), max_body=MAX_BODY),
            Route("POST", "remove", self._changing(self._remove)),
            Route("POST", "calendar", self._changing(self._calendar)),
            Route("POST", "calendar/remove", self._changing(self._remove_calendar)),
            Route("POST", "overlay", self._changing(self._overlay)),
            Route("POST", "connect", self._connect),
            Route("POST", "connection", self._changing(self._connection)),
            Route("POST", "connection/remove", self._changing(self._disconnect)),
            Route("POST", "update", self._update),
            Route("POST", "import", self._import),
        )  # fmt: skip

    def _changed(self) -> None:
        self.plan_reminders(self._clock())
        self.context.tell_pages()

    def _changing(self, handler: Callable[[Call], Reply]) -> Callable[[Call], Reply]:
        def handle(call: Call) -> Reply:
            reply = handler(call)
            self._changed()
            self._send_changes()
            return reply

        return handle

    # --- Reading ---

    def _state(self, call: Call) -> Reply:
        chosen = self._chosen()
        return {
            "today": self.book.now().date().isoformat(), "now": events.moment(self.book.now(), False), "colours": list(COLOURS),
            "calendars": [{**calendar.public(), "count": self.book.count(calendar.id)} for calendar in self.book.calendars()],
            "connections": [source.public(self.sync.waiting(source.id), self._busy(source.id)) for source in self.sync.all()],
            "overlays": [{**feed, "colour": chosen.get((feed["source"], feed["feed"]), "")} for feed in self.context.calendar_feeds.offered()],
        }  # fmt: skip

    def _chosen(self) -> dict[tuple[str, str], str]:
        return {(row["source"], row["feed"]): row["colour"] for row in self.context.database.read("SELECT * FROM calendar_overlays")}  # fmt: skip

    def _range(self, call: Call) -> Reply:
        """Everything between two days: events, and what the chosen tools have."""
        first, last = _day(call.text("first", 10)), _day(call.text("last", 10))
        if not 0 <= (last - first).days < min(MAX_DAYS, FEED_DAYS):
            raise Problem("Choose a shorter time.")
        found, more = self.book.between(first, last)
        failed = []
        for feed in self.context.calendar_feeds.offered():
            if not (colour := self._chosen().get((feed["source"], feed["feed"]))):
                continue
            read = self.context.calendar_feeds.read(feed["source"], feed["feed"], first, last)
            more |= read["more"]
            if read["failed"]:
                failed.append(feed["name"])
            found += [_overlaid(item, feed, colour) for item in read["items"]]
        return {
            "events": found, "more": more, "failed": failed, "today": self.book.now().date().isoformat(), "now": events.moment(self.book.now(), False),
            "calendars": [calendar.public() for calendar in self.book.calendars()],
        }  # fmt: skip

    def _countdowns(self, call: Call) -> Reply:
        now = self.book.now()
        return {"today": now.date().isoformat(), "now": events.moment(now, False), "countdowns": self.countdowns.public()}  # fmt: skip

    def _countdown(self, call: Call) -> Reply:
        self.countdowns.save(_id(call.data.get("id")), call.data)
        return {}

    def _remove_countdown(self, call: Call) -> Reply:
        self.countdowns.remove(_id(call.data.get("id")))
        return {}

    def _event(self, call: Call) -> Reply:
        return {"event": self.book.detail(_id(call.params["id"]), call.text("at", 30))}

    def _export(self, call: Call) -> Reply:
        if number := _id(call.data.get("calendar")):
            calendar = self.book.calendar(number)
            found, name = self.book.all(calendar.id), calendar.name
        else:
            event = self.book.one(_id(call.data.get("event")))
            calendar = self.book.calendar(event.calendar)
            found, name = self.book.of(calendar.id, event.uid), event.title
        data = events.write(found, self.book.described(calendar.id), datetime.now(UTC), calendar.name)
        return {"name": f"{name}.ics", "text": data.decode("utf-8")}

    # --- Changing ---

    def _remove(self, call: Call) -> Reply:
        self.book.remove(_id(call.data.get("id")), call.text("moment", 30), call.text("scope", 10) or ALL)
        return {}

    def _calendar(self, call: Call) -> Reply:
        number = _id(call.data.get("id"))
        calendar = self.book.change_calendar(number, call.data) if number else self.book.add_calendar(call.data.get("name"), call.data.get("colour"))  # fmt: skip
        return {"calendar": calendar.public()}

    def _remove_calendar(self, call: Call) -> Reply:
        self.book.remove_calendar(_id(call.data.get("id")))
        return {}

    def _overlay(self, call: Call) -> Reply:
        """Show the dates of a tool in a colour, or not at all."""
        source, feed = call.text("source", 60), call.text("feed", 40)
        if (source, feed) not in {
            (item["source"], item["feed"]) for item in self.context.calendar_feeds.offered()
        }:
            raise Problem("These dates are no longer available.", status=404)
        if not call.data.get("colour"):
            self.context.database.write("DELETE FROM calendar_overlays WHERE source = ? AND feed = ?", source, feed)  # fmt: skip
        else:
            colour = check_colour(call.data["colour"])
            self.context.database.write("INSERT INTO calendar_overlays VALUES (?, ?, ?) ON CONFLICT DO UPDATE SET colour = excluded.colour", source, feed, colour)  # fmt: skip
        return {}

    # --- Calendars elsewhere ---

    def _connect(self, call: Call) -> Reply:
        source = self.sync.add(call.data)
        return {"job": self._start(source, first=True).snapshot()}

    def _connection(self, call: Call) -> Reply:
        source = self.sync.change(_id(call.data.get("id")), call.data)
        self._plan_update()
        if call.data.get("password"):
            self._start(source)
        return {}

    def _disconnect(self, call: Call) -> Reply:
        source = self.sync.get(_id(call.data.get("id")))
        self.sync.remove(source.id)
        self._plan_update()
        return {}

    def _update(self, call: Call) -> Reply:
        return {"job": self._start(self.sync.get(_id(call.data.get("id")))).snapshot()}

    def _busy(self, source_id: int) -> str:
        job = self.context.job(self._running.get(source_id, ""))
        return job.id if job and job.state in UNFINISHED else ""

    def _start(self, source: Source, *, first: bool = False, background: bool = False) -> Job:
        """Update a source, unless that happens already."""
        with self._lock:
            if (busy := self._busy(source.id)) and (job := self.context.job(busy)):
                return job if background else self.context.hurry(job)
            job = self.context.submit(
                "update",
                {"source": source.id, "first": first},
                title=t("Update {name}", name=source.name or source.host),
                background=background,
            )
            self._running = {**self._running, source.id: job.id}
            return job

    def _run_update(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        job.told = True  # The page of the calendars says how it went. Nobody wants to hear about each one.
        try:
            result = self.sync.run(job, params["source"], first=params["first"])
        finally:
            self._plan_update()
        return result

    def _send_changes(self) -> None:
        """Tell the servers at once what was changed here. If that fails, the next update does it."""
        for source in self.sync.all():
            if source.kind == DAV and not source.stopped and self.sync.waiting(source.id):
                self._start(source)

    # --- Files ---

    def _import(self, call: Call) -> Reply:
        (file, *_) = self.context.inputs.open_all(call.data.get("files"), ("calendar",))
        number = _id(call.data.get("calendar"))
        if number and self.book.calendar(number).kind != "local":
            raise Problem("Files can only be added to calendars that are in Veil.")
        params = {"file": file.ref, "calendar": number, "name": call.text("name", 100)}
        return {
            "job": self.context.submit(
                "import", params, title=t("Add “{name}”", name=file.name[:100])
            ).snapshot()
        }

    def _run_import(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        (file, *_) = self.context.inputs.open_all([params["file"]], ("calendar",))
        if file.path.stat().st_size > ics.MAX_FILE:
            raise Problem(t("This file is larger than {most} MB.", most=ics.MAX_FILE // 1024**2))
        try:
            loaded = events.load(file.path.read_bytes())
        except ics.BadCalendar:
            raise Problem("Veil could not read this calendar file. It may be damaged, or something else.") from None  # fmt: skip
        if not loaded.events:
            raise Problem("There are no events in this file.")
        job.check()
        calendar = self._take(params, loaded, file.name.rsplit(".", 1)[0])
        self._changed()
        return {"events": len({event.uid for event in loaded.events}), "left": loaded.left, "calendar": calendar.id, "name": calendar.name}  # fmt: skip

    def _take(self, params: dict[str, Any], loaded: events.Loaded, name: str) -> Calendar:
        with self.context.database.transaction():
            if params["calendar"]:
                calendar = self.book.calendar(params["calendar"])
            else:
                used = {item.colour for item in self.book.calendars()}
                colour = next((colour for colour in COLOURS if colour not in used), COLOURS[0])
                calendar = self.book.add_calendar(params["name"] or loaded.name or name[:100], colour)
            if self.book.count(calendar.id) + len(loaded.events) > MAX_EVENTS:
                raise Problem(t("One calendar has room for {most} events.", most=number_text(MAX_EVENTS)))
            self.book.keep_zones(calendar.id, loaded.zones)
            self.book.put(calendar.id, loaded.events)
            return calendar

    # --- Reminders ---

    def _remindable(self) -> list[Event]:
        """Events with reminders that are not over yet."""
        today = (self.book.now().date() - timedelta(days=2)).isoformat()
        rows = self.context.database.read(
            "SELECT e.id FROM calendar_events e JOIN calendar_calendars c ON c.id = e.calendar WHERE c.remind = 1 AND e.reminders != '[]' AND e.last >= ?", today
        )  # fmt: skip
        return [self.book.one(row["id"]) for row in rows]

    def plan_reminders(self, now: float) -> None:
        """There is only ever one planned reminder, for the next moment at which there is something to say."""
        after = datetime.fromtimestamp(now)
        soonest: datetime | None = None
        for event in self._remindable():
            first = after.date() - timedelta(days=2)
            for at in self.book.starts(event, first, first + timedelta(days=AHEAD)):
                begins = self.book.here(event, at)
                if soonest and begins - timedelta(minutes=max(event.reminders)) >= soonest:
                    break
                times = [
                    time
                    for minutes in event.reminders
                    if (time := begins - timedelta(minutes=minutes)) > after
                ]
                if times:
                    soonest = min([*times, *([soonest] if soonest else [])])
        if soonest is None:
            self.context.cancel_reminder(NEXT)
        else:
            self.context.remind(Reminder(SOON, t("Something is coming up"), key=NEXT, at=soonest.timestamp()))

    def reminder_due(self, reminder: Reminder) -> Note | None:
        """Say everything whose time came since then, unless it is over."""
        now = self._clock()
        self.plan_reminders(now)
        since, until = datetime.fromtimestamp(reminder.at - 1), datetime.fromtimestamp(now)
        found: list[tuple[datetime, Event, datetime]] = []
        for event in self._remindable():
            first = since.date() - timedelta(days=2)
            for at in self.book.starts(event, first, until.date() + timedelta(days=30)):
                begins = self.book.here(event, at)
                if any(since <= begins - timedelta(minutes=minutes) <= until for minutes in event.reminders):
                    ends = self.book.here(event, at + event.length) + timedelta(
                        days=1 if event.all_day else 0
                    )
                    if max(ends, begins + timedelta(seconds=STALE)) > until:
                        found.append((begins, event, at))
        if not found:
            return None
        found.sort(key=lambda item: item[0])
        begins, event, at = found[0]
        names = ", ".join(event.title or t("Untitled") for _, event, _ in found[:5])
        when = _how_soon(begins, until, event.all_day)
        text = (
            when
            if len(found) == 1
            else t(
                "{count} events. The first one: {lower}{when}",
                count=len(found),
                lower=when[0].lower(),
                when=when[1:],
            )
        )
        open_titles = self.context.settings.get("titles")
        path = (
            f"event/{event.id}/{event.name(at)}".replace(":", "%3A")
            if len(found) == 1
            else f"day/{begins.date()}"
        )
        return Note(
            SOON, names if open_titles else t("Something is coming up"), text, private="" if open_titles else names, path=path,
            key=f"{SOON}:{events.moment(datetime.fromtimestamp(reminder.at), False)}",
        )  # fmt: skip

    # --- For other parts of Veil ---

    def _next(self) -> tuple[dict[str, Any], int] | None:
        """What comes next, and how much more there is on the same day."""
        now = self.book.now()
        today, wall = now.date(), events.moment(now, False)
        found = [
            item for item in self.book.between(today, today + timedelta(days=60))[0]
            if (item["finish"] >= today.isoformat() if item["all_day"] else item["finish"] >= wall)
        ]  # fmt: skip
        if not found:
            return None
        # Something that began days ago and goes on is less interesting than what begins now.
        first = min(found, key=lambda item: (item["start"] < today.isoformat(), item["start"]))
        return first, sum(item["start"][:10] == first["start"][:10] for item in found) - 1

    def glance(self, name: str) -> Glance | None:
        if name == "countdown":
            if (nearest := self.countdowns.next(self.book.now().date())) is None:
                return None
            one, days = nearest
            return Glance(t("Today") if days == 0 else many(days, "One day", "{n} days"), one.name, "dates/until")  # fmt: skip
        found = self._next()
        if found is None:
            return None
        item, more = found
        start = datetime.fromisoformat(item["start"])
        when = _how_soon(start, self.book.now(), item["all_day"])
        path, title = f"day/{item['start'][:10]}", item["title"] or t("Untitled")
        return Glance(when, t("{title}, and {more} more", title=title, more=more) if more else title, path)

    def find_items(self, query: Query) -> Sequence[Found]:
        found = []
        for event in self.book.search(query.fits, MAX_FOUND):
            day = self._near_day(event)
            found.append(Found(event.title or t("Untitled"), f"event/{event.id}/{event.name(day)}".replace(":", "%3A"), _spoken(self.book.here(event, day)), "calendar-days"))  # fmt: skip
        return best_first(found, query)

    def _near_day(self, event: Event) -> datetime:
        """The next repeat, or the first one if there is none."""
        today = self.book.now().date()
        return next(iter(self.book.starts(event, today, today + timedelta(days=AHEAD))), event.start)


def _overlaid(item: dict[str, Any], feed: dict[str, Any], colour: str) -> dict[str, Any]:
    start = f"{item['day']}T{item['time']}" if item["time"] else item["day"]
    return {
        "id": 0, "moment": "", "calendar": 0, "title": item["title"], "place": item["text"], "all_day": not item["time"], "start": start,
        "finish": f"{item['day']}T{item['until']}" if item["until"] else start, "repeats": False, "colour": colour, "from": feed["name"], "icon": item["icon"],
        "href": item["href"], "done": item["done"],
    }  # fmt: skip


def _how_soon(begins: datetime, now: datetime, all_day: bool) -> str:
    days = (begins.date() - now.date()).days
    if days < 0:
        return t("Continues")
    if all_day or days > 1:
        return t("Today") if days == 0 else many(days, "Tomorrow", "In {n} days")
    minutes = round((begins - now).total_seconds() / 60)
    if minutes <= 0:
        return t("Now")
    if minutes < 60:
        return many(minutes, "In 1 minute", "In {n} minutes")
    if minutes < 12 * 60 or days == 0:
        hours = round(minutes / 60)
        return many(hours, "In 1 hour", "In {n} hours")
    return t("Tomorrow")


def _spoken(at: datetime) -> str:
    return day_text(at, year=True)


def _id(value: object) -> int:
    if isinstance(value, str) and value.isascii() and value.isdigit() and len(value) < 16:
        return int(value)
    return value if type(value) is int and 0 < value < 10**15 else 0


def _day(text: str) -> date:
    try:
        day = date.fromisoformat(text)
    except ValueError:
        raise Problem("There is no such day.", status=404) from None
    if not 1901 <= day.year <= 2199:
        raise Problem("There is no such day.", status=404)
    return day
