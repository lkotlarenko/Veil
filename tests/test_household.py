# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Profiles: who can log in, what the owner decides, and what happens to the data of somebody who leaves."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from tests.files import picture
from tests.helpers import PASSWORD, Browser, FakeWeb, finish, wait_for
from tests.household import Person, folder_id, invite, open_folders
from veil.addons.gallery.addon import GalleryAddon
from veil.app import Application
from veil.core.database import Database, DatabaseError, fit
from veil.core.errors import Problem
from veil.core.folders import Folders
from veil.core.household import people
from veil.core.household.host import NAME, STEPS
from veil.core.household.keys import forget_all_keys
from veil.core.job import Job, JobHandler
from veil.core.jobs import JobEngine, Lanes
from veil.security.secrets import FileKeeper
from veil.space import steps


@pytest.fixture
def anna(veil: Application, browser: Browser) -> Person:
    return invite(veil, browser, "Anna")


@pytest.fixture
def ben(veil: Application, browser: Browser, anna: Person) -> Person:
    return invite(veil, browser, "Ben", "green")


def test_alone_nothing_is_different(veil: Application, browser: Browser) -> None:
    said = Browser(browser.port).get("/api/session").json
    assert said["profiles"] == [] and said["profile"] is None
    assert [profile["owner"] for profile in browser.get("/api/users").json["profiles"]] == [True]
    assert browser.get("/api/session").json["profile"]["owner"] is True
    assert len(veil.household.open_spaces) == 1


def test_nobody_looks_like_somebody_else(browser: Browser, anna: Person) -> None:
    for name in ("Anna", " anna ", "ANNA"):
        reply = browser.post("/api/users/create", {"name": name, "colour": "pink"})
        assert reply.status == 400 and "already" in reply.json["error"], name
        assert browser.post("/api/me", {"name": name, "colour": "blue"}).status == 400
    assert anna.browser.post("/api/me", {"name": "anna", "colour": "pink"}).status == 200, "the own name"


def test_a_member_chooses_an_own_password(veil: Application, browser: Browser) -> None:
    made = browser.post("/api/users/create", {"name": " Anna  Maria ", "colour": "pink"}).json
    code, profile = made["invitation"]["code"], made["invitation"]["profile"]
    assert profile["name"] == "Anna Maria" and len(code) == 11
    stranger = Browser(browser.port)
    listed = stranger.get("/api/session").json["profiles"]
    assert [(item["name"], item["waiting"]) for item in listed] == [("Owner", False), ("Anna Maria", True)]
    # Before that there is no way in, not even with an empty password.
    for password in ("", code, PASSWORD):
        assert stranger.post("/api/login", {"profile": profile["id"], "password": password}).status in {401, 429}  # fmt: skip
    veil.limiter = type(veil.limiter)()
    assert stranger.post("/api/join", {"profile": profile["id"], "code": code, "password": "short"}).status == 400  # fmt: skip
    joined = stranger.post("/api/join", {"profile": profile["id"], "code": code.lower().replace("-", " "), "password": "a password of my own"})  # fmt: skip
    assert joined.status == 200
    assert stranger.get("/api/session").json["profile"] == profile
    assert Browser(browser.port).post("/api/join", {"profile": profile["id"], "code": code, "password": "of somebody else"}).status == 401  # fmt: skip
    assert Browser(browser.port).post("/api/login", {"profile": profile["id"], "password": "a password of my own"}).status == 200  # fmt: skip
    everything = b"".join(path.read_bytes() for path in veil.folders.household.rglob("*") if path.is_file())
    assert b"a password of my own" not in everything and code.replace("-", "").encode() not in everything


def test_passwords_do_not_fit_other_profiles(browser: Browser, anna: Person, ben: Person) -> None:
    for profile, password in ((anna.id, ben.password), (anna.id, PASSWORD), ("", anna.password), ("nobody", PASSWORD)):  # fmt: skip
        reply = Browser(browser.port).post("/api/login", {"profile": profile, "password": password})
        assert (reply.status, reply.json["error"]) == (401, "Wrong password.")


def test_an_invitation_ends(veil: Application, browser: Browser, monkeypatch: pytest.MonkeyPatch) -> None:
    now = [1000.0]
    store = people.People(veil.host_database, clock=lambda: now[0])
    profile = store.create("Anna", "blue")
    code = store.invite(profile.id)
    now[0] += people.INVITED + 1
    assert not store.accept(profile.id, code, "a password of my own")
    code = store.invite(profile.id)
    wrong = "A" * 10 if code[0] != "A" else "B" * 10
    assert not any(store.accept(profile.id, wrong, "a password of my own") for _ in range(people.MAX_WRONG))
    assert not store.accept(profile.id, code, "a password of my own"), "too many wrong guesses"
    old, new = store.invite(profile.id), store.invite(profile.id)
    assert not store.accept(profile.id, old, "a password of my own")
    assert store.accept(profile.id, new, "a password of my own")
    assert not store.accept(profile.id, new, "of somebody else") and not store.accept("nobody", new, "x" * 9)


def test_a_new_code_ends_the_old_password_and_all_devices(browser: Browser, anna: Person, ben: Person) -> None:  # fmt: skip
    phone = anna.login()
    reply = browser.post("/api/users/invite", {"id": anna.id}).json
    assert anna.browser.get("/api/addons").status == phone.get("/api/addons").status == 401
    assert ben.browser.get("/api/addons").status == browser.get("/api/addons").status == 200
    assert Browser(browser.port).post("/api/login", {"profile": anna.id, "password": anna.password}).status == 401  # fmt: skip
    joined = phone.post("/api/join", {"profile": anna.id, "code": reply["invitation"]["code"], "password": "something new"})  # fmt: skip
    assert joined.status == 200


def test_guesses_are_counted_for_each_profile(browser: Browser, anna: Person) -> None:
    """Somebody who can log in as Anna gets no more guesses at the password of the owner by doing so in between."""
    limit = anna.app.limiter
    guesses = 0
    for _ in range(30):
        guesses += limit.begin("192.168.1.50", "") == 0
        if limit.begin("192.168.1.50", anna.id) == 0:
            limit.succeed("192.168.1.50", anna.id)
    assert guesses == limit.FREE_PER_ADDRESS


def test_switching_off_keeps_the_data(browser: Browser, anna: Person) -> None:
    anna.browser.post("/api/home", {"greeting": False})
    space = anna.space
    phone = anna.login()
    browser.post("/api/users/switch", {"id": anna.id, "active": False})
    assert anna.browser.get("/api/addons").status == phone.get("/api/addons").status == 401
    refused = Browser(browser.port).post("/api/login", {"profile": anna.id, "password": anna.password})
    assert (refused.status, refused.json["code"]) == (403, "switched_off")
    assert anna.app.household.find(anna.id) is None
    with pytest.raises(sqlite3.ProgrammingError):
        space.database.read("SELECT 1")
    assert Browser(browser.port).get("/api/session").json["profiles"] == [], "only the owner is left"
    browser.post("/api/users/switch", {"id": anna.id, "active": True})
    assert anna.login().get("/api/addons").status == 200
    assert anna.browser.get("/api/addons").status == 401, "an old session never comes back"


def test_deleting_removes_everything_but_the_folders_of_the_computer(
    browser: Browser, anna: Person, ben: Person, gallery: GalleryAddon, tmp_path: Path
) -> None:
    media = tmp_path / "media"
    (media / "a.png").write_bytes(picture(1))
    open_folders(browser, anna, {media: True})
    space, folders = anna.space, anna.app.folders.of_member(anna.id)
    space.secrets.set("tool/x/key", "hidden")
    started = []

    def slow(job: Job, params: dict[str, Any]) -> dict[str, Any]:
        started.append(job)
        while True:
            job.check()

    space.jobs.register("test", {"slow": JobHandler(run=slow)})
    job = space.jobs.submit("test", "slow", {}, title="Slow")
    wait_for(lambda: started)
    assert folders.data.is_dir() and folders.cache.is_dir()
    assert browser.post("/api/users/delete", {"id": anna.id}).status == 200
    assert started[0].stopping and job.id not in space.jobs._running
    assert not folders.data.exists() and not folders.cache.exists()
    assert (media / "a.png").is_file()
    assert anna.browser.get("/api/addons").status == 401 and ben.browser.get("/api/addons").status == 200
    assert browser.post("/api/users/delete", {"id": anna.id}).status == 404
    for table in ("profiles", "invitations", "grants"):
        rows = anna.app.host_database.read(f"SELECT * FROM {table}")  # noqa: S608 - fixed names
        assert anna.id not in str([tuple(row) for row in rows])


def test_the_owner_cannot_lock_themselves_out(veil: Application, browser: Browser) -> None:
    own = veil.own.profile.id
    for path, more in (("invite", {}), ("switch", {"active": False}), ("delete", {}), ("folders", {"folders": []})):  # fmt: skip
        assert browser.post(f"/api/users/{path}", {"id": own, **more}).status == 409, path
    assert browser.get("/api/addons").status == 200
    assert browser.post("/api/users/change", {"id": own, "name": "Elly", "colour": "red"}).status == 200
    assert browser.get("/api/session").json["profile"]["name"] == "Elly"


def test_names_are_clear(browser: Browser, anna: Person) -> None:
    for name in ("", "  ", "ANNA", "ａnna", "x" * 41, "a\u0000b", "a\u202eb", 5, None):
        assert browser.post("/api/users/create", {"name": name, "colour": "blue"}).status == 400, name
    assert browser.post("/api/users/create", {"name": "Eve", "colour": "url(x)"}).status == 400
    for number in range(people.MAX_PEOPLE - 2):
        assert browser.post("/api/users/create", {"name": f"P{number}", "colour": "gray"}).status == 200
    assert "up to" in browser.post("/api/users/create", {"name": "One more", "colour": "gray"}).json["error"]  # fmt: skip


# --- Folders ---


def pictures(person: Person) -> list[str]:
    reply = person.browser.post("/api/addons/gallery/scan")
    if reply.status == 200:
        finish(person.space.jobs, reply.json["job"]["id"])
    said = person.browser.post("/api/addons/gallery/browse", {}).json
    items = person.browser.get(f"/api/addons/gallery/items?list={said['list']}").json["items"]
    return sorted(item["name"] for item in items)


def test_members_see_only_folders_that_are_open_for_them(
    browser: Browser, anna: Person, ben: Person, gallery: GalleryAddon, tmp_path: Path
) -> None:
    trip, secret = tmp_path / "trip", tmp_path / "secret"
    for folder in (trip, secret):
        folder.mkdir()
        (folder / f"{folder.name}.png").write_bytes(picture(1))
    gallery.context.settings.set("folders", [str(trip), str(secret)])
    assert pictures(anna) == pictures(ben) == []
    open_folders(browser, anna, {trip: False})
    assert pictures(anna) == ["trip.png"] and pictures(ben) == []
    assert anna.gallery.context.folders_to_fill("folders") == []
    open_folders(browser, anna, {secret: True})
    assert pictures(anna) == ["secret.png"], "the other one is closed again"
    # What the owner does not use any more is closed for everybody, and comes back only together with it.
    reply = browser.post("/api/settings", {"addon": "gallery", "values": {"folders": []}})
    assert reply.status == 200 and pictures(anna) == []


def test_only_the_folders_of_the_owner_can_be_opened(
    veil: Application, browser: Browser, anna: Person, gallery: GalleryAddon, tmp_path: Path
) -> None:
    (tmp_path / "other").mkdir()
    other = veil.picker.describe(tmp_path / "other")["id"]
    media = folder_id(browser, anna, tmp_path / "media")
    for given in (
        [{"addon": "gallery", "folder": other, "change": False}],
        [{"addon": "fetch", "folder": media, "change": False}],
        [{"addon": "gallery", "folder": str(tmp_path / "media"), "change": False}],
        [{"addon": "gallery", "folder": media, "change": "yes"}],
        [{"addon": "gallery", "folder": media}],
        [{"addon": [], "folder": {}, "change": True}],
        ["x"], "x", None,
    ):  # fmt: skip
        assert browser.post("/api/users/folders", {"id": anna.id, "folders": given}).status in {400, 409}
    assert veil.household.grants(anna.id) == []


def test_a_member_cannot_choose_folders(anna: Person, tmp_path: Path) -> None:
    assert anna.browser.post("/api/folders", {}).status == 403
    reply = anna.browser.post("/api/settings", {"addon": "gallery", "values": {"folders": []}})
    assert reply.status == 403
    # Not even if somebody writes it into the database of the member, such as with a backup.
    anna.space.database.write("INSERT INTO settings VALUES ('gallery', 'folders', ?)", f'["{tmp_path}"]')
    assert anna.gallery.context.folders("folders") == [] and anna.space.addons.shared.all() == []


# --- Between the computer and the people ---


def test_an_old_database_becomes_the_one_of_the_owner(folders: Folders, web: FakeWeb) -> None:
    """What 1.5.0 kept in one database is in two after the first start. Going back and forward again loses nothing."""

    def start() -> Application:
        return Application(folders, outbound=web.client(), announce=lambda code: None)

    app = start()
    app.settings.set("network", True)
    app.host_secrets.set("tls/authority", "a private key")
    app.host_secrets.set("service/one/password", "of the service")
    app.host_database.write("INSERT INTO services VALUES ('one', 'webdav', 'Box', '{\"url\": \"a\"}', 5)")
    installation = app.services.installation
    app.secrets.set("tool/booru/key", "of the owner")
    app.close()
    # Put everything where 1.5.0 had it.
    one, two = Database(folders.data / "veil.db"), Database(folders.household / NAME)
    one.write("ATTACH DATABASE ? AS host", str(folders.household / NAME))
    for table in ("settings", "secrets", "services", "installation"):
        one.write(f"INSERT INTO main.{table} SELECT * FROM host.{table}")  # noqa: S608 - fixed names
    one.write("DETACH DATABASE host")
    one.close()
    two.close()
    (folders.household / NAME).unlink()
    app = start()
    try:
        assert app.settings.get("network") is True and app.services.installation == installation
        assert app.host_secrets.get("tls/authority") == "a private key"
        assert app.host_secrets.get("service/one/password") == "of the service"
        assert app.secrets.get("tool/booru/key") == "of the owner"
        for table in ("services", "installation"):
            assert app.database.read(f"SELECT * FROM {table}") == []  # noqa: S608 - fixed names
        assert app.secrets.names() == ["tool/booru/key"]
        assert [profile.role for profile in app.household.people.all()] == ["owner"]
        # A restored database that says something else about a service does not get its password.
        app.database.write("INSERT INTO services VALUES ('one', 'webdav', 'Box', '{\"url\": \"evil\"}', 5)")
    finally:
        app.close()
    app = start()
    try:
        assert app.host_secrets.get("service/one/password") is None
    finally:
        app.close()


def test_after_a_failed_update_every_database_goes_back(tmp_path: Path) -> None:
    path = tmp_path / "server.db"
    one = {"a": [("CREATE TABLE t (x)",)]}
    two = {"a": [*one["a"], ("ALTER TABLE t ADD COLUMN y",)]}
    database = Database(path)
    database.migrate(one)
    database.write("INSERT INTO t VALUES (1)")
    database.migrate(two)
    database.write("INSERT INTO t VALUES (2, 2)")
    database.close()
    assert not fit(path, two) and fit(path, one) and not fit(path, one)
    database = Database(path)
    database.migrate(one)
    assert [tuple(row) for row in database.read("SELECT * FROM t")] == [(1,)]
    database.migrate(two)
    database.close()
    for copy in (tmp_path / "backups").iterdir():
        copy.unlink()
    with pytest.raises(DatabaseError, match="newer version"):
        fit(path, one)
    assert not fit(tmp_path / "nothing.db", one)


def test_the_way_back_can_skip_several_versions(tmp_path: Path) -> None:
    """After two updates, the newest copy is from the version in between, which the oldest one cannot read either."""
    path, steps_so_far = tmp_path / "server.db", [("CREATE TABLE t (x)",)]
    first = {"a": list(steps_so_far)}
    for number in range(3):
        with closing(Database(path)) as database:
            database.migrate({"a": list(steps_so_far)})
            database.write("INSERT INTO t (x) VALUES (?)", number)
        steps_so_far.append((f"ALTER TABLE t ADD COLUMN y{number}",))
    assert fit(path, first)
    with closing(Database(path)) as database:
        database.migrate(first)
        assert [tuple(row) for row in database.read("SELECT * FROM t")] == [(0,)]


def test_the_computer_and_the_owner_agree_on_the_version() -> None:
    assert len(steps(())["household"]) == len(STEPS["household"])


def test_members_come_back_after_a_restart(folders: Folders, web: FakeWeb, serve: Any) -> None:
    def start() -> Application:
        return Application(folders, outbound=web.client(), announce=lambda code: None)

    app = start()
    owner = serve(app)
    app.owner.set(PASSWORD)
    owner.login()
    app.start()
    anna = invite(app, owner, "Anna")
    anna.space.notifications.settings.set("on", True)
    app.server.stop()
    app.close()
    app = start()
    owner = serve(app)
    app.start()
    try:
        assert app.household.find(anna.id) is None, "Nothing goes on there, so nobody opens it."
        anna = Person(anna.id, owner, anna.password, app)
        assert anna.login().get("/api/session").json["profile"]["name"] == "Anna"
        assert anna.space.notifications.on and not app.notifications.on
    finally:
        app.server.stop()
        app.close()


def test_a_damaged_profile_does_not_stop_the_others(folders: Folders, web: FakeWeb, serve: Any) -> None:
    app = Application(folders, outbound=web.client(), announce=lambda code: None)
    owner = serve(app)
    app.owner.set(PASSWORD)
    owner.login()
    anna = invite(app, owner, "Anna")
    try:
        app.household._close(anna.id)
        (folders.of_member(anna.id).data / "veil.db").write_bytes(b"nonsense" * 500)
        app.household._open_all([anna.id])
        refused = owner.post("/api/login", {"profile": anna.id, "password": anna.password})
        assert refused.status == 503 and "owner" in refused.json["error"] and "veil.db" not in refused.json["error"]  # fmt: skip
        assert owner.get("/api/addons").status == 200
        said = owner.get("/api/users").json["profiles"][1]
        assert said["trouble"]
        assert owner.post("/api/users/delete", {"id": anna.id}).status == 200
    finally:
        app.server.stop()
        app.close()


def test_nobody_takes_all_lanes(tmp_path: Path) -> None:
    lanes = Lanes(most=3, left_over=1)

    class Engine(JobEngine):
        def __init__(self) -> None:
            self.woken = 0

        def start_waiting(self) -> None:
            self.woken += 1

    one, two = Engine(), Engine()
    lanes.join(one)
    assert [lanes.take(one) for _ in range(4)] == [True, True, True, False], "alone, everything is free"
    lanes.join(two)
    lanes.give(one)
    assert two.woken == 1 and one.woken == 0
    assert not lanes.take(one), "with others, one lane stays free for them"
    assert lanes.take(two) and not lanes.take(two)
    lanes.leave(two)
    assert lanes.take(one)


def test_unknown_profiles_are_not_there(veil: Application) -> None:
    with pytest.raises(Problem) as caught:
        veil.household.enter("nobody")
    assert caught.value.status == 404


def test_uninstalling_forgets_the_keys_of_everybody(browser: Browser, anna: Person, ben: Person) -> None:
    app, forgotten = anna.app, []

    class Store(FileKeeper):
        def forget(self, vault: str) -> None:
            forgotten.append(vault)

    app.secrets.set("one", "of the owner")
    anna.space.secrets.set("one", "of a member")
    vaults = [space.database.read("SELECT id FROM vault")[0]["id"] for space in (app.own, anna.space)]
    (app.folders.household / "profiles" / "damaged").mkdir()
    (app.folders.household / "profiles" / "damaged" / "veil.db").write_bytes(b"no database" * 500)
    forget_all_keys(app.folders, lambda folder: [Store(folder)])
    assert sorted(forgotten) == sorted(vaults)


def test_a_member_changes_only_the_own_password(browser: Browser, anna: Person, ben: Person) -> None:
    second = anna.login()
    assert second.get("/api/addons").status == 200
    new = "a completely new one"
    assert anna.browser.post("/api/password", {"current": PASSWORD, "password": new}).status == 403
    assert anna.browser.post("/api/password", {"current": anna.password, "password": "short"}).status == 400
    assert second.get("/api/addons").status == 200, "nothing has happened yet"
    changed = anna.browser.post("/api/password", {"current": anna.password, "password": new})
    assert changed.status == 200 and second.get("/api/addons").status == 401
    assert ben.browser.get("/api/addons").status == 200 and browser.get("/api/addons").status == 200
    stranger = Browser(browser.port)
    for profile, password, status in ((anna.id, anna.password, 401), ("", new, 401), (anna.id, new, 200)):
        assert stranger.post("/api/login", {"profile": profile, "password": password}).status == status
