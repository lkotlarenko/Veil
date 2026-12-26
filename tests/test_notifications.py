# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Notifications: who may say what, when it appears, and that nothing runs while nobody waits for anything."""

from __future__ import annotations

import sys
import threading
import time
from collections.abc import Callable, Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from tests.conftest import Screen
from tests.helpers import wait_for
from veil.core import settings as settings_module
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.events import EventBus
from veil.core.notifications import center as center_module
from veil.core.notifications import store as store_module
from veil.core.notifications.center import MOST_NOTES, MOST_REMINDERS, Notifications, Sender
from veil.core.notifications.host import HostNotes, LinuxNotes, MacNotes, WindowsNotes
from veil.core.notifications.notes import DONE, Action, Note, NoteError, Reminder, Source, Topic, check_topics
from veil.core.notifications.quiet import disturb_until, in_hours, is_undisturbed, next_morning
from veil.core.notifications.store import MAX_LISTED, MAX_LISTED_OF_ONE, MAX_PLANS, MORE
from veil.core.process import ProcessError, ProcessResult, find_binary
from veil.core.sleeper import PlainSleeper, make_sleeper
from veil.core.times import next_time
from veil.security import secrets
from veil.security.secrets import SecretStore

START = datetime(2026, 6, 1, 12, 0).timestamp()
HOSTILE = (
    "-u critical", "--help", "@file", "/etc/passwd", "$(id) `id`", "'; Remove-Item x; '", '" & quit & "', "a\nb\r\nc", "\\074b\\076",
    "<b>x</b>&amp;", "]]><x/>", "%s%n", "\u202egnp.exe", "\ud800", "\x00\x1b[31m", "x" * 5000, "$env:PATH", "tell application \"Finder\"",
)  # fmt: skip


class Clock:
    def __init__(self) -> None:
        self.now, self.steady = START, 0.0

    def move(self, seconds: float) -> None:
        self.now += seconds
        self.steady += max(0.0, seconds)


class Bed:
    """Sleeps until somebody wakes it, and remembers for how long it wanted to."""

    def __init__(self) -> None:
        self.at: float | None = None
        self.times = 0
        self._woken = threading.Event()

    def until(self, at: float) -> None:
        self.at = at
        self.times += 1
        self._woken.wait(20)
        self.at = None
        self._woken.clear()

    def wake(self) -> None:
        self._woken.set()

    def close(self) -> None:
        self.at = None


class Desk:
    """Notifications with a clock that the test controls."""

    def __init__(self, path: Path, screen: Screen, clock: Clock | None = None) -> None:
        self.clock, self.bed, self.screen = clock or Clock(), Bed(), screen
        self.database = Database(path / "veil.db")
        self.database.migrate(
            {"secrets": secrets.MIGRATIONS, "settings": settings_module.MIGRATIONS, "notifications": store_module.MIGRATIONS}
        )  # fmt: skip
        self.events = EventBus()
        self.center = Notifications(
            self.database, SecretStore(self.database, secrets.system_keepers(path)), self.events, screen,
            clock=lambda: self.clock.now, steady=lambda: self.clock.steady, sleeper=lambda: self.bed,
        )  # fmt: skip
        self.veil = self.center.take(
            Source(
                "veil", "Veil", "house", (Topic("backups", "Backups"),), usual=True, page=False, kind="veil"
            )
        )
        self.acted: list[tuple[str, str]] = []
        self.planned: list[float] = []

    def addon(self, name: str = "pills", on: bool = True, **options: Any) -> Sender:
        topics = (Topic("dose", "Doses"), Topic("rare", "Rare things", usual=False))
        source = Source(
            name, name.title(), "pill", topics,
            **{"act": lambda key, action: self.acted.append((key, action)), "plan": self.planned.append, **options},
        )  # fmt: skip
        sender = self.center.take(source)
        if on:
            self.center.choose(name, "", True)
        return sender

    def settle(self) -> None:
        """Wait until the thread sleeps or has ended."""
        wait_for(lambda: not self.center.waits or (self.bed.at is not None and self.bed.at > self.clock.now and not self.bed._woken.is_set()))  # fmt: skip

    def pass_time(self, seconds: float) -> None:
        self.settle()
        self.clock.move(seconds)
        self.center.look()
        self.settle()

    def titles(self) -> list[str]:
        return [note["title"] for note in self.center.public()["notes"]]

    def news(self, kind: str) -> list[dict[str, Any]]:
        return [event.data for event in self.events._recent if event.kind == kind]

    def close(self) -> None:
        self.center.close()
        self.database.close()


@pytest.fixture
def desk(tmp_path: Path, screen: Screen) -> Iterator[Desk]:
    found = Desk(tmp_path, screen)
    found.center.start()
    found.center.change({"on": True})
    yield found
    found.close()


def dose(at: float, key: str = "a", **values: Any) -> Reminder:
    return Reminder("dose", "Time for your medicine", key=key, at=at, **values)


# --- Nothing happens unless the owner wants it ---


def test_nothing_is_said_or_planned_and_nothing_runs_while_it_is_off(tmp_path: Path, screen: Screen) -> None:
    desk = Desk(tmp_path, screen)
    try:
        before = set(threading.enumerate())
        desk.center.start()
        pills = desk.addon()
        assert not pills.notify(Note("dose", "Now"))
        assert not pills.remind(dose(START + 10))
        assert not desk.veil.notify(Note("backups", "It did not work"))
        assert set(threading.enumerate()) == before and not desk.center.waits
        assert desk.center.public() == {"on": False, "notes": [], "new": 0, "quiet": False}
        assert desk.database.read("SELECT COUNT(*) AS n FROM notification_plans")[0]["n"] == 0
        assert desk.planned == [] and screen.shown == [] and desk.bed.times == 0
    finally:
        desk.close()


def test_there_is_no_thread_while_nothing_is_planned(desk: Desk) -> None:
    pills = desk.addon()
    desk.settle()
    assert not desk.center.waits
    pills.notify(Note("dose", "Now"))
    desk.settle()
    assert desk.screen.shown == [("Pills", "Now")] and not desk.center.waits
    pills.remind(dose(START + 3600))
    desk.settle()
    assert desk.center.waits and desk.bed.at == START + 3600
    pills.cancel("a")
    desk.settle()
    assert not desk.center.waits


def test_the_thread_sleeps_until_the_exact_moment_and_never_looks_in_between(desk: Desk) -> None:
    pills = desk.addon()
    pills.remind(dose(START + 86400.5))
    desk.settle()
    before = desk.bed.times
    time.sleep(0.5)
    assert (desk.bed.at, desk.bed.times) == (START + 86400.5, before)


def test_switching_it_off_ends_the_thread_and_forgets_what_was_planned(desk: Desk) -> None:
    pills = desk.addon()
    pills.remind(dose(START + 60))
    desk.settle()
    assert desk.center.waits
    desk.center.change({"on": False})
    desk.settle()
    assert not desk.center.waits
    desk.pass_time(120)
    desk.planned.clear()
    desk.center.change({"on": True})
    desk.settle()
    assert desk.titles() == [] and desk.planned == [START + 120]  # The addon plans again by itself.


def test_every_addon_and_every_topic_has_its_own_switch(desk: Desk) -> None:
    pills = desk.addon(on=False)
    assert not pills.notify(Note("dose", "Now"))
    desk.center.choose("pills", "", True)
    assert pills.notify(Note("dose", "Now")) and not pills.notify(Note("rare", "Rare"))
    desk.center.choose("pills", "rare", True)
    assert pills.notify(Note("rare", "Rare"))
    pills.remind(dose(START + 60))
    desk.center.choose("pills", "dose", False)
    assert not pills.notify(Note("dose", "Again")) and pills.notify(Note("rare", "Rare"))
    desk.pass_time(120)
    assert "Time for your medicine" not in desk.titles()


def test_what_veil_itself_says_is_on_as_soon_as_notifications_are(desk: Desk) -> None:
    assert desk.veil.notify(Note("backups", "A backup did not work", path="settings/backup"))
    (note,) = desk.center.public()["notes"]
    assert (note["name"], note["href"]) == ("Veil", "settings/backup")


# --- Reminders ---


def test_a_reminder_comes_at_its_moment_and_only_once(desk: Desk) -> None:
    pills = desk.addon()
    pills.remind(dose(START + 60, text="One tablet", private="Name of it", path="today"))
    desk.pass_time(59)
    assert desk.titles() == []
    desk.pass_time(1)
    (note,) = desk.center.public()["notes"]
    assert (note["title"], note["text"], note["private"], note["href"], note["due"]) == (
        "Time for your medicine", "One tablet", "Name of it", "pills/today", START + 60,
    )  # fmt: skip
    assert desk.screen.shown == [("Pills", "Time for your medicine: One tablet")]
    desk.pass_time(3600)
    assert len(desk.titles()) == 1 and len(desk.screen.shown) == 1 and not desk.center.waits


def test_the_same_key_replaces_and_never_doubles(desk: Desk) -> None:
    pills = desk.addon()
    for minutes in (1, 3, 2):
        pills.remind(dose(START + minutes * 60, text=f"After {minutes}"))
    desk.pass_time(3600)
    assert [note["text"] for note in desk.center.public()["notes"]] == ["After 2"]
    pills.notify(Note("dose", "New", key="a"))
    assert desk.titles() == ["New"]


def test_the_addon_decides_at_the_moment_what_it_says(desk: Desk) -> None:
    asked: list[float] = []

    def due(reminder: Reminder) -> Note | None:
        asked.append(desk.clock.now)
        pills.remind(dose(desk.clock.now + 86400))
        return None if len(asked) == 1 else Note("dose", f"Number {len(asked)}", key="other")

    pills = desk.addon(due=due)
    pills.remind(dose(START + 60))
    desk.pass_time(60)
    assert desk.titles() == [] and desk.bed.at == START + 60 + 86400
    desk.pass_time(86400)
    assert desk.titles() == ["Number 2"] and asked == [START + 60, START + 60 + 86400]


def test_an_addon_that_fails_or_plans_for_the_past_does_no_harm(desk: Desk) -> None:
    asked: list[float] = []

    def due(reminder: Reminder) -> Note | None:
        asked.append(reminder.at)
        pills.remind(dose(START - 1000))
        raise RuntimeError("broken")

    pills = desk.addon(due=due)
    pills.remind(dose(START))
    desk.settle()
    assert desk.titles() == ["Time for your medicine"]  # The usual text is better than nothing.
    assert asked == [START] and desk.bed.at == START + 60  # Not again and again.


def test_what_became_due_while_veil_was_off_is_shown_once(tmp_path: Path, screen: Screen) -> None:
    first = Desk(tmp_path, screen)
    first.center.start()
    first.center.change({"on": True})
    first.addon().remind(dose(START + 60))
    first.close()
    first.clock.move(3 * 86400)
    for _ in range(2):
        desk = Desk(tmp_path, screen, first.clock)
        desk.addon(on=False)
        desk.center.start()
        desk.settle()
        assert desk.titles() == ["Time for your medicine"] and not desk.center.waits
        desk.close()
    assert len(screen.shown) == 1


def test_an_addon_that_was_switched_off_says_nothing_any_more(desk: Desk) -> None:
    pills = desk.addon()
    pills.notify(Note("dose", "Now", key="now", actions=(DONE,)))
    pills.remind(dose(START + 60))
    (note,) = desk.center.public()["notes"]
    desk.center.arrange([])
    assert desk.titles() == [] and not pills.notify(Note("dose", "Now")) and not pills.remind(dose(START + 1))
    desk.pass_time(120)
    with pytest.raises(Problem, match="switched off"):
        desk.center.act(note["id"], "done")
    desk.addon(on=False)
    desk.settle()
    assert desk.titles() == ["Now"] and desk.database.read("SELECT * FROM notification_plans") == []


@pytest.mark.parametrize("how", ["the addon", "its reminders"])
def test_switching_off_while_a_reminder_is_being_planned(desk: Desk, monkeypatch: pytest.MonkeyPatch, how: str) -> None:  # fmt: skip
    """Another thread does it after the question whether somebody wants this, and before it is written down."""
    pills = desk.addon()
    clean = center_module.clean  # type: ignore[attr-defined]

    def meanwhile(note: Any, name: str) -> Any:
        if how == "the addon":
            desk.center.arrange([])
        else:
            desk.center.choose("pills", "", False)
        return clean(note, name)

    monkeypatch.setattr(center_module, "clean", meanwhile)
    assert pills.remind(dose(desk.clock.now + 60)) is False
    assert desk.database.read("SELECT * FROM notification_plans") == []


def test_somebody_sets_the_clock_back(desk: Desk) -> None:
    """For a moment it was the year 2036. What was planned then must not wait for ten years."""
    senders: list[Sender] = []
    pills = desk.addon(plan=lambda now: [sender.remind(dose(now + 3600)) for sender in senders])
    senders.append(pills)
    pills.remind(dose(START + 60))
    desk.pass_time(10 * 365 * 86400.0)
    pills.remind(dose(desk.clock.now + 60))
    desk.pass_time(-10 * 365 * 86400.0)
    assert desk.bed.at == START + 3600


def test_the_clock_jumps_ahead(desk: Desk) -> None:
    pills = desk.addon()
    for hour in range(1, 4):
        pills.remind(dose(START + hour * 3600, key=f"dose-{hour}"))
    desk.pass_time(86400)
    assert len(desk.titles()) == 3 and not desk.center.waits
    desk.pass_time(-86400)
    desk.pass_time(86400)
    assert len(desk.screen.shown) == 3


def test_planning_inside_of_a_transaction_never_hangs(desk: Desk) -> None:
    """An addon saves something and plans a reminder for it in one step, while the thread is at work."""
    pills = desk.addon()

    def work() -> None:
        for number in range(300):
            with desk.database.transaction():
                desk.database.read("SELECT 1")
                pills.remind(dose(START, key=f"k{number}"))

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    thread.join(20)
    assert not thread.is_alive()
    desk.settle()
    assert not desk.center.waits and desk.database.read("SELECT * FROM notification_plans") == []


# --- What people do with a notification ---


def test_a_snoozed_note_comes_back(desk: Desk) -> None:
    pills = desk.addon()
    pills.notify(Note("dose", "Now", key="now"))
    (note,) = desk.center.public()["notes"]
    until = desk.center.snooze(note["id"], "minutes")
    assert until == START + 600
    shown = desk.center.public()
    assert shown["new"] == 0 and shown["notes"][0]["returns"] == until
    desk.pass_time(599)
    assert len(desk.screen.shown) == 1
    desk.pass_time(1)
    shown = desk.center.public()
    assert shown["new"] == 1 and shown["notes"][0]["returns"] == 0 and len(desk.screen.shown) == 2
    desk.center.snooze(shown["notes"][0]["id"], "hour")
    desk.pass_time(3600)
    assert len(desk.screen.shown) == 3


def test_done_reaches_the_addon_exactly_once(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    pills = desk.addon()
    pills.remind(dose(START, key="monday"))
    desk.settle()
    (note,) = desk.center.public()["notes"]
    assert note["actions"] == [{"id": "done", "label": "Done"}]
    with pytest.raises(Problem):
        desk.center.act(note["id"], "explode")
    failures: list[Problem] = []
    together, look = threading.Barrier(8, timeout=10), desk.center._store.get

    def look_together(note_id: str) -> Any:
        """All devices have read the note before the first one takes it."""
        kept = look(note_id)
        if not looked.__dict__.setdefault("before", False):
            looked.before = True
            together.wait()
        return kept

    looked = threading.local()
    monkeypatch.setattr(desk.center._store, "get", look_together)

    def press() -> None:
        try:
            desk.center.act(note["id"], "done")
        except Problem as exc:
            failures.append(exc)

    threads = [threading.Thread(target=press) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert desk.acted == [("monday", "done")] and len(failures) == 7 and desk.titles() == []


def test_a_note_stays_if_the_addon_could_not_do_it(desk: Desk) -> None:
    def refuse(key: str, action: str) -> None:
        raise Problem("The day is over.")

    pills = desk.addon(act=refuse)
    pills.notify(Note("dose", "Now", actions=(DONE, Action("skip", "Skip"))))
    (note,) = desk.center.public()["notes"]
    with pytest.raises(Problem, match="The day is over"):
        desk.center.act(note["id"], "skip")
    assert desk.center.public()["notes"] == [note]


def test_looking_at_the_list_and_clearing_it(desk: Desk) -> None:
    pills = desk.addon()
    for number in range(3):
        pills.notify(Note("dose", f"Note {number}"))
        desk.clock.move(1)
    assert desk.center.public()["new"] == 3 and desk.titles() == ["Note 2", "Note 1", "Note 0"]
    desk.center.see()
    assert desk.center.public()["new"] == 0
    desk.center.act(desk.center.public()["notes"][0]["id"], "clear")
    assert desk.titles() == ["Note 1", "Note 0"] and desk.acted == []
    before = len(desk.news("notifications"))
    desk.center.clear()
    assert desk.titles() == [] and len(desk.news("notifications")) == before + 1


def test_an_addon_only_reaches_its_own_notes(desk: Desk) -> None:
    pills, other = desk.addon(), desk.addon("other")
    pills.notify(Note("dose", "Mine", key="same"))
    pills.remind(dose(START + 60, key="same"))
    other.withdraw("same")
    other.cancel("same")
    other.notify(Note("dose", "Theirs", key="same"))
    assert sorted(desk.titles()) == ["Mine", "Theirs"]
    pills.withdraw("same")
    assert desk.titles() == ["Theirs"]
    desk.pass_time(60)
    assert sorted(desk.titles()) == ["Theirs", "Time for your medicine"]


# --- Too much, too long, and texts by strangers ---


def test_a_flood_becomes_one_note_that_counts(desk: Desk) -> None:
    pills, other = desk.addon(), desk.addon("other")
    for number in range(1000):
        pills.notify(Note("dose", f"Note {number}"))
    desk.settle()
    titles = desk.titles()
    assert len(titles) == MOST_NOTES + 1 and "988 more notifications" in titles
    assert len(desk.screen.shown) == MOST_NOTES and len(desk.news("note")) == MOST_NOTES
    assert len(desk.news("notifications")) < 20  # Open pages are not flooded either.
    other.notify(Note("dose", "Somebody else"))
    assert "Somebody else" in desk.titles()  # One addon does not use up the room of another.
    desk.clock.move(3601)
    pills.notify(Note("dose", "Later"))
    desk.settle()
    assert desk.screen.shown[-1] == ("Pills", "Later")


def test_the_same_note_again_and_again_does_not_pop_up_each_time(desk: Desk) -> None:
    pills = desk.addon()
    for number in range(500):
        pills.notify(Note("dose", f"{number} %", key="progress"))
    desk.settle()
    assert desk.titles() == ["499 %"] and len(desk.screen.shown) == MOST_NOTES


def test_a_flood_of_news_does_not_hide_reminders(desk: Desk) -> None:
    pills = desk.addon()
    pills.remind(dose(START + 5))
    for number in range(100):
        pills.notify(Note("dose", f"Note {number}"))
    desk.pass_time(5)
    assert desk.screen.shown[-1] == ("Pills", "Time for your medicine")


def test_thousands_of_reminders(desk: Desk) -> None:
    pills = desk.addon()
    with desk.database.transaction():  # Only to write faster.
        kept = [
            pills.remind(dose(START + 100 + number % 7, key=f"k{number}")) for number in range(MAX_PLANS + 50)
        ]
    assert kept.count(True) == MAX_PLANS and not kept[-1]
    assert pills.remind(dose(START + 100, key="k0"))  # A known one can still be moved.
    desk.pass_time(1000)
    notes = desk.center.public()["notes"]
    assert (
        len(notes) == MOST_REMINDERS + 1 and max(note["more"] for note in notes) == MAX_PLANS - MOST_REMINDERS
    )
    assert len(desk.screen.shown) <= MOST_REMINDERS and not desk.center.waits
    assert desk.database.read("SELECT COUNT(*) AS n FROM notification_plans")[0]["n"] == 0


def test_the_list_has_limits_and_forgets_what_is_old(desk: Desk) -> None:
    names = [f"addon-{number}" for number in range(6)]
    senders = [desk.addon(name) for name in names]
    for _ in range(6):
        for sender in senders:
            for number in range(MOST_NOTES):
                sender.notify(Note("dose", f"Note {number}"))
        desk.clock.move(3601)
    rows = desk.database.read("SELECT owner, COUNT(*) AS n FROM notifications GROUP BY owner")
    assert max(row["n"] for row in rows) <= MAX_LISTED_OF_ONE and sum(row["n"] for row in rows) == MAX_LISTED
    desk.clock.move(31 * 86400)
    assert desk.titles() == []


def test_one_addon_alone_cannot_fill_the_list(desk: Desk) -> None:
    pills = desk.addon()
    for number in range(MAX_LISTED_OF_ONE + 10):
        pills.notify(Note("dose", f"Note {number}"))
        desk.clock.move(301)
    titles = desk.titles()
    assert len(titles) == MAX_LISTED_OF_ONE and titles[0] == f"Note {MAX_LISTED_OF_ONE + 9}"


def test_a_new_note_is_kept_even_if_all_others_are_snoozed(desk: Desk) -> None:
    pills = desk.addon()
    for number in range(MAX_LISTED_OF_ONE):
        pills.notify(Note("dose", f"Note {number}"))
        desk.clock.move(301)
    for note in desk.center.public()["notes"]:
        desk.center.snooze(note["id"], "morning")
    assert pills.notify(Note("dose", "The newest")) and desk.titles()[0] == "The newest"


@pytest.mark.parametrize("text", HOSTILE)
def test_hostile_texts_become_short_harmless_lines(desk: Desk, text: str) -> None:
    pills = desk.addon()
    pills.notify(Note("dose", text, text, text, key="x"))
    (note,) = desk.center.public()["notes"]
    for part in (note["title"], note["text"], note["private"]):
        assert len(part) <= 300 and part.isprintable() and "\n" not in part and "\u202e" not in part
    assert note["title"]


@pytest.mark.parametrize(
    "note",
    [
        Note("dose", "x", key=MORE), Note("dose", "x", key="../x"), Note("dose", "x", key="k" * 101), Note("dose", "x", path='"onclick'),
        Note("dose", "x", path="a b"), Note("dose", "x", path="javascript:alert(1)"), Note("dose", "x", actions=(Action("A b", "x"),)),
        Note("dose", "x", actions=(DONE,) * 9), Note("unknown", "x"), Reminder("dose", "x", at=5.0), dose(float("nan")), dose(float("inf")), dose(-1.0),
    ],
)  # fmt: skip
def test_mistakes_of_an_addon_are_found(desk: Desk, note: Note) -> None:
    pills = desk.addon()
    with pytest.raises(NoteError):
        pills.remind(note) if isinstance(note, Reminder) else pills.notify(note)
    assert desk.titles() == []


def test_topics_are_checked() -> None:
    for wrong in (
        (Topic("a", "A"), Topic("a", "B")), (Topic("", "A"),), (Topic("A b", "A"),), (Topic("a", ""),), (Topic("a", "A", settings=("no",)),),
    ):  # fmt: skip
        with pytest.raises(NoteError):
            check_topics(wrong, {"time"})
    check_topics((Topic("a", "A", settings=("time",)),), {"time"})


# --- What is shown outside of Veil, and when ---


def test_private_texts_never_leave_the_list(desk: Desk) -> None:
    pills = desk.addon()
    pills.notify(Note("dose", "Title", "Text", private="Secret"))
    desk.settle()
    assert desk.screen.shown == [("Pills", "Title: Text")]
    assert desk.news("note")[-1]["outside"] == {"title": "Pills", "text": "Title: Text"}
    desk.center.change({"details": False})
    pills.notify(Note("dose", "Title", "Text", private="Secret"))
    desk.settle()
    assert desk.screen.shown[-1] == ("Pills", "There is something new. Open Veil to see it.")
    assert "Title" not in str(desk.news("note")[-1]["outside"])


def test_what_is_nobody_elses_business_stays_inside(desk: Desk) -> None:
    topics = (Topic("dose", "Doses", outside="Medicine reminder"), Topic("other", "Others"))
    pills = desk.center.take(Source("pills", "Pills", "pill", topics))
    desk.center.choose("pills", "", True)
    for topic, words in (
        ("dose", "Medicine reminder"),
        ("other", "There is something new. Open Veil to see it."),
    ):
        pills.notify(Note(topic, "Time for Aspirin", "Two of them", private="Secret"))
        desk.settle()
        assert desk.screen.shown[-1] == ("Veil", words)
        assert desk.news("note")[-1]["outside"] == {"title": "Veil", "text": words}
    assert desk.news("note")[-1]["note"]["title"] == "Time for Aspirin", (
        "Inside of Veil, everything is there."
    )
    desk.center.change({"details": False})
    pills.notify(Note("dose", "Time for Aspirin"))
    desk.settle()
    assert desk.screen.shown[-1] == ("Veil", "Medicine reminder")
    desk.center.change({"details": True})
    desk.center.hide("pills", False)
    pills.notify(Note("dose", "Time for Aspirin", private="Secret"))
    desk.settle()
    assert desk.screen.shown[-1] == ("Pills", "Time for Aspirin")


def test_every_part_of_veil_can_hide_what_it_is_about(desk: Desk) -> None:
    sender = desk.addon("other")
    assert [source["hides"] for source in desk.center.options()["sources"]] == [False, False]
    desk.center.hide("other", True)
    sender.notify(Note("dose", "Title", "Text"))
    desk.settle()
    assert desk.screen.shown[-1] == ("Veil", "There is something new. Open Veil to see it.")
    assert "Title" not in str(desk.news("note")[-1]["outside"])
    for owner, wrong in (("nobody", True), ("other", "yes")):
        with pytest.raises(Problem):
            desk.center.hide(owner, wrong)


def test_only_browsers_if_the_owner_wants_that(desk: Desk) -> None:
    pills = desk.addon()
    desk.center.change({"host": False})
    pills.notify(Note("dose", "Now"))
    desk.settle()
    assert desk.screen.shown == [] and desk.news("note")[-1]["host"] is False and desk.titles() == ["Now"]


def test_browsers_take_over_if_this_computer_does_not_show_anything(desk: Desk) -> None:
    pills = desk.addon()
    desk.screen.problem = "No."
    pills.notify(Note("dose", "One"))
    assert desk.news("note")[-1]["host"] is True
    desk.settle()
    pills.notify(Note("dose", "Two"))
    assert desk.news("note")[-1]["host"] is False
    assert desk.center.options()["computer"] == {"works": True, "problem": "No."}


@pytest.mark.parametrize("way", ["hours", "always", "silent"])
def test_during_quiet_time_everything_is_collected_but_nothing_pops_up(desk: Desk, way: str) -> None:
    pills = desk.addon()
    if way == "hours":
        desk.center.change({"quiet": True, "from": "11:00", "to": "13:00"})
    elif way == "always":
        desk.center.disturb("always")
    pills.remind(dose(START + 60, silent=False))
    if way == "silent":
        pills.cancel("a")
        pills.notify(Note("dose", "Now", silent=True))
    desk.pass_time(60)
    assert len(desk.titles()) == 1 and desk.screen.shown == [] and desk.news("note")[-1]["quiet"] is True
    desk.center.change({"quiet": False})
    desk.center.disturb("off")
    pills.notify(Note("dose", "Loud"))
    desk.settle()
    assert desk.screen.shown == [("Pills", "Loud")]


def test_during_a_game_only_planned_reminders_pop_up_on_this_computer(desk: Desk) -> None:
    pills = desk.addon()
    desk.center.busy = lambda: True
    pills.notify(Note("dose", "News"))
    desk.settle()
    assert desk.screen.shown == [] and desk.titles() == ["News"]
    assert desk.news("note")[-1]["quiet"] is False, "a phone is no game, so it hears about everything"
    pills.remind(dose(START + 60, silent=False))
    desk.pass_time(60)
    assert len(desk.screen.shown) == 1 and len(desk.titles()) == 2


def test_what_a_game_lets_through_is_a_choice(desk: Desk) -> None:
    pills = desk.addon()
    desk.center.busy = lambda: True

    def both() -> int:
        desk.screen.shown.clear()
        pills.notify(Note("dose", "News"))
        pills.remind(dose(desk.clock.now + 60, silent=False))
        desk.pass_time(60)
        return len(desk.screen.shown)

    assert both() == 1, "usually only what somebody has planned"
    desk.center.change({"gaming": "nothing"})
    assert both() == 0 and desk.titles(), "the list still has everything"
    desk.center.change({"gaming": "all"})
    assert both() == 2
    desk.center.busy = lambda: False
    desk.center.change({"gaming": "nothing"})
    assert both() == 2
    with pytest.raises(Problem):
        desk.center.change({"gaming": "loud"})


def test_one_topic_can_stay_in_the_list(desk: Desk) -> None:
    pills = desk.addon()
    desk.center.choose("pills", "rare", True)
    desk.center.let_pop_up("pills", "rare", False)
    pills.notify(Note("rare", "Quiet one"))
    pills.notify(Note("dose", "Loud one"))
    desk.settle()
    assert sorted(desk.titles()) == ["Loud one", "Quiet one"]
    assert [title for title, text in desk.screen.shown] and len(desk.screen.shown) == 1
    assert [(news["note"]["title"], news["quiet"]) for news in desk.news("note")] == [("Quiet one", True), ("Loud one", False)]  # fmt: skip
    topics = {topic["id"]: topic["pops"] for topic in desk.center.options()["sources"][1]["topics"]}
    assert topics == {"dose": True, "rare": False}
    desk.center.let_pop_up("pills", "rare", True)
    pills.notify(Note("rare", "Now it may"))
    desk.settle()
    assert len(desk.screen.shown) == 2
    for owner, topic, pops in (("pills", "none", True), ("nobody", "dose", True), ("pills", "dose", "yes")):
        with pytest.raises(Problem):
            desk.center.let_pop_up(owner, topic, pops)


def test_pages_hear_whether_to_show_a_line_inside(desk: Desk) -> None:
    pills = desk.addon()
    pills.notify(Note("dose", "One"))
    desk.center.change({"inside": False})
    pills.notify(Note("dose", "Two"))
    assert [news["inside"] for news in desk.news("note")] == [True, False]


def test_do_not_disturb_ends_by_itself(desk: Desk) -> None:
    desk.center.disturb("hour")
    desk.settle()
    assert desk.center.quiet() and desk.center.options()["disturb"] == START + 3600 and not desk.center.waits
    desk.clock.move(3601)
    assert not desk.center.quiet() and desk.center.options()["disturb"] == 0
    desk.center.disturb("tomorrow")
    desk.clock.move(-30 * 86400)  # The clock was wrong. Nobody asked for silence for a month.
    assert not desk.center.quiet()
    with pytest.raises(Problem):
        desk.center.disturb("forever")


@pytest.mark.parametrize(
    ("clock", "start", "end", "quiet"),
    [
        ("12:00", "11:00", "13:00", True), ("13:00", "11:00", "13:00", False), ("11:00", "11:00", "13:00", True), ("10:59", "11:00", "13:00", False),
        ("23:30", "22:00", "07:00", True), ("00:00", "22:00", "07:00", True), ("06:59", "22:00", "07:00", True), ("07:00", "22:00", "07:00", False),
        ("12:00", "22:00", "07:00", False), ("12:00", "12:00", "12:00", False), ("12:00", "nonsense", "13:00", False),
    ],
)  # fmt: skip
def test_quiet_hours(clock: str, start: str, end: str, quiet: bool) -> None:
    hour, minute = map(int, clock.split(":"))
    assert in_hours(datetime(2026, 6, 1, hour, minute).timestamp(), start, end) is quiet


@pytest.fixture
def berlin(monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[..., float]]:
    """A place where the clock changes twice a year."""
    if sys.platform == "win32":
        pytest.skip("Windows cannot change the time zone of one program.")
    monkeypatch.setenv("TZ", "Europe/Berlin")
    time.tzset()
    yield lambda *parts: datetime(*parts).timestamp()
    monkeypatch.undo()
    time.tzset()


def test_a_change_of_the_clock_moves_nothing(berlin: Callable[..., float]) -> None:
    day = 86400
    assert next_time(berlin(2026, 3, 28, 19, 0), (19, 0)) == berlin(2026, 3, 28, 19, 0) + day - 3600
    assert next_time(berlin(2026, 10, 24, 19, 0), (19, 0)) == berlin(2026, 10, 24, 19, 0) + day + 3600
    # In the night of March, 02:30 does not exist. In October, it comes twice and counts once.
    missing = next_time(berlin(2026, 3, 28, 12, 0), (2, 30))
    assert datetime.fromtimestamp(missing) == datetime(2026, 3, 29, 3, 30)
    twice = next_time(berlin(2026, 10, 24, 12, 0), (2, 30))
    assert datetime.fromtimestamp(next_time(twice, (2, 30))) == datetime(2026, 10, 26, 2, 30)
    # Quiet hours follow the clock on the wall in these nights, too.
    assert in_hours(berlin(2026, 3, 29, 6, 59), "22:00", "07:00")
    assert not in_hours(berlin(2026, 3, 29, 7, 0), "22:00", "07:00")
    assert not in_hours(berlin(2026, 10, 25, 7, 0), "22:00", "07:00")


def test_tomorrow_morning() -> None:
    def morning(hour: int) -> datetime:
        return datetime.fromtimestamp(next_morning(datetime(2026, 6, 1, hour).timestamp()))

    assert morning(12) == morning(23) == morning(6) == datetime(2026, 6, 2, 8)
    assert morning(1) == datetime(2026, 6, 1, 8)
    assert is_undisturbed(disturb_until("tomorrow", START), START) and disturb_until("off", START) == 0


def test_the_settings_refuse_nonsense_and_keep_what_was_there(desk: Desk) -> None:
    before = desk.center.options()
    nonsense: tuple[object, ...] = (
        None, [], {}, {"on": "yes"}, {"from": "25:00"}, {"from": ""}, {"to": "7"}, {"from": "07:00"}, {"unknown": True}, {"disturb": 1},
        {"on": False, "from": "nonsense"}, {"quiet": 1}, {"from": 5},
    )  # fmt: skip
    for wrong in nonsense:
        with pytest.raises(Problem):
            desk.center.change(wrong)
    for source, topic, enabled in (("nobody", "", True), ("veil", "nothing", True), ("veil", "", "yes"), ("veil", "", None)):  # fmt: skip
        with pytest.raises(Problem):
            desk.center.choose(source, topic, enabled)
    assert desk.center.options() == before


def test_the_test_says_honestly_what_happened(desk: Desk) -> None:
    assert desk.center.test() == {"computer": "shown", "problem": "", "quiet": False}
    assert desk.screen.shown == [("Veil", "This is a test: Notifications look like this.")]
    desk.center.disturb("always")
    desk.screen.problem = "Nobody is logged in."
    assert desk.center.test() == {"computer": "problem", "problem": "Nobody is logged in.", "quiet": True}
    desk.center.change({"host": False})
    assert desk.center.test()["computer"] == "off"
    with pytest.raises(Problem, match="many tests"):
        for _ in range(50):
            desk.center.test()
    desk.center.change({"on": False})
    with pytest.raises(Problem, match="on first"):
        desk.center.test()


# --- The way to the screen of each system ---


class Recorder:
    """Starts nothing, but refuses what ``process.run`` would refuse."""

    def __init__(self, code: int = 0) -> None:
        self.code = code
        self.calls: list[tuple[list[str], list[str], dict[str, str]]] = []

    def __call__(self, binary: Path, options: Any = (), values: Any = (), *, timeout: float, environment: Any = None) -> ProcessResult:  # fmt: skip
        from veil.core.process import _check

        _check(Path(sys.executable), options, values)
        assert timeout <= 15
        self.calls.append((list(options), list(values), dict(environment or {})))
        return ProcessResult(self.code, b"", b"", False)


@pytest.mark.parametrize("text", [text.replace("\0", "") for text in HOSTILE if "\ud800" not in text])
def test_texts_never_become_options_or_code(text: str, tmp_path: Path) -> None:
    start, tool = Recorder(), tmp_path / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    tool.parent.mkdir(parents=True)
    tool.touch()
    for only in ("notify-send", "gdbus"):
        LinuxNotes(lambda name, only=only: tool if name == only else None, start).show(text, text)  # type: ignore[misc]
    MacNotes(start, tool).show(text, text)
    WindowsNotes(start, str(tmp_path)).show(text, text)
    send, bus, mac, windows = start.calls
    assert (
        send[0][-1] == "--"
        and len(send[1]) == 2
        and not any(value.startswith(("-", "@", "/")) for value in send[1])
    )
    assert "<b>" not in send[1][1] and "<b>" not in bus[0][-4]
    assert all(value.startswith("'") and value.endswith("'") for value in (bus[0][-5], bus[0][-4]))
    assert mac[0] == [part for line in MacNotes.SCRIPT for part in ("-e", line)] and len(mac[1]) == 2
    assert windows[0][-1] == WindowsNotes.SCRIPT and windows[1] == [] and windows[2] == {"VEIL_NOTE_TITLE": text, "VEIL_NOTE_TEXT": text}  # fmt: skip


def test_a_computer_that_cannot_show_messages_says_so_calmly(tmp_path: Path) -> None:
    def slow(*args: Any, **options: Any) -> ProcessResult:
        raise ProcessError("notify-send took too long and was stopped.")

    ways: list[tuple[HostNotes, bool]] = [
        (LinuxNotes(lambda name: None), False), (MacNotes(tool=tmp_path / "none"), False), (WindowsNotes(folder=str(tmp_path)), False),
        (LinuxNotes(lambda name: tmp_path / name, Recorder(1)), True), (LinuxNotes(lambda name: tmp_path / name, slow), True),
    ]  # fmt: skip
    for way, works in ways:
        assert way.works() is works
        with pytest.raises(Problem, match="This computer") as caught:
            way.show("Title", "Text")
        assert "notify-send" not in str(caught.value) and str(tmp_path) not in str(caught.value)


@pytest.mark.skipif(
    sys.platform != "linux" or not find_binary("bash"), reason="needs a shell script as a stand-in"
)
def test_the_real_way_through_a_process(tmp_path: Path) -> None:
    """A stand-in for the program of the desktop writes down exactly what it got."""
    tool = tmp_path / "notify-send"
    tool.write_text(f"#!{find_binary('bash')}\nprintf '%s\\n' \"$@\" > '{tmp_path}/seen'\n")
    tool.chmod(0o700)
    LinuxNotes(lambda name: tool).show("Cards", "$(touch hacked) <b>")
    seen = (tmp_path / "seen").read_text().splitlines()
    assert seen[-3:] == ["--", "Cards", "$(touch hacked) &lt;b&gt;"] and not list(tmp_path.glob("**/hacked"))


# --- Waiting ---


@pytest.mark.parametrize("make", [make_sleeper, PlainSleeper])
def test_waiting_ends_at_the_moment_or_when_somebody_wakes_it(make: Callable[[], Any]) -> None:
    sleeper = make()
    try:
        begin = time.monotonic()
        sleeper.until(time.time() + 0.3)
        assert 0.25 < time.monotonic() - begin < 5
        for moment in (0.0, time.time() - 100):  # Long ago.
            sleeper.until(moment)
        sleeper.wake()
        sleeper.wake()
        sleeper.until(time.time() + 1000)  # Woken before it slept.
        threading.Timer(0.2, sleeper.wake).start()
        sleeper.until(time.time() + 1e9)
        assert time.monotonic() - begin < 10
    finally:
        sleeper.close()
        sleeper.wake()  # Too late, but harmless.


@pytest.mark.skipif(sys.platform != "linux", reason="only Linux tells how often a thread was woken")
def test_a_waiting_reminder_costs_nothing(tmp_path: Path, screen: Screen) -> None:
    desk = Desk(tmp_path, screen)
    desk.center._make_sleeper = make_sleeper
    desk.clock.now = time.time()
    try:
        desk.center.start()
        desk.center.change({"on": True})
        desk.addon().remind(dose(time.time() + 3600))
        time.sleep(0.5)
        thread = desk.center._thread
        assert thread is not None
        status = Path(f"/proc/self/task/{thread.native_id}/status")

        def woken() -> list[str]:
            return [line for line in status.read_text().splitlines() if "ctxt_switches" in line]

        before, files = woken(), len(list(Path("/proc/self/fd").iterdir()))
        time.sleep(1.5)
        assert woken() == before
        desk.center.change({"on": False})
        wait_for(lambda: not desk.center.waits)
        wait_for(lambda: len(list(Path("/proc/self/fd").iterdir())) == files - 2)  # Nothing is left open.
    finally:
        desk.close()
