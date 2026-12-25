# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The backup of the owner holds the whole household. The one of a member holds the own profile and nothing else."""

from __future__ import annotations

import json
import zipfile
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from tests.files import picture
from tests.helpers import PASSWORD, Browser, FakeWeb, finish
from tests.household import Person, invite, open_folders
from tests.test_backup import rewrite
from tests.test_me import photo, sent
from veil.addons.gallery.addon import GalleryAddon
from veil.app import Application
from veil.core.backup.archive import Archive
from veil.core.backup.swap import DONE, FAILED, READY
from veil.core.household.people import MAX_GRANTS
from veil.space import Space

PHRASE = "correct horse battery"
API = "/api/backup"


def note(space: Space, title: str) -> None:
    space.addons.addons["notes"].context.database.write(
        "INSERT INTO notes_notes (title, body, folder, tags, pinned, created, changed, version, words)"
        " VALUES (?, '', '', '[]', 0, 1, 1, 1, '')", title,
    )  # fmt: skip


def titles(space: Space) -> list[str]:
    return [row["title"] for row in space.database.read("SELECT title FROM notes_notes ORDER BY id")]


def card(space: Space, name: str, data: bytes) -> Path:
    """A picture of a flashcard, as the addon keeps it."""
    space.database.write("INSERT INTO cards_media VALUES (?, 'a.png', 'a.png', 'image/png', ?, '', 1)", name, len(data))  # fmt: skip
    path = space.folders.files / "cards" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def make(browser: Browser, space: Space, target: Path, phrase: str = PHRASE) -> Path:
    reply = browser.post(f"{API}/make", {"files": ["cards/media"], "encrypted": bool(phrase), "passphrase": phrase})  # fmt: skip
    assert reply.status == 200, reply.json
    job = finish(space.jobs, reply.json["job"]["id"])
    assert job.state == "succeeded", job.error
    target.write_bytes(browser.get(f"/api/jobs/{job.id}/file").body)
    return target


def prepare(browser: Browser, space: Space, path: Path, phrase: str = PHRASE) -> Any:
    data = path.read_bytes()
    headers: dict[str, str | None] = {"Content-Type": "application/octet-stream", "Content-Length": str(len(data))}  # fmt: skip
    assert browser.send("POST", f"{API}/file", data, headers).status == 200
    reply = browser.post(f"{API}/restore", {"passphrase": phrase})
    assert reply.status == 200, reply.json
    return finish(space.jobs, reply.json["job"]["id"])


Again = Callable[[Application], Application]


@pytest.fixture
def again(web: FakeWeb, serve: Any) -> Iterator[Again]:
    """Start Veil again with the same folders, as after a restart, and let it check restored data."""
    started: list[Application] = []

    def start(app: Application) -> Application:
        app.server.stop()
        app.close()
        started.append(Application.open(app.folders, outbound=web.client(), announce=lambda code: None))
        serve(started[-1])
        started[-1].start()
        started[-1].check_restored(lambda: True)
        return started[-1]

    yield start
    for app in started:
        app.server.stop()
        app.close()


@pytest.fixture
def home(veil: Application, browser: Browser, gallery: GalleryAddon, tmp_path: Path) -> tuple[Person, Person]:
    """The owner, Anna, who may look at a folder, and Ben, who is switched off."""
    anna, ben = invite(veil, browser, "Anna"), invite(veil, browser, "Ben", "green")
    open_folders(browser, anna, {tmp_path / "media": False})
    for space, name in ((veil.own, "of the owner"), (anna.space, "of Anna"), (ben.space, "of Ben")):
        note(space, name)
        space.secrets.set("tool/booru/key", f"the key {name}")
        card(space, "a" * 32, picture(len(name)))
    for person, colour in ((browser, "red"), (anna.browser, "blue")):
        assert person.post("/api/me/picture", sent(photo(colour))).status == 200
    browser.post("/api/users/switch", {"id": ben.id, "active": False})
    return anna, ben


def of(app: Application, person: Person) -> Space:
    return app.household.enter(person.id)  # After a usual start, it may still be on its way.


@pytest.mark.parametrize("phrase", [PHRASE, ""], ids=["encrypted", "open"])
def test_everybody_comes_back(
    veil: Application, browser: Browser, home: tuple[Person, Person], tmp_path: Path, again: Again, phrase: str
) -> None:  # fmt: skip
    anna, ben = home
    said = browser.get(f"{API}/contents").json
    assert said["people"] == 2 and next(item for item in said["files"] if item["id"] == "cards/media")["count"] == 3  # fmt: skip
    path = make(browser, veil.own, tmp_path / "one", phrase)
    before = [person.app.folders.of_member(person.id).data for person in home]
    # Afterwards, a lot changes.
    for space in (veil.own, anna.space):
        space.database.write("UPDATE notes_notes SET title = 'changed'")
        (space.folders.files / "cards" / ("a" * 32)).unlink()
        space.secrets.set("tool/booru/key", "changed")
    browser.post("/api/users/change", {"id": anna.id, "name": "Ann", "colour": "red"})
    faces = {name: veil.household.people.picture(name, veil.household.people.get(name).picture) for name in (veil.own.profile.id, anna.id)}  # fmt: skip
    for person in (browser, anna.browser):
        person.post("/api/me/picture", {"picture": ""})
    browser.post("/api/users/delete", {"id": ben.id})
    late = invite(veil, browser, "Late", "gray")
    note(late.space, "of somebody new")
    assert not before[1].exists()

    job = prepare(browser, veil.own, path, phrase)
    assert job.state == "succeeded", job.error
    assert browser.get(API).json["restore"]["about"]["people"] == 2
    assert titles(anna.space) == ["changed"], "nothing happens before the owner says so"
    veil.backups.apply()
    new = again(veil)
    assert new.swap.state == DONE
    profiles = {profile.id: profile for profile in new.household.people.all()}
    assert faces == {name: new.household.people.picture(name, profiles[name].picture) for name in faces} and all(faces.values())  # fmt: skip
    assert {profile.name for profile in profiles.values()} == {"Owner", "Anna", "Ben", "Late"}
    assert not profiles[ben.id].active and profiles[anna.id].active
    assert titles(new.own) == ["of the owner"] and titles(of(new, anna)) == ["of Anna"]
    assert titles(of(new, late)) == ["of somebody new"], "whoever is not in the backup stays as they are"
    assert (of(new, anna).folders.files / "cards" / ("a" * 32)).read_bytes() == picture(len("of Anna"))
    assert of(new, anna).secrets.get("tool/booru/key") == ("the key of Anna" if phrase else None)
    assert [grant.folder for grant in new.household.grants(anna.id)] == [tmp_path / "media"]
    # Anna keeps the password that she has here. Ben was gone, so he needs a code of the owner.
    assert new.household.people.fits(anna.id, anna.password)
    assert not profiles[ben.id].has_password
    new.household.switch(ben.id, True)
    assert titles(of(new, ben)) == ["of Ben"]
    assert of(new, ben).secrets.get("tool/booru/key") == ("the key of Ben" if phrase else None)

    # And back again: everything is as before the restore.
    new.household.switch(ben.id, False)
    new.backups.go_back()
    old = again(new)
    assert {profile.name for profile in old.household.people.all()} == {"Owner", "Ann", "Late"}
    assert titles(old.own) == titles(of(old, anna)) == ["changed"]
    assert of(old, anna).secrets.get("tool/booru/key") == "changed"
    assert not (of(old, anna).folders.files / "cards" / ("a" * 32)).exists()


def test_everybody_or_nobody(
    veil: Application, browser: Browser, home: tuple[Person, Person], tmp_path: Path, again: Again,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """If the data of one member does not work after a restore, all of the data from before comes back."""
    anna, _ = home
    path = make(browser, veil.own, tmp_path / "one")
    for space in (veil.own, anna.space):
        space.database.write("UPDATE notes_notes SET title = 'changed'")
    assert prepare(browser, veil.own, path).state == "succeeded"
    waiting = veil.swap.new / veil.household.copies.place(anna.id) / "veil.db"
    waiting.write_bytes(b"nonsense" * 1000)
    veil.backups.apply()
    tried = again(veil)
    assert tried.restarting and titles(tried.own) == ["of the owner"]
    new = again(tried)
    assert new.swap.state == FAILED
    assert titles(new.own) == titles(of(new, anna)) == ["changed"]


def test_a_member_only_has_the_own_profile(
    veil: Application, browser: Browser, home: tuple[Person, Person], tmp_path: Path
) -> None:
    anna, _ = home
    said = anna.browser.get(f"{API}/contents").json
    assert said["people"] == 0 and next(item for item in said["files"] if item["id"] == "cards/media")["count"] == 1  # fmt: skip
    path = make(anna.browser, anna.space, tmp_path / "hers")
    with Archive(path, PHRASE) as found:
        assert found.about.member and not found.about.people and found.household() is None
        assert found.secrets() == {"tool/booru/key": "the key of Anna"}
    anna.space.database.write("UPDATE notes_notes SET title = 'changed'")
    assert prepare(anna.browser, anna.space, path).state == "succeeded"
    assert anna.browser.get(API).json["restore"]["state"] == READY
    assert browser.get(API).json["restore"]["state"] == ""
    # Only the own space starts again. Nobody is logged out, and nobody else notices.
    own = veil.own
    assert anna.browser.post(f"{API}/apply").json["restarts"] is False
    assert titles(anna.space) == ["of Anna"] and veil.own is own and not veil.restarting
    assert anna.browser.get(API).json["restore"]["state"] == DONE
    assert browser.get("/api/addons").status == 200
    assert anna.browser.post(f"{API}/back").status == 200
    assert titles(anna.space) == ["changed"]


def test_the_backup_of_the_owner_gives_a_member_nothing_of_the_others(
    veil: Application, browser: Browser, home: tuple[Person, Person], tmp_path: Path
) -> None:
    """Somebody who got the file, and even its passphrase, gets the notes in it, but no service and no profile."""
    anna, _ = home
    veil.host_database.write("INSERT INTO services VALUES ('one', 'webdav', 'Box', '{}', 5)")
    veil.host_secrets.set("service/one/password", "of the service")
    path = make(browser, veil.own, tmp_path / "all")
    assert prepare(anna.browser, anna.space, path).state == "succeeded"
    anna.browser.post(f"{API}/apply")
    assert titles(anna.space) == ["of the owner"]
    assert anna.space.database.read("SELECT * FROM services") == []
    assert not any(name.startswith("service/") for name in anna.space.secrets.names())
    everything = [path.read_bytes() for path in anna.space.folders.data.rglob("*") if path.is_file()]
    assert not any(b"of Ben" in data or b"of the service" in data for data in everything)
    assert anna.browser.get("/api/services").status == 403


def test_the_backup_of_a_member_says_nothing_about_the_computer(
    veil: Application, browser: Browser, home: tuple[Person, Person], tmp_path: Path, again: Again
) -> None:
    anna, _ = home
    veil.host_database.write("INSERT INTO services VALUES ('one', 'webdav', 'Box', '{}', 5)")
    anna.space.database.write("INSERT INTO services VALUES ('evil', 'webdav', 'Evil', '{}', 5)")
    anna.space.database.write("INSERT INTO settings VALUES ('community', 'allowed', 'true')")
    path = make(anna.browser, anna.space, tmp_path / "hers")
    assert prepare(browser, veil.own, path).state == "succeeded"
    veil.backups.apply()
    new = again(veil)
    assert titles(new.own) == ["of Anna"] and not new.community.allowed
    assert [row["id"] for row in new.host_database.read("SELECT id FROM services")] == ["one"]
    assert len(new.household.people.all()) == 3


@pytest.mark.parametrize(
    "fault",
    [
        "id",
        "owner",
        "name",
        "stranger",
        "too many",
        "folders",
        "very many folders",
        "colour",
        "twice",
        "nothing",
        "escape",
    ],
)
def test_lies_about_people_are_refused(
    veil: Application, browser: Browser, home: tuple[Person, Person], tmp_path: Path, fault: str
) -> None:  # fmt: skip
    anna, _ = home
    path = make(browser, veil.own, tmp_path / "one", "")

    def change(files: dict[str, bytes]) -> None:
        said = json.loads(files["household.json"])
        first = said["people"][0]
        if fault == "id":
            said["people"].append(
                {**first, "name": "Eve", "id": "../../../outside"}
            )  # Somebody without any data yet.
        elif fault == "owner":
            first["id"] = veil.own.profile.id
            files[f"people/{first['id']}/veil.db"] = files["veil.db"]
        elif fault == "name":
            first["name"] = "x\n" * 500
        elif fault == "stranger":
            files[f"people/{'f' * 32}/veil.db"] = files["veil.db"]
        elif fault == "too many":
            said["people"] = [{**first, "id": f"{number:032}"} for number in range(100)]
        elif fault == "folders":
            first["folders"] = [["gallery", 5, True]]
        elif fault == "very many folders":
            first["folders"] = [["gallery", f"/{number}", True] for number in range(MAX_GRANTS + 1)]
        elif fault == "colour":
            first["colour"] = "url(https://evil.example)"
        elif fault == "twice":
            said["people"].append(first)
        elif fault == "nothing":
            said = []
        elif fault == "escape":
            files[f"people/{anna.id}/files/cards/media/../../../../x"] = b"x"
        files["household.json"] = json.dumps(said).encode()

    job = prepare(browser, veil.own, rewrite(path, tmp_path / "evil", change), "")
    assert job.state == "failed" and "Nothing was changed" in job.error
    assert not veil.swap.folder.exists() and titles(anna.space) == ["of Anna"]


def test_a_backup_never_opens_folders_that_the_owner_does_not_share(
    veil: Application, browser: Browser, home: tuple[Person, Person], tmp_path: Path, again: Again
) -> None:
    anna, _ = home

    def change(files: dict[str, bytes]) -> None:
        said = json.loads(files["household.json"])
        said["people"][0]["folders"] = [["gallery", str(tmp_path), True], ["notes", "/", True]]
        files["household.json"] = json.dumps(said).encode()

    path = rewrite(make(browser, veil.own, tmp_path / "one", ""), tmp_path / "evil", change)
    assert prepare(browser, veil.own, path, "").state == "succeeded"
    veil.backups.apply()
    new = again(veil)
    assert new.household.grants(anna.id) == []
    assert of(new, anna).addons.addons["gallery"].context.folders("folders") == []


def test_somebody_who_is_deleted_never_comes_back(
    veil: Application, browser: Browser, home: tuple[Person, Person], tmp_path: Path, again: Again
) -> None:
    """After a restore, the data from before waits for two weeks. Deleting a profile deletes it there, too."""
    anna, _ = home
    assert prepare(browser, veil.own, make(browser, veil.own, tmp_path / "one")).state == "succeeded"
    veil.backups.apply()
    new = again(veil)
    old = new.swap.old / new.household.copies.place(anna.id)
    assert old.is_dir()
    new.household.delete(anna.id)
    assert not old.exists()
    for path in new.folders.data.rglob("*"):
        if path.is_file():
            assert b"of Anna" not in path.read_bytes() and anna.id.encode() not in path.read_bytes(), path
    new.backups.go_back()
    last = again(new)
    assert last.swap.state != FAILED
    assert {profile.name for profile in last.household.people.all()} == {"Owner", "Ben"}


def test_a_waiting_backup_survives_the_deletion_of_a_profile(
    veil: Application, browser: Browser, home: tuple[Person, Person], tmp_path: Path, again: Again
) -> None:
    anna, _ = home
    assert prepare(browser, veil.own, make(browser, veil.own, tmp_path / "one")).state == "succeeded"
    browser.post("/api/users/delete", {"id": anna.id})
    veil.own.database.write("UPDATE notes_notes SET title = 'changed'")
    veil.backups.apply()
    new = again(veil)
    assert titles(new.own) == ["of the owner"]
    assert {profile.name for profile in new.household.people.all()} == {"Owner", "Ben"}


def test_no_password_is_in_a_backup(
    veil: Application, browser: Browser, home: tuple[Person, Person], tmp_path: Path
) -> None:
    code = browser.post("/api/users/invite", {"id": home[1].id}).json["invitation"]["code"]
    path = make(browser, veil.own, tmp_path / "one", "")
    with zipfile.ZipFile(path) as found:
        inside = {name: found.read(name) for name in found.namelist()}
    hashes = [row["password"] for row in veil.host_database.read("SELECT password FROM profiles") if row["password"]]  # fmt: skip
    assert hashes
    salt = json.loads(hashes[0])["salt"]
    for name, data in inside.items():
        assert salt.encode() not in data and code[:5].encode() not in data, name
        assert not name.endswith("secrets.json") and PASSWORD.encode() not in data
