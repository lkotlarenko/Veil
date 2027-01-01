# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What a model can do with the calendar, if the person wants that."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING, Any

from veil.addons.calendar.about import AboutCalendar
from veil.addons.calendar.book import Book
from veil.addons.calendar.schema import MAX_NOTE, MAX_PLACE, MAX_TITLE
from veil.core.agent.schema import fields, text, whole
from veil.core.agent.tools import AgentTool, ToolAnswer
from veil.core.contract import Addon
from veil.core.errors import Problem
from veil.core.i18n import N

if TYPE_CHECKING:
    from veil.core.job import Job

MAX_DAYS, MAX_FOUND = 400, 200
HOUR = timedelta(hours=1)
_DAY = text("A day such as 2026-03-31.", 10)
_WHEN = text("Such as 2026-03-31T14:30, or only 2026-03-31 for the whole day.", 32)
TOOLS = (
    AgentTool("events", N("Look at the calendar"), "All events between two days, both included.", fields("first", "last", first=_DAY, last=_DAY)),
    AgentTool("find", N("Look for events"), "Find events by words in their title, place or note.", fields("words", words=text("One to five words.", 200))),
    AgentTool("read", N("Read an event"), "Everything about one event, also its note.", fields("id", id=whole("The number of the event.", 1))),
    AgentTool("add", N("Add an event"), "Add an event to the calendar. Look first whether there is something at this time already.",
              fields("title", "start", title=text("The title.", MAX_TITLE), start=_WHEN, end=text("Written like start. Without it, the event takes an hour, or the whole day.", 32),
                     place=text("Where it is.", MAX_PLACE), note=text("More about it.", MAX_NOTE),
                     remind=whole("Remind so many minutes before. Leave it out for no reminder.", 0, 20160)), changes=True),
)  # fmt: skip


def _day(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise Problem(f"{value!r} is no day. Write it like 2026-03-31.") from None


def _line(item: dict[str, Any]) -> str:
    place = f", at {item['place']}" if item["place"] else ""
    return f"- {item['start']} to {item['finish']}: {item['title'] or '(no title)'}{place} (id {item['id']}{', repeats' if item['repeats'] else ''})"  # fmt: skip


class CalendarTools(AboutCalendar, Addon):
    book: Book

    if TYPE_CHECKING:

        def _changed(self) -> None: ...
        def _send_changes(self) -> None: ...
        def _near_day(self, event: Any) -> datetime: ...

    def tool_events(self, job: Job, first: str, last: str) -> str:
        begin, end = _day(first), _day(last)
        if not 0 <= (end - begin).days < MAX_DAYS:
            raise Problem(f"Choose up to {MAX_DAYS} days, and the first one first.")
        found, more = self.book.between(begin, end)
        found.sort(key=lambda item: item["start"])
        cut = "\nThere are more. Ask for fewer days." if more or len(found) > MAX_FOUND else ""
        return "\n".join(map(_line, found[:MAX_FOUND])) + cut or "There is nothing in the calendar on these days."  # fmt: skip

    def tool_find(self, job: Job, words: str) -> str:
        from veil.core.finding import Query

        found = self.book.search(Query.of(words).fits, 20)
        return "\n".join(_line(self.book.shown(event, self._near_day(event))) for event in found) or "No events were found."  # fmt: skip

    def tool_read(self, job: Job, id: int) -> ToolAnswer:
        event = self.book.detail(id, "")
        return ToolAnswer(f"{_line(event)}\n{event['note']}", event["title"], f"event/{id}")

    def tool_add(self, job: Job, title: str, start: str, end: str = "", place: str = "", note: str = "", remind: int | None = None) -> ToolAnswer:  # fmt: skip
        all_day = "T" not in start
        try:
            begins = datetime.fromisoformat(start)
            ends = datetime.fromisoformat(end) if end else begins if all_day else begins + HOUR
        except ValueError:
            raise Problem("Write the times like 2026-03-31T14:30, or like 2026-03-31 for a whole day.") from None  # fmt: skip
        if begins.tzinfo or ends.tzinfo or (end and ("T" not in end) != all_day):
            raise Problem("Write start and end in the same way, without a time zone. It is the time where the person is.")  # fmt: skip
        home = next((one for one in self.book.calendars() if one.writable), None)
        if home is None:
            raise Problem("There is no calendar that can be changed.")
        cut = 10 if all_day else 16
        event = self.book.save({
            "calendar": home.id, "title": title, "place": place, "note": note, "all_day": all_day, "start": begins.isoformat()[:cut], "finish": ends.isoformat()[:cut],
            "reminders": [] if remind is None else [remind],
        })  # fmt: skip
        self._changed()
        self._send_changes()
        return ToolAnswer(f"Added to the calendar “{home.name}”:\n{_line(event)}", event["title"], f"event/{event['id']}")  # fmt: skip
