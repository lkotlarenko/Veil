# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Addons and the spaces of people are only there while somebody needs them. None of the locks in front of them gets weaker by that."""

from __future__ import annotations

import http.client
import os
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from tests.files import picture
from tests.helpers import PASSWORD, Browser, FakeWeb, finish, wait_for
from tests.household import Person, invite
from tests.test_drop import begin, part, put
from veil.addons.calendar.addon import CalendarAddon
from veil.app import ADDONS, Application
from veil.core.contract import Addon
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.folders import Folders
from veil.core.job import SUCCEEDED, JobHandler
from veil.core.lifecycle import COLD, RESTING, WARM, Lifecycle
from veil.core.sleeper import make_sleeper
from veil.core.stands import Stand


@pytest.fixture
def fresh(folders: Folders, web: FakeWeb, serve: Any) -> Iterator[tuple[Application, Browser]]:
    """A Veil that has just started. Nobody has used any addon."""
    app = Application(folders, outbound=web.client(), announce=lambda code: None)
    app.owner.set(PASSWORD)
    app.start()
    browser = serve(app)
    yield app, browser
    app.server.stop()
    app.close()


@pytest.fixture
def anna(veil: Application, browser: Browser) -> Person:
    return invite(veil, browser, "Anna")


@pytest.fixture
def ben(veil: Application, browser: Browser) -> Person:
    return invite(veil, browser, "Ben", "green")


def let_time_pass(stand: Stand, seconds: float) -> None:
    stand._used -= seconds
    if stand._rested is not None:
        stand._rested -= seconds


def awake(app: Application) -> set[str]:
    return {stand.id for stand in app.own.addons.awake}


# --- Loading ---


def test_the_start_loads_no_addon_and_nothing_heavy(tmp_path: Path) -> None:
    code = """
import sys
from pathlib import Path
from veil.app import Application
from veil.core.folders import Folders
base = Path(sys.argv[1])
app = Application(Folders(base, base / "cache", base / "logs", base), announce=lambda code: None)
app.start()
print(*sys.modules)
app.close()
"""
    for _ in range(2):  # At the very first start, some addons say when they want to be woken.
        done = subprocess.run([sys.executable, "-c", code, str(tmp_path / "new")], capture_output=True, text=True, check=True,
                              env={**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)})  # fmt: skip
    loaded = set(done.stdout.split())
    addons = {name for name in loaded if name.startswith("veil.addons.") and name.count(".") > 2}
    assert addons == {f"veil.addons.{about.id}.about" for about in ADDONS}
    heavy = {"veil.core.media", "veil.core.recognition", "veil.core.workers", "veil.core.services.s3", "veil.core.backup.packing",
             "veil.core.community.packages", "segno", "xml", "zipfile", "tarfile"}  # fmt: skip
    assert heavy & loaded == set()


@pytest.mark.parametrize("about", ADDONS, ids=lambda about: about.id)
def test_what_an_addon_says_about_itself_is_true(about: Any) -> None:
    """This is all that Veil knows before the addon is loaded."""
    kind = about.load()
    assert issubclass(kind, about) and issubclass(kind, Addon)
    for name in vars(about):
        if not name.startswith("_") and name != "load":
            assert name not in vars(kind), f"{name} is said twice"
    assert (kind.files_added is not Addon.files_added) == about.shows_new_files
    assert (kind.time_has_come is not Addon.time_has_come) == about.own_times
    assert (kind.find_files is not Addon.find_files) == about.offers_files
    assert (kind.keep_file is not Addon.keep_file) == about.keeps_files
    assert (kind.keep_cards is not Addon.keep_cards) == about.keeps_cards
    assert (kind.dated_items is not Addon.dated_items) == bool(about.calendar_feeds)
    # Veil itself keeps those that it counts.
    assert (kind.measured is not Addon.measured) == any(not one.counted for one in about.measures)
    assert (kind.carry_over is Addon.carry_over) == (kind.carry_on is Addon.carry_on)
    assert len(list(about.migrations)) == len(about.migrations)


def test_the_first_request_loads_an_addon(fresh: tuple[Application, Browser]) -> None:
    app, browser = fresh
    before = awake(app)
    assert app.own.addons.stands["math"].state == COLD and "math" not in before
    browser.login()
    for path in ("/api/addons", "/api/jobs", "/api/shared-folders", "/api/navigation"):
        browser.get(path)
    assert "math" not in awake(app)
    assert browser.get("/api/addons/math/state").status in {200, 404}
    assert awake(app) - before == {"math"} and app.own.addons.stands["math"].state == WARM


def test_nobody_wakes_an_addon_without_permission(fresh: tuple[Application, Browser], monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    """All checks come first, and they are the same for an addon that rests."""
    app, browser = fresh
    stand = app.own.addons.stands["text"]
    woken: list[str] = []
    monkeypatch.setattr(Stand, "wake", lambda self: woken.append(self.id))
    path = "/api/addons/text/memory"
    assert browser.get(path).status == browser.post(path, {}).status == 401
    monkeypatch.undo()
    browser.login()
    stand.rest()
    monkeypatch.setattr(Stand, "wake", lambda self: woken.append(self.id))
    good = f"http://127.0.0.1:{browser.port}"
    assert browser.get(path, Host="evil.example").status in {400, 403, 421}
    for headers in ({"Origin": "http://evil.example"}, {"X-Veil-CSRF": "wrong"}, {"X-Veil-CSRF": None}, {"Cookie": None}):  # fmt: skip
        sent = {"Content-Type": "application/json", "Origin": good, **headers}
        assert browser.send("POST", path, b"{}", sent).status in {401, 403}, headers
    assert browser.get(path, **{"Sec-Fetch-Site": "cross-site"}).status == 403
    assert browser.get("/api/addons/nothing/x").status == 404
    assert woken == []


def test_an_addon_that_is_off_stays_away(browser: Browser, veil: Application) -> None:
    assert browser.post("/api/addons/switch", {"addon": "math", "enabled": False}).status == 200
    assert browser.get("/api/addons/math/state").status == 404
    assert "math" not in veil.addons.stands


def test_nobody_wakes_an_addon_that_was_just_switched_off(browser: Browser, veil: Application) -> None:
    """A request or a reminder can still hold on to its stand at this moment."""
    stand = veil.addons.stands["math"]
    browser.post("/api/addons/switch", {"addon": "math", "enabled": False})
    with pytest.raises(Problem, match="switched off"):
        stand.enter()
    assert stand.present is None


# --- Resting ---


def test_an_addon_rests_when_nobody_needs_it_and_comes_back(
    gallery: Any, browser: Browser, veil: Application
) -> None:
    stand = veil.addons.stands["gallery"]
    browser.get("/api/addons/gallery/version")
    old = stand.present
    wait_for(lambda: stand._users == 0)  # The answer may be here a moment before its end is noticed there.
    assert not veil.addons.work(600.0) and stand.state == WARM
    let_time_pass(stand, 601)
    veil.addons.work(600.0)
    assert stand.state == RESTING and ("gallery", "scan") not in veil.jobs._handlers
    assert browser.get("/api/addons/gallery/version").status == 200
    assert stand.state == WARM and stand.present is not old and stand.wakes == 2
    assert ("gallery", "scan") in veil.jobs._handlers


def test_it_keeps_what_must_not_be_forgotten(gallery: Any, veil: Application, tmp_path: Path) -> None:
    stand = veil.addons.stands["gallery"]
    (tmp_path / "media" / "a.png").write_bytes(picture(1))
    gallery._list_changed()
    gallery._scanned = time.monotonic()
    gallery.changes._remember("job", [("a", "b")])
    version = gallery._version
    assert stand.rest()
    again: Any = stand.wake()
    assert again is not gallery and again._version == version and again._scan_if_old() is None
    assert again.changes.take_back("job") == [("a", "b")]


def test_nobody_loses_an_addon_while_using_it(veil: Application) -> None:
    stand = veil.addons.stands["math"]
    with stand.using() as addon:
        let_time_pass(stand, 10_000)
        assert not stand.rest() and stand.present is addon
        assert stand.rest_time(600.0) is None
    assert stand.rest()


def test_work_keeps_it_awake(veil: Application) -> None:
    stand, go_on = veil.addons.stands["math"], threading.Event()
    stand.wake()
    veil.jobs.register("math", {"long": JobHandler(lambda job, params: {"done": go_on.wait(20)})})
    veil.jobs.submit("math", "long", {}, title="Long")
    assert not stand.rest() and stand.state == WARM
    go_on.set()
    wait_for(lambda: not veil.jobs.is_busy("math"))
    assert stand.rest()


def test_a_space_stays_open_while_a_task_runs(veil: Application, browser: Browser, anna: Person) -> None:
    space, go_on = veil.household.enter(anna.id), threading.Event()
    space.addons.work(600.0, everything=True)
    space.jobs.register("math", {"long": JobHandler(lambda job, params: {"done": go_on.wait(20)})})
    space.jobs.submit("math", "long", {}, title="Long")
    assert not space.addons.awake and not space.leave()
    go_on.set()
    wait_for(lambda: not space.jobs.is_busy())
    assert veil.household.rest(anna.id)


def test_many_people_at_once_get_the_same_addon(veil: Application) -> None:
    """Whoever comes while it goes to rest or wakes up waits for that, and nobody gets one that has ended."""
    stand, faults, ended = veil.addons.stands["math"], [], threading.Event()
    closed: set[int] = set()

    def use() -> None:
        while not ended.is_set():
            with stand.using() as addon:
                if id(addon) in closed or stand.present is not addon:
                    faults.append("an addon that has ended")

    people = [threading.Thread(target=use) for _ in range(6)]
    for thread in people:
        thread.start()
    until = time.monotonic() + 1.0
    while time.monotonic() < until:
        stand.rest()
        time.sleep(0.001)
    ended.set()
    for thread in people:
        thread.join(20)
    assert not faults and stand.wakes >= 1 and stand._users == 0


def test_a_pinned_addon_stays(veil: Application, browser: Browser) -> None:
    stand = veil.addons.stands["math"]
    assert browser.post("/api/computer/pin", {"addon": "math", "pinned": True}).status == 200
    let_time_pass(stand, 100_000)
    veil.addons.work(600.0, everything=True)
    assert stand.state == WARM and stand.rest_time(600.0) is None
    assert veil.database.read("SELECT pinned FROM stands WHERE addon = 'math'")[0]["pinned"] == 1
    browser.post("/api/computer/pin", {"addon": "math", "pinned": False})
    veil.addons.work(600.0, everything=True)
    assert stand.state == RESTING


def test_it_learns_not_to_put_away_what_is_needed_again_at_once(veil: Application) -> None:
    stand = veil.addons.stands["math"]
    waits = []
    for _ in range(5):
        stand.wake()
        waits.append(stand.rhythm.patience(veil.lifecycle.usual))
        assert stand.rest()
    assert waits == sorted(waits) and waits[-1] >= 8 * waits[0]


def test_an_alarm_wakes_an_addon_that_rests(veil: Application, monkeypatch: pytest.MonkeyPatch) -> None:
    rung = []
    monkeypatch.setattr(CalendarAddon, "time_has_come", lambda self: rung.append(self))
    stand = veil.addons.stands["calendar"]
    stand.wake()
    veil.addons.alarms.set("calendar", time.time() + 0.3)
    assert stand.rest() and stand.state == RESTING
    wait_for(lambda: rung)
    wait_for(
        lambda: (veil.addons.alarms.of("calendar") or 1e12) > time.time() + 60
    )  # Nobody rings all the time.


def test_in_the_end_nothing_is_left_that_wakes_up(fresh: tuple[Application, Browser]) -> None:
    app, browser = fresh
    browser.login()
    browser.get("/api/addons/math/state")
    for name in ("notes", "cards", "gallery", "folio"):
        app.own.addons.stands[name].wake()
    app.change_rest({"rest": "Never"})
    wait_for(lambda: not app.lifecycle.waits or app.lifecycle._sleeper)
    app.change_rest({"rest": "Balanced"})
    # An answer arrives a moment before the addon is let go.
    wait_for(lambda: not app.own.addons.stands["math"]._users)
    assert app.lifecycle.rest(everything=True) >= 5
    app.lifecycle.look()
    alarms = app.own.addons.next_time(600.0)
    wait_for(lambda: app.lifecycle.waits == (alarms is not None))
    assert awake(app) == set() and not app.governor._thread


# --- The spaces of people ---


def test_a_member_who_is_away_has_no_open_database(veil: Application, browser: Browser, anna: Person) -> None:
    space = anna.space
    space.addons.stands["notes"].wake()
    assert anna.browser.post("/api/computer/rest", {}).status == 403
    assert browser.post("/api/computer/rest", {"profile": anna.id}).status == 200
    assert veil.household.find(anna.id) is None and space.closed
    shown = browser.get("/api/computer").json["people"]
    assert [(item["name"], item["state"]) for item in shown] == [("Anna", RESTING)]
    assert anna.browser.get("/api/addons/notes/list").status in {200, 404}
    assert anna.space is not space and anna.space.addons.stands["notes"].state == WARM


def test_only_the_own_session_wakes_a_space(
    veil: Application, browser: Browser, anna: Person, ben: Person
) -> None:
    for person in (anna, ben):
        assert veil.household.rest(person.id)
    for other in (browser, ben.browser):
        for path in (
            "/api/addons",
            "/api/home/glances",
            "/api/jobs",
            "/api/search?text=anna",
            "/api/notifications",
        ):
            assert other.get(path).status == 200
    assert veil.household.find(ben.id) and veil.household.find(anna.id) is None
    assert Browser(browser.port).get("/api/addons").status == 401
    Browser(browser.port).post("/api/login", {"profile": anna.id, "password": "wrong password"})
    assert veil.household.find(anna.id) is None, "a wrong password opens nothing"
    assert anna.browser.get("/api/addons").status == 200 and veil.household.find(anna.id)


def test_a_space_in_use_stays_open(veil: Application, browser: Browser, anna: Person) -> None:
    space = veil.household.hold(anna.id)
    assert space is not None
    refused = browser.post("/api/computer/rest", {"profile": anna.id})
    assert refused.status == 409 and "in use" in refused.json["error"]
    veil.household.release(space)
    assert browser.post("/api/computer/rest", {"profile": anna.id}).status == 200


def test_a_reminder_of_somebody_who_is_away_still_comes(
    veil: Application, browser: Browser, anna: Person
) -> None:
    anna.space.addons.alarms.set("notes", time.time() + 0.4)
    assert veil.household.rest(anna.id) and veil.household.find(anna.id) is None
    wait_for(lambda: veil.household.find(anna.id) is not None)


# --- What only the owner may see and do ---


def test_the_page_about_the_computer_belongs_to_the_owner(
    veil: Application, browser: Browser, anna: Person
) -> None:
    anna.space.addons.stands["notes"].wake()
    now = browser.get("/api/computer/now").json
    assert (
        now["memory"]["veil"] > 0
        and now["disk"]["floor"] == 1024**3
        and now["processor"][1] > now["processor"][0] > 0
    )
    assert now["room"].keys() == {"busy", "why", "holds"} and now["uptime"] >= 0
    shown = browser.get("/api/computer").json
    assert {item["id"] for item in shown["addons"]} == set(veil.addons.stands)
    assert [(item["name"], item["count"]) for item in shown["devices"]] == [("Owner", 1), ("Anna", 1)]
    assert "notes" not in str(shown["people"]), "what someone uses is no one else's business"
    for method, path in (
        ("GET", ""),
        ("GET", "/now"),
        ("POST", "/settings"),
        ("POST", "/rest"),
        ("POST", "/pin"),
    ):
        reply = anna.browser.get(f"/api/computer{path}") if method == "GET" else anna.browser.post(f"/api/computer{path}", {})  # fmt: skip
        assert reply.status == 403, path


def test_the_owner_chooses_how_soon_things_rest(veil: Application, browser: Browser) -> None:
    reply = browser.post(
        "/api/computer/settings", {"values": {"rest": "Never", "room": "Early", "room_for": "game"}}
    )
    assert reply.json["settings"] == {
        "rest": "Never",
        "room": "Early",
        "room_for": "game",
        "model_rest": "5",
        "model_cards": True,
    }
    assert veil.lifecycle.usual == 0 and all(item["rests_in"] is None for item in reply.json["addons"])
    for wrong in (
        {"rest": "Tomorrow"},
        {"network": True},
        {"room": 5},
        {"model_rest": "never"},
        {"model_cards": "no"},
        None,
    ):
        assert browser.post("/api/computer/settings", {"values": wrong}).status == 400
    assert veil.settings.get("network") is False


def test_a_real_wait_ends_at_the_right_moment() -> None:
    """The timer of this system, and not one of the tests."""
    life = Lifecycle(lambda: 1.0, sleeper=make_sleeper)
    at: list[float] = []

    class Thing:
        when: float | None = time.time() + 0.5

        def next_time(self, usual: float) -> float | None:
            return self.when

        def work(self, usual: float, *, everything: bool = False) -> int:
            if self.when and time.time() >= self.when:
                at.append(time.time() - self.when)
                self.when = None
            return 0

        def relax(self) -> None: ...

    life.join(Thing())
    life.start()
    wait_for(lambda: at)
    assert 0 <= at[0] < 5
    wait_for(lambda: not life.waits)
    life.close()


def test_the_search_only_wakes_addons_that_have_something_to_find(
    fresh: tuple[Application, Browser],
) -> None:
    app, browser = fresh
    browser.login()
    before = awake(app)  # Those with times of their own look at them once.
    assert browser.get("/api/search?text=anything").status == 200
    assert awake(app) - before == {addon.id for addon in ADDONS if addon.can_search} - before


def test_every_addon_says_what_it_can_be_asked_for(veil: Application) -> None:
    """Otherwise the search or the statistics would leave it out without a word."""
    for described in ADDONS:
        addon = described.load()
        assert described.can_search == (addon.find_items is not Addon.find_items), described.id
        assert described.tells_figures == (addon.figures is not Addon.figures), described.id


@pytest.mark.parametrize("name", ["gallery", "folio"])
def test_new_folders_are_looked_through_at_once_even_on_a_busy_computer(
    veil: Application, tmp_path: Path, name: str
) -> None:
    folder = tmp_path / "pictures"
    folder.mkdir()
    veil.governor._senses.full_screen = lambda: True  # type: ignore[method-assign]
    addon: Any = veil.addons.addons[name]
    look = addon._scan_if_old if name == "gallery" else addon.desk.scan_if_old
    addon.context.settings.set("folders", [str(folder)])
    assert finish(veil.jobs, look()["id"]).state == SUCCEEDED
    # The next search is one that nobody waits for.
    if name == "gallery":
        addon._forget_scan()
        assert finish(veil.jobs, look()["id"]).state == SUCCEEDED, "a quick look costs nearly nothing"
        waiting = addon.start_scan(background=True)["id"]
    else:
        addon.desk.scanned -= 1_000_000
        waiting = look()["id"]
    wait_for(lambda: veil.governor.holds)
    assert veil.jobs.get(waiting).snapshot()["patient"] is True  # type: ignore[union-attr]


# --- What goes on is never interrupted, and nothing that was planned is missed ---


def slow_get(browser: Browser, path: str) -> tuple[http.client.HTTPConnection, http.client.HTTPResponse]:
    connection = http.client.HTTPConnection("127.0.0.1", browser.port, timeout=30)
    connection.request("GET", path, headers={"Cookie": browser.cookie})
    return connection, connection.getresponse()


@pytest.mark.parametrize("way", ["download", "media"])
def test_a_download_or_a_playing_video_is_never_interrupted(veil: Application, browser: Browser, way: str) -> None:  # fmt: skip
    size = 24 << 20  # More than the buffers of the system hold, so Veil still has to send most of it.
    item = put(browser, "film.mp4", b"x" * size, 4 << 20)
    connection, answer = slow_get(browser, f"/api/addons/drop/{way}/{item}")
    with closing(connection):
        read = len(answer.read(100_000))
        stand = veil.addons.stands["drop"]
        let_time_pass(stand, 100_000)
        veil.lifecycle.rest(everything=True)
        assert browser.post("/api/computer/rest", {"addon": "drop"}).status in {200, 409}
        assert stand.state == WARM and stand.rest_time(600.0) is None
        while piece := answer.read(1 << 20):
            read += len(piece)
        assert read == size
    wait_for(lambda: stand._users == 0)
    assert stand.rest()


def test_an_upload_that_makes_a_pause_goes_on(veil: Application, browser: Browser) -> None:
    """A phone in a pocket may send the next part much later."""
    stand = veil.addons.stands["drop"]
    file_id = str(begin(browser, "a.txt", 6).json["id"])
    for start, data in ((0, b"abc"), (3, b"def")):
        let_time_pass(stand, 100_000)
        veil.lifecycle.rest(everything=True)
        assert part(browser, file_id, start, data).status == 200
    assert browser.post("/api/addons/drop/finish", {"id": file_id}).status == 200


@pytest.mark.parametrize("name", [about.id for about in ADDONS if about.own_times])
def test_what_was_due_while_veil_was_off_still_happens(
    folders: Folders, web: FakeWeb, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    rung: list[str] = []
    for about in ADDONS:
        if about.own_times:
            monkeypatch.setattr(about.load(), "time_has_come", lambda self: rung.append(self.id))
    app = Application(folders, outbound=web.client(), announce=lambda code: None)
    app.addons.alarms.set(name, time.time() + 3600)
    app.close()
    database = Database(folders.data / "veil.db")
    database.write("UPDATE stands SET at = ? WHERE addon = ?", time.time() - 5000, name)
    database.close()
    app = Application(folders, outbound=web.client(), announce=lambda code: None)
    app.start()
    try:
        wait_for(lambda: name in rung)
    finally:
        app.close()


# --- Favourite tools ---


def test_favourite_tools_get_ready_only_if_somebody_wants_that(fresh: tuple[Application, Browser], monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    app, browser = fresh
    browser.login()
    now = [time.time()]
    monkeypatch.setattr(app.own.statistics, "_clock", lambda: now[0])
    for name, times in (("math", 5), ("text", 4), ("cards", 3), ("kana", 2)):
        for _ in range(times):
            now[0] += 3600
            browser.post("/api/navigation/opened", {"addon": name})
    before = awake(app)
    assert browser.get("/api/addons?start=1").json["ready"] == [] and awake(app) == before
    chosen = browser.post("/api/addons/preload", {"enabled": True}).json["favourites"]
    assert chosen == ["Math", "Text", "Cards"]
    assert browser.get("/api/addons").json["ready"] == [] and awake(app) == before, "only when Veil is opened"
    assert browser.get("/api/addons?start=1").json["ready"] == ["math", "text", "cards"]
    wait_for(lambda: awake(app) - before == {"math", "text", "cards"})
    assert app.lifecycle.rest(everything=True) >= 3, "they rest like all others"
    browser.post("/api/addons/switch", {"addon": "math", "enabled": False})
    assert browser.get("/api/addons?start=1").json["ready"] == ["text", "cards", "kana"]
    assert browser.post("/api/addons/preload", {"enabled": "yes"}).status == 400


def test_everybody_chooses_favourites_for_themselves(veil: Application, browser: Browser, anna: Person) -> None:  # fmt: skip
    browser.post("/api/addons/preload", {"enabled": True})
    assert browser.get("/api/addons").json["preload"] and not anna.browser.get("/api/addons").json["preload"]
