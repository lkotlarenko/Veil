# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Says what happens in Veil to its owner, if the owner wants that.

As long as notifications are off, or nothing is planned, there is no thread and no timer. Otherwise there is one thread, which sleeps
until the exact moment of the next reminder.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from collections.abc import Callable, Collection
from dataclasses import replace
from typing import Any

from veil import __version__
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.events import EventBus
from veil.core.i18n import ENGLISH, N, many, speaking, t
from veil.core.notifications.host import HostNotes
from veil.core.notifications.notes import Note, NoteError, Reminder, Source, check_key, clean
from veil.core.notifications.quiet import disturb_until, in_hours, is_undisturbed, next_morning
from veil.core.notifications.store import BATCH, CLOCK_CHANGED, MORE, Kept, Store, described
from veil.core.settings import Setting, Settings
from veil.core.sleeper import Sleeper, make_sleeper
from veil.core.times import read_time
from veil.security.secrets import SecretStore

log = logging.getLogger("veil")
OWNER = "notifications"
VEIL = "veil"  # What Veil itself says, such as about its backups.
# What pops up on this computer while a game or a recording needs all of it.
PLANNED, NOTHING, ALL = "planned", "nothing", "all"
SCHEMA = (
    Setting("on", "switch", N("Notifications"), default=False),
    Setting("host", "switch", N("Show them on this computer"), default=True),
    Setting("inside", "switch", N("Show them inside Veil"), default=True),
    Setting(
        "gaming",
        "choice",
        N("While somebody plays or records"),
        default=PLANNED,
        choices=(PLANNED, NOTHING, ALL),
    ),
    Setting("details", "switch", N("Show what it is about"), default=True),
    Setting("quiet", "switch", N("Quiet hours"), default=False),
    Setting("from", "text", N("From"), default="22:00"),
    Setting("to", "text", N("Until"), default="07:00"),
    Setting("disturb", "number", N("Do not disturb"), default=0, maximum=2**40),
)
CHANGES = frozenset({"on", "host", "inside", "gaming", "details", "quiet", "from", "to"})
# What one part of Veil may say in an hour. Everything above becomes one single note that only counts.
HOUR = 3600.0
MOST_NOTES, MOST_REMINDERS, MOST_TESTS = 12, 30, 20
SNOOZES = ("minutes", "hour", "morning")
MAX_POPUPS = 20
STOP_TIMEOUT = 3.0
_AGAIN = 60.0  # A reminder that is planned while another one is due comes a minute later at the earliest.
_GONE = N("This notification is not there any more.")


def _stamp() -> str:
    """Reminders are planned again after an update, and if the computer is in another time zone."""
    return f"{__version__} {time.timezone} {'/'.join(time.tzname)}"


class _Budget:
    """Counts by a clock that nobody can change."""

    def __init__(self, most: int, clock: Callable[[], float]) -> None:
        self._times: deque[float] = deque(maxlen=most)
        self._clock = clock

    def spend(self) -> bool:
        now = self._clock()
        if len(self._times) == self._times.maxlen and now - self._times[0] < HOUR:
            return False
        self._times.append(now)
        return True


class Sender:
    """What one part of Veil can say. It never reaches the notifications of another one."""

    def __init__(self, center: Notifications, owner: str) -> None:
        self._center = center
        self._owner = owner

    def notify(self, note: Note) -> bool:
        """Say something now. Return whether the owner wants to hear about it at all."""
        return self._center.notify(self._owner, note)

    def remind(self, reminder: Reminder) -> bool:
        """Plan something for later. While the owner does not want it, nothing is planned, see ``Source.plan``."""
        return self._center.remind(self._owner, reminder)

    def cancel(self, key: str) -> None:
        """Forget a planned reminder."""
        self._center.cancel(self._owner, key)

    def withdraw(self, key: str) -> None:
        """Remove a note from the list, because it is not true any more."""
        self._center.withdraw(self._owner, key)


class Notifications:
    """All methods may be called by any thread. ``busy`` may tell that somebody needs the whole computer, such as
    for a game. What pops up on it then is a choice, see ``PLANNED``. Other devices hear about everything."""

    def __init__(self, database: Database, secrets: SecretStore, events: EventBus, host: HostNotes, *,
                 clock: Callable[[], float] = time.time, steady: Callable[[], float] = time.monotonic,
                 sleeper: Callable[[], Sleeper] = make_sleeper) -> None:  # fmt: skip
        self._database = database
        self._events = events
        self._host = host
        self._clock = clock
        self._steady = steady
        self._make_sleeper = sleeper
        self._store = Store(database)
        self.settings = Settings(database, secrets, OWNER, SCHEMA)
        self.busy: Callable[[], bool] | None = None
        self.voice: Callable[[], str] = lambda: ENGLISH
        # Addons may plan something inside of a transaction, so there must not be a second lock.
        self._lock = database.lock
        self._sources: dict[str, Source] = {}
        self._budgets: dict[tuple[str, bool], _Budget] = {}
        self._over: dict[str, int] = {}
        self._tests = _Budget(MOST_TESTS, steady)
        self._popups: deque[tuple[tuple[str, str], bool]] = deque(maxlen=MAX_POPUPS)
        self._to_plan: set[str] = set()
        self._asked = ""  # Whose reminder is due right now.
        self._thread: threading.Thread | None = None
        self._sleeper: Sleeper | None = None
        self._next: float | None = None
        self._latest = 0.0  # What the clock showed last.
        self._started = self._closed = False
        self._problem = ""

    # --- Who can say something ---

    def take(self, source: Source) -> Sender:
        """Learn about a part of Veil that is there now."""
        with self._lock:
            self._sources = {**self._sources, source.id: source}
            if self._started and source.topics:
                self._to_plan.add(source.id)
                self._wake()
        return Sender(self, source.id)

    def arrange(self, addons: Collection[str]) -> None:
        """Keep exactly these addons, in this order. The others were switched off."""
        with self._lock:
            own = {name: source for name, source in self._sources.items() if source.kind == "veil"}
            ours = {name: self._sources[name] for name in addons if name in self._sources}
            gone = set(self._sources) - set(own) - set(ours)
            self._sources = {**own, **ours}
            if self._started and gone:
                self._store.keep_plans_of(self._sources)
                self._wake()

    @property
    def on(self) -> bool:
        return bool(self.settings.get("on"))

    def wants(self, owner: str, topic_id: str) -> bool:
        """Whether the owner of this Veil wants to hear about something."""
        source = self._sources.get(owner)
        topic = source.topic(topic_id) if source else None
        if source is None or topic is None or not self.on:
            return False
        choices = self._store.choices()
        return choices.get((owner, ""), source.usual) and choices.get((owner, topic_id), topic.usual)

    def _check(self, owner: str, note: Note) -> Source | None:
        """Whoever was switched off a moment ago may still try to say something. An unknown topic is a mistake."""
        source = self._sources.get(owner)
        if source is not None and source.topic(note.topic) is None:
            raise NoteError(f"{owner} did not declare the topic {note.topic!r}.")
        return source

    # --- For the parts of Veil, see ``Sender`` ---

    def notify(self, owner: str, note: Note) -> bool:
        source = self._check(owner, note)
        if source is None or not self.wants(owner, note.topic):
            return False
        self._say(source, clean(note, source.name))
        return True

    def remind(self, owner: str, reminder: Reminder) -> bool:
        source = self._check(owner, reminder)
        if source is None:
            return False
        reminder = clean(reminder, source.name)
        with self._lock:
            if not self.wants(
                owner, reminder.topic
            ):  # Nobody can switch it off between this question and the plan.
                return False
            if self._asked == owner and threading.current_thread() is self._thread:
                reminder = replace(reminder, at=max(reminder.at, self._clock() + _AGAIN))
            planned = self._store.plan(owner, reminder)
            if not planned:
                log.warning("%s plans too many reminders", owner)
            self._wake()
        return planned

    def cancel(self, owner: str, key: str) -> None:
        self._store.drop_plan(owner, check_key(key))
        self._look_again()

    def withdraw(self, owner: str, key: str) -> None:
        if self._store.remove(owner, check_key(key)):
            self._changed()

    # --- Saying it ---

    def _say(self, source: Source, note: Note, due: float = 0.0) -> None:
        now = self._clock()
        with self._lock:
            kind = (source.id, isinstance(note, Reminder) or due > 0)
            budget = self._budgets.get(kind)
            if budget is None:
                budget = self._budgets[kind] = _Budget(
                    MOST_REMINDERS if kind[1] else MOST_NOTES, self._steady
                )
            if budget.spend():
                self._over.pop(source.id, None)
                kept = self._store.put(source.id, note, now, due=due or now)
            else:
                self._count(source, note, now)
                return
        self._alert(source, kept, loud=not note.silent, told=note.told, planned=kind[1])

    def _count(self, source: Source, note: Note, now: float) -> None:
        """Too much at once. The list still changes, but nothing pops up, and open pages hear about it less and less often."""
        over = self._over[source.id] = self._over.get(source.id, 0) + 1
        if note.key and self._store.find(source.id, note.key):
            self._store.put(source.id, note, now, due=now)
        else:
            old = self._store.find(source.id, MORE)
            more = (old.more if old else 0) + 1
            title = many(more, "{n} more notification", "{n} more notifications")
            self._store.put(source.id, Note(note.topic, title, t("There were too many to show all of them."), key=MORE), now, due=now, more=more)  # fmt: skip
        if over & (over - 1) == 0:
            self._changed()

    def _alert(self, source: Source, kept: Kept, *, loud: bool, told: bool = False, planned: bool = False) -> None:  # fmt: skip
        """Tell all open pages, and show it on this computer."""
        quiet = not loud or (source.id, kept.topic) in self._store.calm() or self.quiet()
        outside = self._outside(source, kept)
        host = not quiet and bool(self.settings.get("host")) and self._host.works() and not self._problem
        self._events.publish(
            "note",
            {"note": self._public(kept, source), "quiet": quiet, "told": told, "host": host,
             "inside": bool(self.settings.get("inside")), "outside": {"title": outside[0], "text": outside[1]}},
        )  # fmt: skip
        if not quiet and self.settings.get("host"):
            with self._lock:
                self._popups.append((outside, planned))
                self._wake()

    def _outside(self, source: Source, kept: Kept) -> tuple[str, str]:
        """What may be read by everybody who sees the screen. Never what is private."""
        if not self.settings.get("details"):
            return source.name, t("There is something new. Open Veil to see it.")
        return source.name, f"{kept.title}: {kept.text}" if kept.text else kept.title

    def quiet(self) -> bool:
        """Whether nothing may pop up now."""
        now = self._clock()
        if is_undisturbed(int(self.settings.get("disturb")), now):
            return True
        hours = str(self.settings.get("from")), str(self.settings.get("to"))
        return bool(self.settings.get("quiet")) and in_hours(now, *hours)

    def _changed(self) -> None:
        self._events.publish("notifications", {})
        self._look_again()

    # --- The thread. It exists only while something is planned or waits to be shown. ---

    def _look_again(self) -> None:
        with self._lock:
            self._wake()

    def _wake(self) -> None:
        """Let the thread look again, or start it if there is something to do. Needs the lock."""
        if not self._started or self._closed:
            return
        if self._thread is not None:
            if self._sleeper is not None:
                self._sleeper.wake()
            return
        if not self.on or not (self._popups or self._to_plan or self._store.next_time() is not None):
            self._to_plan.clear()
            return
        self._thread = threading.Thread(target=self._run, daemon=True, name="notifications")
        self._thread.start()

    def _run(self) -> None:
        sleeper = self._make_sleeper()
        with self._lock:
            self._sleeper = sleeper
        try:
            while (at := self._work_in_language()) is not None:
                sleeper.until(at)
        except Exception:
            if not self._closed:
                log.exception("Notifications stopped")
        finally:
            with self._lock:
                if self._thread is threading.current_thread():  # Otherwise there is a new one already.
                    self._end()
            sleeper.close()

    def _end(self) -> None:
        """From now on, ``_wake`` starts a new thread. Needs the lock."""
        self._thread = self._sleeper = self._next = None

    def _work_in_language(self) -> float | None:
        with speaking(self.voice()):
            return self._work()

    def _work(self) -> float | None:
        """Do everything that is due. Return the next moment, or nothing if the thread is no longer needed."""
        while True:
            with self._lock:
                if self._closed or not self.on:
                    self._popups.clear()
                    self._end()
                    return None
                self._check_clock()
                popups = list(self._popups)
                self._popups.clear()
            for (title, text), planned in popups:
                if self._may_show(planned):
                    self._show(title, text)
            more = self._deliver()
            with self._lock:
                to_plan, self._to_plan = self._to_plan, set()
            for owner in to_plan:
                self._plan(owner)
            with self._lock:
                if self._popups or self._to_plan or more:
                    continue
                self._next = self._store.next_time()
                if self._next is None:
                    self._end()
                elif self._next <= self._clock():
                    continue
                return self._next

    def _may_show(self, planned: bool) -> bool:
        """Whether something may pop up on this computer now. Whoever plays sees their reminders, unless they want no message at all."""
        choice = self.settings.get("gaming")
        if choice == ALL or (planned and choice == PLANNED):
            return True
        return self.busy is None or not self.busy()

    def _check_clock(self) -> None:
        """Somebody set the clock back. What was planned by the wrong time is planned again."""
        now = self._clock()
        if now < self._latest - CLOCK_CHANGED:
            self._to_plan |= set(self._sources)
        self._latest = now

    def _deliver(self) -> bool:
        """Say what is due. Return whether there may be more."""
        now = self._clock()
        planned, returned = self._store.due(now), self._store.returning(now)
        for owner, reminder in planned:
            if self._closed:
                return False
            source = self._sources.get(owner)
            if source is not None and self.wants(owner, reminder.topic):
                self._ask(source, reminder)
            self._store.drop_plan(owner, reminder.key, reminder.at)
        for kept in returned:
            source = self._sources.get(kept.owner)
            if source is not None:
                self._alert(source, kept, loud=self.wants(kept.owner, kept.topic), planned=True)
        return len(planned) == BATCH or len(returned) == BATCH

    def _ask(self, source: Source, reminder: Reminder) -> None:
        self._asked = source.id
        try:
            note = source.due(reminder)
            if note is not None:
                self._check(source.id, note)
                note = clean(note, source.name)
        except Exception:
            log.exception("%s could not say what is due", source.id)
            note = reminder  # Better the usual text than nothing.
        finally:
            self._asked = ""
        if note is not None:
            self._say(source, note, due=reminder.at)

    def _plan(self, owner: str) -> None:
        source = self._sources.get(owner)
        if source is None:
            return
        try:
            source.plan(self._clock())
            self._store.stamp(owner, _stamp(), self._clock())
        except Exception:
            log.exception("%s could not plan its reminders", owner)

    def _show(self, title: str, text: str) -> str:
        """Return why it did not work, or nothing."""
        try:
            self._host.show(title, text)
            problem = ""
        except Problem as exc:
            problem = str(exc)
        except Exception:
            log.exception("This computer did not show a message")
            problem = t("This computer did not show the message.")
        self._problem = problem
        return problem

    # --- For the page ---

    def _public(self, kept: Kept, source: Source) -> dict[str, Any]:
        return {**described(kept), "source": source.id, "name": source.name, "icon": source.icon, "href": source.href(kept.path)}  # fmt: skip

    def public(self) -> dict[str, Any]:
        """The list, without what belongs to addons that are switched off."""
        if not self.on:
            return {"on": False, "notes": [], "new": 0, "quiet": False}
        self._store.tidy(self._clock())
        notes = [
            self._public(kept, source)
            for kept in self._store.all()
            if (source := self._sources.get(kept.owner))
        ]
        return {"on": True, "notes": notes, "new": sum(not note["seen"] for note in notes), "quiet": self.quiet()}  # fmt: skip

    def look(self) -> None:
        """A page was opened. On a system without exact timers, the computer may have slept through a reminder."""
        at = self._next
        if at is not None and (self._clock() >= at or self._clock() < self._latest - CLOCK_CHANGED):
            with self._lock:
                self._wake()

    def act(self, note_id: str, action: str) -> None:
        """Press a button of a note. Only the first of several devices reaches the addon."""
        kept = self._store.get(note_id)
        if kept is None:
            raise Problem(_GONE, status=404)
        if action != "clear" and action not in {item.id for item in kept.actions}:
            raise Problem("Choose what to do with this notification.")
        source = self._sources.get(kept.owner)
        if action != "clear" and source is None:
            raise Problem("This addon is switched off.", status=409)
        kept = self._store.take(note_id)
        if kept is None:
            raise Problem(_GONE, status=404)
        if action != "clear" and source is not None:
            try:
                source.act(kept.key, action)
            except BaseException:
                self._store.put_back(kept)
                raise
        self._changed()

    def snooze(self, note_id: str, wait: str) -> float:
        """Hide a note for a while. Return when it comes back."""
        if wait not in SNOOZES:
            raise Problem("Choose when it should come back.")
        now = self._clock()
        until = next_morning(now) if wait == "morning" else now + (600 if wait == "minutes" else HOUR)
        with self._lock:
            if not self.on or not self._store.sleep(note_id, until):
                raise Problem(_GONE, status=404)
            self._wake()
        self._changed()
        return until

    def clear(self) -> None:
        self._store.clear()
        self._changed()

    def see(self) -> None:
        """Somebody looked at the list. The number at the bell goes away on every device."""
        if self._store.see_all():
            self._changed()

    # --- The settings ---

    def options(self) -> dict[str, Any]:
        """Everything that the page with the settings shows."""
        calm = self._store.calm()
        choices, until = self._store.choices(), int(self.settings.get("disturb"))
        return {
            **{name: self.settings.get(name) for name in sorted(CHANGES)},
            "disturb": until if is_undisturbed(until, self._clock()) else 0,
            "computer": {"works": self._host.works(), "problem": self._problem},
            "sources": [
                {"id": source.id, "name": source.name, "icon": source.icon, "on": choices.get((source.id, ""), source.usual),
                 "topics": [{"id": topic.id, "label": topic.label, "help": topic.help, "settings": list(topic.settings), "pops": (source.id, topic.id) not in calm,
                             "on": choices.get((source.id, topic.id), topic.usual)} for topic in source.topics]}
                for source in self._sources.values() if source.topics
            ],
        }  # fmt: skip

    def change(self, given: object) -> None:
        if not isinstance(given, dict) or not given or set(given) - CHANGES:
            raise Problem("Veil could not read this request.")
        clean_values = {name: self.settings.schema[name].check(value) for name, value in given.items()}
        for name in ("from", "to"):
            if name in clean_values and read_time(clean_values[name]) is None:
                raise Problem("Enter a time such as 22:30.")
        hours = [clean_values.get(name, self.settings.get(name)) for name in ("from", "to")]
        if hours[0] == hours[1]:
            raise Problem("Choose two different times.")
        with self._lock:
            before = self.on
            with self._database.transaction():
                for name, value in clean_values.items():
                    self.settings.set(name, value)
                if before and not self.on:
                    self._store.rest()
            if clean_values.get("host"):
                self._problem = ""  # Perhaps it works now.
            if self.on and not before:
                self._to_plan |= set(self._sources)
            if self.on != before:
                self._wake()
        self._changed()

    def choose(self, owner: str, topic_id: str, enabled: object) -> None:
        """Switch one topic on or off, or without a topic everything of one part of Veil."""
        source = self._sources.get(owner)
        if source is None or (topic_id and source.topic(topic_id) is None):
            raise Problem("This is not there any more.", status=404)
        if not isinstance(enabled, bool):
            raise Problem("Choose on or off.")
        with self._lock:
            self._store.choose(owner, topic_id, enabled)
            if enabled:
                self._to_plan.add(owner)
            else:
                self._store.drop_plans(owner, topic_id)
            self._wake()
        self._changed()

    def let_pop_up(self, owner: str, topic_id: str, pops: object) -> None:
        """Choose whether one topic may pop up, or only goes to the list."""
        source = self._sources.get(owner)
        if source is None or source.topic(topic_id) is None:
            raise Problem("This is not there any more.", status=404)
        if not isinstance(pops, bool):
            raise Problem("Choose on or off.")
        self._store.make_calm(owner, topic_id, not pops)
        self._changed()

    def disturb(self, choice: str) -> None:
        self.settings.set("disturb", disturb_until(choice, self._clock()))
        self._changed()

    def test(self) -> dict[str, Any]:
        """Show an example everywhere, also during quiet hours, and say what this computer answered."""
        source = self._sources[VEIL]
        if not self.on:
            raise Problem("Switch notifications on first.")
        if not self._tests.spend():
            raise Problem("These were many tests. Wait a while before the next one.", status=429)
        note = Note(source.topics[0].id, t("This is a test"), t("Notifications look like this."), key="test")
        now = self._clock()
        kept = self._store.put(source.id, note, now, due=now)
        outside, host = self._outside(source, kept), bool(self.settings.get("host"))
        problem = self._show(*outside) if host else ""
        self._events.publish(
            "note",
            {"note": self._public(kept, source), "quiet": False, "told": False, "host": host and not problem, "inside": True,
             "outside": {"title": outside[0], "text": outside[1]}},
        )  # fmt: skip
        return {"computer": "off" if not host else "problem" if problem else "shown", "problem": problem, "quiet": self.quiet()}  # fmt: skip

    # --- Life ---

    def start(self) -> None:
        """Say once what became due while Veil was off, and go on from there."""
        with self._lock:
            self._started = True
            if not self.on:
                self._store.rest()
                return
            self._store.keep_plans_of(self._sources)
            # Whoever planned under the same conditions does not have to do it again, and so nobody has to wake up for it.
            known = self._store.planned_as(_stamp(), self._clock())
            self._to_plan = {
                name for name, source in self._sources.items() if source.topics and name not in known
            }
            self._wake()

    def forget_plans(self) -> None:
        """The data is that of another time. Call this before ``start``."""
        self._store.forget_stamps()

    def next_time(self) -> float | None:
        """When there is something to say."""
        return self._store.next_time() if self.on else None

    @property
    def waits(self) -> bool:
        """Whether there is a thread."""
        thread = self._thread
        return thread is not None and thread.is_alive()

    def close(self) -> None:
        with self._lock:
            self._closed = True
            thread = self._thread
            if self._sleeper is not None:
                self._sleeper.wake()
        if thread is not None:
            thread.join(STOP_TIMEOUT)
