# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What Cards, Fetch, long tasks and backups say, the routes for the page, and what a backup takes along."""

from __future__ import annotations

import queue
import sqlite3
import threading
import time
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from tests.cards import cards_of
from tests.conftest import Screen
from tests.helpers import PASSWORD, Browser, FakeWeb, finish, wait_for
from tests.test_backup import Again, add_media, again, everything_in, full, make, prepare, quick_keys
from tests.test_backup_cloud import DAY, Clock, clock, plan, ring, service, storage
from tests.test_fetch import Desk as Loading
from tests.test_fetch import Site, desk
from veil.app import Application
from veil.core.contract import Addon
from veil.core.described import ContractError
from veil.core.errors import Problem
from veil.core.folders import Folders
from veil.core.job import Job, JobHandler
from veil.core.notifications import tasks
from veil.core.notifications.notes import Note, Reminder, Topic
from veil.core.times import next_time

__all__ = ["add_media", "again", "clock", "desk", "full", "quick_keys", "service", "storage"]
API = "/api/notifications"


def on(browser: Browser, *topics: tuple[str, str]) -> None:
    assert browser.post(f"{API}/options", {"options": {"on": True}}).status == 200
    for source, topic in topics:
        assert browser.post(f"{API}/topic", {"source": source, "topic": topic, "enabled": True}).status == 200


def notes(browser: Browser) -> list[dict[str, Any]]:
    return list(browser.get(API).json["notes"])


def threads() -> list[str]:
    return [thread.name for thread in threading.enumerate() if thread.name == "notifications"]


# --- The routes ---


def test_nothing_is_on_and_nothing_runs_in_a_new_veil(browser: Browser, veil: Application) -> None:
    assert browser.get(API).json == {
        "ok": True,
        "on": False,
        "notes": [],
        "new": 0,
        "quiet": False,
        "here": True,
    }
    options = browser.get(f"{API}/options").json
    assert options["on"] is False and all(
        item["id"] == "veil" or not item["on"] for item in options["sources"]
    )
    assert {item["id"] for item in options["sources"]} >= {"veil", "cards", "fetch"}
    assert threads() == [] and not veil.notifications.waits


ROUTES = [("GET", ""), ("GET", "/options"), *(("POST", f"/{name}") for name in ("act", "snooze", "clear", "seen", "options", "topic", "disturb", "test"))]  # fmt: skip


@pytest.mark.parametrize(("method", "path"), ROUTES)
def test_only_the_owner_gets_in(veil: Application, browser: Browser, screen: Screen, method: str, path: str) -> None:  # fmt: skip
    on(browser)
    stranger = Browser(browser.port)
    body = b"{}" if method == "POST" else None
    headers: dict[str, str | None] = {"Content-Type": "application/json"} if body else {}
    assert stranger.send(method, f"{API}{path}", body, headers).status == 401
    if method == "POST":
        # A page of somebody else can use the cookie, but does not know the token.
        stranger.cookie = browser.cookie
        assert stranger.post(f"{API}{path}", {}).status == 403
        assert browser.post(f"{API}{path}", b"{" * 5).status == 400
        assert browser.post(f"{API}{path}", {"text": "x" * 5000}).status == 413
    assert screen.shown == [] and veil.notifications.on


@pytest.mark.parametrize(
    ("path", "body", "status"),
    [
        ("act", {"id": "nothing", "action": "clear"}, 404), ("act", {"id": ["x"], "action": {}}, 404), ("snooze", {"id": "x", "wait": "year"}, 400),
        ("snooze", {"id": "' OR 1=1 --", "wait": "hour"}, 404), ("topic", {"source": "../x", "enabled": True}, 404), ("topic", {}, 404),
        ("options", {"options": {"on": 1}}, 400), ("options", {"options": None}, 400), ("options", {}, 400), ("disturb", {"until": 5}, 400),
    ],
)  # fmt: skip
def test_strange_requests_change_nothing(browser: Browser, veil: Application, path: str, body: Any, status: int) -> None:  # fmt: skip
    on(browser)
    veil.notifications.notify("veil", Note("backups", "Stays"))
    before = browser.get(f"{API}/options").json
    assert browser.post(f"{API}/{path}", body).status == status
    assert browser.get(f"{API}/options").json == before and [note["title"] for note in notes(browser)] == [
        "Stays"
    ]


def test_every_device_sees_the_same_list(browser: Browser, veil: Application) -> None:
    on(browser)
    veil.notifications.notify("veil", Note("backups", "One"))
    phone = Browser(browser.port)
    phone.login()
    (note,) = notes(phone)
    assert phone.post(f"{API}/seen", {}).status == 200 and browser.get(API).json["new"] == 0
    assert phone.post(f"{API}/snooze", {"id": note["id"], "wait": "hour"}).json["until"] > time.time() + 3500
    assert notes(browser)[0]["returns"] > 0
    assert (
        browser.post(f"{API}/act", {"id": note["id"], "action": "clear"}).json["notes"] == [] == notes(phone)
    )


def test_the_test_message(browser: Browser, screen: Screen) -> None:
    assert browser.post(f"{API}/test", {}).status == 400
    on(browser)
    assert browser.post(f"{API}/test", {}).json == {
        "ok": True,
        "computer": "shown",
        "problem": "",
        "quiet": False,
    }
    assert len(screen.shown) == 1 and len(notes(browser)) == 1
    screen.problem = "This computer did not show the message."
    assert browser.post(f"{API}/test", {}).json["computer"] == "problem"


# --- Cards ---


class Wall:
    """The clock on the wall, for the notifications and for Cards."""

    def __init__(self, veil: Application, now: float) -> None:
        self.now = now
        self.veil = veil
        self.cards = cards_of(veil)
        self.cards._clock = self.time
        veil.notifications._clock = self.time

    def time(self) -> float:
        return self.now

    def reach(self, when: float) -> None:
        self.now = when
        self.veil.notifications.look()
        wait_for(lambda: (self.veil.notifications._next or 0) > self.now)


def planned(veil: Application) -> list[datetime]:
    rows = veil.database.read("SELECT at FROM notification_plans WHERE owner = 'cards'")
    return [datetime.fromtimestamp(row["at"]) for row in rows]


def test_cards_remind_at_the_chosen_time_and_only_if_cards_wait(
    browser: Browser, veil: Application, screen: Screen
) -> None:
    noon = datetime.now().replace(hour=12, minute=0, second=0, microsecond=0)
    wall = Wall(veil, noon.timestamp())
    assert planned(veil) == [] and wall.cards._desk is None
    on(browser, ("cards", ""))
    wait_for(lambda: planned(veil) == [noon.replace(hour=19)])
    assert wall.cards._desk is None  # Nothing is counted before it is time.
    assert browser.post("/api/settings", {"addon": "cards", "values": {"remind_at": "20:30"}}).status == 200
    evening = noon.replace(hour=20, minute=30)
    wait_for(lambda: planned(veil) == [evening])
    wall.reach(evening.timestamp())
    assert notes(browser) == [] and screen.shown == []  # There are no cards yet.
    evening = datetime.fromtimestamp(next_time(evening.timestamp(), (20, 30)))
    assert planned(veil) == [evening]

    deck = browser.post("/api/addons/cards/deck", {"name": "Words"}).json["id"]
    for word in ("Hund", "Katze"):
        assert browser.post("/api/addons/cards/add", {"kind": 1, "deck": deck, "fields": [word, "x"]}).status == 200  # fmt: skip
    wall.reach(evening.timestamp())
    (note,) = notes(browser)
    assert (note["title"], note["text"], note["href"], note["name"]) == ("Time to learn", "2 cards are waiting.", "cards", "Cards")  # fmt: skip
    assert screen.shown == [("Cards", "Time to learn: 2 cards are waiting.")]
    assert planned(veil) == [datetime.fromtimestamp(next_time(evening.timestamp(), (20, 30)))]

    # Whoever has learned everything does not need the note any more.
    while card := browser.get(f"/api/addons/cards/next/{deck}").json["card"]:
        browser.post("/api/addons/cards/answer", {"id": card["id"], "revision": card["revision"], "rating": 4})  # fmt: skip
    assert notes(browser) == []


def test_cards_remind_on_chosen_days_and_say_how_long_it_takes(
    browser: Browser, veil: Application, screen: Screen
) -> None:
    friday = datetime(2030, 3, 8, 12)
    wall = Wall(veil, friday.timestamp())
    on(browser, ("cards", ""))
    values = {"remind_days": "Monday to Friday", "remind_least": 2}
    assert browser.post("/api/settings", {"addon": "cards", "values": values}).status == 200
    evening = friday.replace(hour=19)
    wait_for(lambda: planned(veil) == [evening])
    deck = browser.post("/api/addons/cards/deck", {"name": "Words"}).json["id"]
    browser.post("/api/addons/cards/add", {"kind": 1, "deck": deck, "fields": ["Hund", "x"]})
    wall.reach(evening.timestamp())
    assert notes(browser) == [], "one card is not enough"
    monday = datetime(2030, 3, 11, 19)
    assert planned(veil) == [monday], "no one is asked at the weekend"
    browser.post("/api/addons/cards/add", {"kind": 1, "deck": deck, "fields": ["Katze", "x"]})
    for index in range(12):  # Somebody needs 45 seconds for each card.
        veil.database.write("INSERT INTO cards_reviews (card, deck, at, day, rating, state, days, next, took) VALUES (1, ?, ?, 1, 3, 1, 1, 1, 45000)", deck, index)  # fmt: skip
    veil.database.write(
        "UPDATE cards_cards SET state = 2, due = 0 WHERE id = (SELECT MIN(id) FROM cards_cards)"
    )
    wall.reach(monday.timestamp())
    (note,) = notes(browser)
    assert note["text"] == "2 cards are waiting: 1 to repeat and 1 new. That takes about 2 minutes."


@pytest.mark.parametrize("value", ["", "7", "24:00", "19:00; DROP TABLE", "19:60", "١٩:٠٠"])
def test_cards_refuse_a_strange_time(browser: Browser, value: str) -> None:
    assert browser.post("/api/settings", {"addon": "cards", "values": {"remind_at": value}}).status == 400


def test_switching_cards_off_ends_its_reminder(browser: Browser, veil: Application) -> None:
    on(browser, ("cards", ""))
    wait_for(lambda: len(planned(veil)) == 1 and threads() == ["notifications"])
    browser.post("/api/addons/switch", {"addon": "cards", "enabled": False})
    assert planned(veil) == []
    wait_for(lambda: threads() == [])
    browser.post("/api/addons/switch", {"addon": "cards", "enabled": True})
    wait_for(lambda: len(planned(veil)) == 1)


def test_a_missed_reminder_comes_once_after_a_restart(browser: Browser, veil: Application, screen: Screen, again: Again) -> None:  # fmt: skip
    on(browser, ("cards", ""))
    wait_for(lambda: len(planned(veil)) == 1)
    deck = browser.post("/api/addons/cards/deck", {"name": "Words"}).json["id"]
    browser.post("/api/addons/cards/add", {"kind": 1, "deck": deck, "fields": ["Hund", "dog"]})
    veil.notifications.close()
    veil.database.write("UPDATE notification_plans SET at = ?", time.time() - 3 * DAY)
    new = again(veil)
    wait_for(lambda: len(screen.shown) == 1 and planned(new) and planned(new)[0] > datetime.now())
    assert new.notifications.public()["new"] == 1
    newer = again(new)
    wait_for(lambda: newer.notifications.waits)
    time.sleep(0.2)
    assert len(screen.shown) == 1 and len(newer.notifications.public()["notes"]) == 1


# --- Fetch ---


def test_fetch_says_once_that_everything_is_there(desk: Loading, screen: Screen) -> None:
    on(desk.browser, ("fetch", ""), ("veil", "tasks"))
    sites = [Site(desk.web, b"x" * 100, path=f"files.example/secret-{number}.iso") for number in range(3)]
    desk.add(*(site.url for site in sites))
    desk.ended(3)
    wait_for(lambda: notes(desk.browser))
    (note,) = notes(desk.browser)
    assert (note["title"], note["text"], note["href"]) == (
        "Downloads finished",
        "3 downloads finished.",
        "fetch",
    )
    wait_for(lambda: screen.shown)  # The screen comes after the page, in a thread of its own.
    assert "secret-" in note["private"] and "secret-" not in str(screen.shown) and len(screen.shown) == 1
    desk.add("https://gone.example/private.iso")
    desk.ended(4)
    wait_for(lambda: notes(desk.browser)[0]["title"] == "Downloads failed")
    (note,) = notes(desk.browser)
    assert note["text"] == "1 download did not work." and note["private"] == "private.iso"


def test_fetch_says_nothing_if_nobody_asked(desk: Loading, screen: Screen) -> None:
    on(desk.browser)
    desk.add(Site(desk.web, b"x" * 100).url)
    desk.ended()
    wait_for(lambda: desk.veil.jobs.active() == 0)
    assert notes(desk.browser) == [] and screen.shown == []


# --- Long tasks ---


def work(kind: str) -> Any:
    def run(job: Job, params: dict[str, Any]) -> dict[str, Any]:
        if kind == "fails":
            raise Problem("The disk is full.")
        while kind == "waits":
            job.pause(0.01)
        job.told = kind == "told"
        return {}

    return run


@pytest.mark.parametrize(
    ("kind", "title"),
    [("works", "A task is finished"), ("fails", "A task did not work"), ("told", ""), ("waits", "")],
)
def test_long_tasks(browser: Browser, veil: Application, screen: Screen, monkeypatch: pytest.MonkeyPatch, kind: str, title: str) -> None:  # fmt: skip
    veil.jobs.register("compressor", {kind: JobHandler(run=work(kind))})
    told: queue.Queue[str] = queue.Queue()
    # Whoever joins last hears it last, so all others know about the end of a job by then.
    veil.jobs.on_end.append(lambda job, seconds: told.put(job.id))

    def do() -> None:
        job = veil.jobs.submit("compressor", kind, {}, title="Compress my diary.pdf")
        if kind == "waits":
            veil.jobs.cancel(job.id)
        finish(veil.jobs, job.id)
        if kind == "waits":  # Nobody hears about a job that was cancelled.
            wait_for(lambda: not veil.jobs._threads)
        else:
            assert told.get(timeout=20) == job.id

    on(browser)
    monkeypatch.setattr(tasks, "LONG", 0.0)
    do()
    assert notes(browser) == []  # This is one of the few things that are off until somebody wants them.
    on(browser, ("veil", "tasks"))
    monkeypatch.setattr(tasks, "LONG", 60.0)
    do()
    assert notes(browser) == []  # It was quick.
    monkeypatch.setattr(tasks, "LONG", 0.0)
    do()
    if not title:
        assert notes(browser) == []
        return
    wait_for(lambda: notes(browser))
    (note,) = notes(browser)
    assert (note["title"], note["text"], note["href"]) == (title, "Compressor", "compressor")
    assert "diary" in note["private"] and ("disk is full" in note["private"]) == (kind == "fails")
    wait_for(lambda: screen.shown == [("Veil", f"{title}: Compressor")])


def test_a_listener_that_fails_does_not_harm_the_queue(veil: Application) -> None:
    def broken(job: Job, seconds: float) -> None:
        raise RuntimeError("broken")

    veil.jobs.on_end.insert(0, broken)
    veil.jobs.register("compressor", {"works": JobHandler(run=work("works"))})
    for _number in range(2):
        job = veil.jobs.submit("compressor", "works", {}, title="x")
        assert finish(veil.jobs, job.id).state == "succeeded"


# --- Backups ---


@pytest.mark.parametrize("service", ["s3"], indirect=True)
def test_a_backup_that_does_not_work(
    veil: Application, browser: Browser, service: str, clock: Clock, screen: Screen, monkeypatch: pytest.MonkeyPatch
) -> None:  # fmt: skip
    from veil.core.services.base import ServiceProblem

    def broken(*_: Any) -> None:
        raise ServiceProblem("The bucket “my-bucket” does not answer.", later=True)

    plan(browser, service)
    on(browser)
    with monkeypatch.context() as patch:
        patch.setattr("veil.core.services.folder.ScopedFolder.upload", broken)
        for count in (1, 1, 1, 1, 2):  # The first and the last one pop up. In between, only the list changes.
            ring(veil, clock)
            (note,) = notes(browser)
            assert note["title"] == "An automatic backup did not work" and note["href"] == "settings/backup"
            assert "my-bucket" in note["private"] and "my-bucket" not in str(screen.shown)
            wait_for(lambda count=count: len(screen.shown) == count)  # type: ignore[misc]
    ring(veil, clock)
    assert notes(browser) == []  # It worked at last.


def test_a_backup_takes_the_choices_along_but_not_the_list(
    full: Application,
    browser: Browser,
    tmp_path: Path,
    again: Again,
) -> None:
    on(browser, ("cards", ""))
    browser.post(f"{API}/options", {"options": {"quiet": True, "from": "21:15"}})
    browser.post(f"{API}/disturb", {"until": "always"})
    full.notifications.notify("veil", Note("backups", "Only on this computer"))
    wait_for(lambda: len(planned(full)) == 1)
    path = make(browser, full, tmp_path / "one", phrase="")
    found = everything_in(path, tmp_path)
    assert b"21:15" in found and b"Only on this computer" not in found and b"Time to learn" not in found

    browser.post(f"{API}/options", {"options": {"quiet": False}})
    browser.post(f"{API}/disturb", {"until": "off"})
    assert prepare(browser, full, path, "").state == "succeeded"
    full.backups.apply()
    new = again(full)
    options = new.notifications.options()
    assert options["on"] and options["quiet"] and options["from"] == "21:15" and options["disturb"] == 0
    assert {item["id"]: item["on"] for item in options["sources"]}["cards"]
    assert [note["title"] for note in new.notifications.public()["notes"]] == ["Only on this computer"]
    wait_for(lambda: len(planned(new)) == 1)


def test_data_of_the_version_before_gets_the_new_tables(tmp_path: Path, web: FakeWeb) -> None:
    folders = Folders(tmp_path / "d", tmp_path / "c", tmp_path / "l", tmp_path / "d")
    old = Application(folders, outbound=web.client(), announce=lambda code: None)
    old.owner.set(PASSWORD)
    old.close()
    with sqlite3.connect(folders.data / "veil.db") as database:  # As 1.3.0 left it.
        for table in (
            "notifications",
            "notification_plans",
            "notification_choices",
            "notification_stamps",
            "notification_calm",
        ):
            database.execute(f"DROP TABLE {table}")
        database.execute("DELETE FROM migrations WHERE component = 'notifications'")
    database.close()
    new = Application(folders, outbound=web.client(), announce=lambda code: None)
    try:
        new.start()
        assert not new.notifications.on and new.owner.verify(PASSWORD) and not new.notifications.waits
        new.notifications.change({"on": True})
        assert new.notifications.notify("veil", Note("backups", "Works"))
    finally:
        new.close()


# --- The contract ---


class PillsAddon(Addon):
    """What a logbook for medicine will need: exact times, "Done", and to be asked at the last moment."""

    id, name, description, icon = "pills", "Pills", "When to take what.", "heart"
    notifies = (Topic("dose", "Doses"),)

    def __init__(self, context: Any) -> None:
        super().__init__(context)
        self.taken: list[str] = []

    def plan_reminders(self, now: float) -> None:
        self.context.remind(Reminder("dose", "Time for your medicine", private="One tablet", key="dose-1", at=now + 0.3))  # fmt: skip

    def reminder_due(self, reminder: Reminder) -> Note | None:
        return None if reminder.key in self.taken else reminder

    def note_action(self, key: str, action: str) -> None:
        self.taken.append(f"{key} {action}")


class QuietAddon(Addon):
    id, name, description, icon = "still", "Still", "Says nothing.", "heart"


@pytest.fixture
def pills(folders: Folders) -> Iterator[Application]:
    app = Application(folders, addons=[PillsAddon, QuietAddon], announce=lambda code: None)
    app.owner.set(PASSWORD)
    app.start()
    yield app
    app.close()


def test_an_addon_plans_shows_and_hears_the_answer(pills: Application, serve: Any, screen: Screen) -> None:
    browser = serve(pills)
    browser.login()
    on(browser, ("pills", ""))
    wait_for(
        lambda: screen.shown == [("Pills", "Time for your medicine")]
    )  # The real clock, and the real thread.
    (note,) = notes(browser)
    assert note["private"] == "One tablet" and note["actions"] == [{"id": "done", "label": "Done"}]
    assert browser.post(f"{API}/act", {"id": note["id"], "action": "done"}).json["notes"] == []
    assert browser.post(f"{API}/act", {"id": note["id"], "action": "done"}).status == 404
    addon = pills.addons.addons["pills"]
    assert isinstance(addon, PillsAddon) and addon.taken == ["dose-1 done"]
    wait_for(lambda: threads() == [])


def test_an_addon_only_says_what_it_declared(pills: Application) -> None:
    still, some = pills.addons.addons["still"].context, pills.addons.addons["pills"].context
    for wrong in (
        lambda: still.notify(Note("dose", "x")), lambda: still.remind(Reminder("dose", "x", key="a")), lambda: still.withdraw_note("a"),
        lambda: still.cancel_reminder("a"), lambda: some.notify(Note("other", "x")),
    ):  # fmt: skip
        with pytest.raises(ContractError):
            wrong()

    class Wrong(QuietAddon):
        id = "wrong"
        notifies = (Topic("time", "Time", settings=("nothing",)),)

    with pytest.raises(ContractError, match="wrong"):
        Wrong.check()
    for taken in ("veil", "notifications"):
        with pytest.raises(ContractError):
            type("Taken", (QuietAddon,), {"id": taken}).check()  # type: ignore[attr-defined]


def test_addons_by_other_people_cannot_say_anything() -> None:
    from veil.core.community import guest

    assert all(not getattr(item, "notifies", ()) for item in vars(guest).values() if isinstance(item, type))
