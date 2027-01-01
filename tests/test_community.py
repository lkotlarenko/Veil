# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Installing, updating, blocking and removing addons by other people, and everything that may go wrong."""

from __future__ import annotations

import hashlib
import io
import json
import shutil
import time
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import pytest

from tests.community import INDEX, SITE, Repository, allow, ask, entry, install, manifest, package
from tests.helpers import Answer, Browser, FakeWeb, Seen, finish, wait_for
from tests.household import invite
from tests.languages import spanish
from veil.app import Application
from veil.core.community import guest, sources
from veil.core.community.guests import DAMAGED
from veil.core.community.library import CRASHING
from veil.core.community.sources import CATALOG, candidates, find_index, read_index
from veil.core.errors import Problem
from veil.core.folders import Folders


@pytest.fixture
def shop(web: FakeWeb, veil: Application) -> Repository:
    """A repository with one addon. Addons by others are allowed."""
    allow(veil)
    repository = Repository(web)
    repository.offer(manifest())
    return repository


def installed(veil: Application) -> dict[str, dict[str, Any]]:
    return {item["id"]: item for item in veil.community.public()["installed"]}


def folders_of(veil: Application) -> list[str]:
    folder = veil.folders.addons
    return sorted(path.name for path in folder.iterdir()) if folder.is_dir() else []


# --- Finding ---


@pytest.mark.parametrize(
    ("address", "first"),
    [
        ("https://github.com/some-body/addons", "https://raw.githubusercontent.com/some-body/addons/HEAD/addons.json"),
        ("github.com/some-body/addons.git/", "https://raw.githubusercontent.com/some-body/addons/HEAD/addons.json"),
        ("https://github.com/a/b/tree/main/sub/folder", "https://raw.githubusercontent.com/a/b/main/sub/folder/addons.json"),
        ("https://addons.example", "https://addons.example/addons.json"),
        ("https://addons.example/list/", "https://addons.example/list/addons.json"),
        ("https://addons.example/my.json#x", "https://addons.example/my.json"),
    ],
)  # fmt: skip
def test_people_only_need_the_address_of_the_repository(address: str, first: str) -> None:
    assert candidates(address)[0] == first


@pytest.mark.parametrize(
    "address",
    ["", "http://addons.example", "file:///etc/passwd", "https://", "https://addons.example:8080/", "https://user:pw@addons.example/",
     "https://github.com/", "https://github.com/a", "https://github.com/a/b/issues/5", "https://github.com/a/b/tree/main/../../x",
     "javascript:alert(1)", "https://addons.example/" + "x" * 500, "\\\\server\\share"],
)  # fmt: skip
def test_other_addresses_are_refused(address: str) -> None:
    with pytest.raises(Problem):
        candidates(address)


def test_the_list_of_a_single_addon_is_its_description(web: FakeWeb) -> None:
    data = package(manifest())
    about = {**manifest(), "package": "hello.veiladdon", "sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}  # fmt: skip
    web.pages[f"{SITE}/veil-addon.json"] = Answer(body=json.dumps(about).encode())
    index = find_index(web.client(), f"https://{SITE}", [])
    assert [offer.package for offer in index.offers] == [f"https://{SITE}/hello.veiladdon"]
    with pytest.raises(Problem, match="no addons"):
        find_index(web.client(), "https://nothing.example", [])


def test_one_wrong_entry_does_not_hide_the_others(shop: Repository, veil: Application) -> None:
    mistakes: list[dict[str, Any]] = [
        {"sha256": "abc"}, {"size": 0}, {"size": 10**9}, {"size": True}, {"package": ""}, {"package": 5}, {"author": ""},
        {"extra": 1}, {"sdk_version": 9},
    ]  # fmt: skip
    for number, wrong in enumerate(mistakes):
        shop.entries[f"wrong{number}"] = {**shop.entries["hello"], "id": f"wrong-{number}", **wrong}
    shop.entries["text"] = "no addon"  # type: ignore[assignment]
    shop.entries["twice"] = shop.entries["hello"]
    shop.publish()
    veil.community.add_repository(INDEX)
    found = veil.community.offers()
    assert [offer["id"] for offer in found["offers"]] == ["x-hello"]
    assert len(found["problems"]) == 10 and "Example addons: " in found["problems"][0]


@pytest.mark.parametrize("data", [b"", b"[]", b"5", b"{}", b'{"veil_addons": 2, "addons": []}', b'{"veil_addons": 1}', b"<html>", b"[" * 100_000])  # fmt: skip
def test_damaged_lists_are_explained(data: bytes) -> None:
    with pytest.raises(Problem):
        read_index(data, INDEX, [])


def test_lists_have_limits(web: FakeWeb, shop: Repository) -> None:
    many = [{**shop.entries["hello"], "id": f"addon-{number}"} for number in range(sources.MAX_OFFERS + 5)]
    data = json.dumps({"veil_addons": 1, "addons": many}).encode()
    assert len(read_index(data, INDEX, []).offers) == sources.MAX_OFFERS
    web.pages[f"{SITE}/addons.json"] = Answer(body=b" " * (sources.MAX_INDEX + 1))
    with pytest.raises(Problem):
        find_index(web.client(), INDEX, [])


@pytest.mark.parametrize(
    "changes",
    [
        {"id": "gallery"}, {"id": "gal1ery"}, {"id": "ga-llery"}, {"id": "x-hello"}, {"id": "a" * 29}, {"name": "Gallery"},
        {"name": "GALLERY"}, {"name": "G\u00e1llery"}, {"name": "Gal\uff4cery"}, {"name": "Gallery."}, {"name": "Settings"}, {"name": "Veil"},
        {"name": "V\u0435il Helper"},  # A Cyrillic letter.
        {"id": "booru"}, {"name": "Boards"},
    ],
)  # fmt: skip
def test_nobody_can_pretend_to_be_a_part_of_veil(
    shop: Repository, veil: Application, changes: dict[str, Any]
) -> None:
    shop.entries.clear()
    shop.offer(manifest(**changes))
    veil.community.add_repository(INDEX)
    assert veil.community.offers()["offers"] == []


def test_the_translated_names_of_veil_belong_to_veil(
    shop: Repository, veil: Application, tmp_path: Path
) -> None:
    gallery = {"locales": {"program": {"Gallery": "Galería"}}}
    with spanish(tmp_path / "veil", {}, gallery=gallery["locales"]):
        shop.entries.clear()
        shop.offer(manifest(name="Galeria"))
        veil.community.add_repository(INDEX)
        assert veil.community.offers()["offers"] == []


def test_private_addresses_are_never_asked(web: FakeWeb, veil: Application, shop: Repository) -> None:
    web.addresses["inside.example"] = [["192.168.1.1"]]
    web.pages["inside.example/addons.json"] = Answer(body=b"{}")
    web.pages["far.example/addons.json"] = Answer(302, {"Location": "https://inside.example/addons.json"})
    for address in ("https://inside.example", "https://127.0.0.1/", "https://[::1]/", "https://far.example/"):
        with pytest.raises(Problem):
            veil.community.add_repository(address)
    assert not [seen for seen in web.requests if seen.host == "inside.example"]


def test_nothing_is_asked_without_a_click(folders: Folders, web: FakeWeb, veil: Application, shop: Repository) -> None:  # fmt: skip
    install(veil)
    veil.close()
    web.requests.clear()
    again = Application(folders, outbound=web.client(), announce=lambda code: None)
    again.start()
    try:
        assert "x-hello" in again.addons.addons and again.community.public()["allowed"]
        assert web.requests == []
    finally:
        again.close()


# --- The owner decides ---


def test_it_is_off_until_the_owner_allows_it(browser: Browser, web: FakeWeb, veil: Application) -> None:
    Repository(web).offer(manifest())
    assert browser.get("/api/community").json["allowed"] is False
    for path, data in (("repositories", {"address": INDEX}), ("offers", {}), ("install", {"repository": INDEX, "addon": "x-hello", "sha256": ""})):  # fmt: skip
        assert browser.post(f"/api/community/{path}", data).status == 403
    assert web.requests == []
    assert browser.post("/api/community/allow", {"allowed": "yes"}).status == 400


def test_installing_and_using(browser: Browser, shop: Repository, veil: Application) -> None:
    assert browser.post("/api/community/repositories", {"address": f"https://{SITE}"}).json["added"] == INDEX
    (offer,) = browser.post("/api/community/offers").json["offers"]
    assert offer["state"] == "new" and offer["author"] == "Somebody" and offer["wants"] == [] and offer["address"] == f"https://{SITE}"  # fmt: skip
    question = {"repository": INDEX, "addon": offer["id"], "sha256": offer["sha256"]}
    job = finish(veil.jobs, browser.post("/api/community/install", question).json["job"]["id"])
    assert job.state == "succeeded" and job.result == {"addon": "x-hello", "name": "Hello"}
    addon = next(item for item in browser.get("/api/addons").json["addons"] if item["id"] == "x-hello")
    assert addon["frame"]["author"] == "Somebody" and addon["has_page"] and not addon["frame"]["has_style"]
    assert browser.post("/api/community/offers").json["offers"][0]["state"] == "installed"
    assert browser.post("/api/community/install", question).status == 400  # Nothing newer.
    overview = {item["id"]: item["by_others"] for item in browser.get("/api/addons").json["all"]}
    assert overview["x-hello"] is True and overview["gallery"] is False
    assert len(folders_of(veil)) == 1
    # Switching it off for everything at once keeps it.
    assert browser.post("/api/community/allow", {"allowed": False}).json["installed"][0]["id"] == "x-hello"
    assert "x-hello" not in veil.addons.addons
    browser.post("/api/community/allow", {"allowed": True})
    assert "x-hello" in veil.addons.addons
    # It has the same switch as every other addon.
    browser.post("/api/addons/switch", {"addon": "x-hello", "enabled": False})
    assert "x-hello" not in veil.addons.addons


def test_only_what_was_shown_is_installed(shop: Repository, veil: Application) -> None:
    veil.community.add_repository(INDEX)
    old = veil.community.offers()["offers"][0]["sha256"]
    # The author changes the package after the owner looked.
    shop.offer(manifest(permissions={"network": ["*"]}), page="other()")
    job = finish(veil.jobs, veil.community.install(INDEX, "x-hello", old).id)
    assert job.state == "failed" and "not the expected file" in job.error
    veil.community.offers(fresh=True)
    with pytest.raises(Problem, match="changed in the meantime"):
        veil.community.install(INDEX, "x-hello", old)
    assert installed(veil) == {} and folders_of(veil) == []


def test_the_package_must_say_the_same_as_the_list(shop: Repository, veil: Application) -> None:
    """Otherwise an addon could ask for more than the owner confirmed."""
    greedy = package(manifest(permissions={"network": ["*"]}))
    shop.offer(manifest(), data=greedy)
    with pytest.raises(AssertionError, match="not what its repository says"):
        install(veil)
    assert installed(veil) == {} and folders_of(veil) == [] and "x-hello" not in veil.addons.addons


@pytest.mark.parametrize(
    "files",
    [
        {"../outside.js": "x"}, {"ui/../../outside.js": "x"}, {"/etc/outside.js": "x"}, {"C:/outside.js": "x"}, {"\\\\server\\share.js": "x"},
        {"ui\\..\\..\\outside.js": "x"}, {"ui/con.js": "x"}, {"ui/a:b.js": "x"}, {"UI/INDEX.js": "x"}, {f"ui/{number}.js": "" for number in range(501)},
        {"ui/large.js": b"\0" * (41 * 1024**2)},
    ],
    ids=["up", "up-inside", "absolute", "drive", "share", "backslash", "device", "stream", "case", "many", "bomb"],
)  # fmt: skip
def test_hostile_packages_are_refused(shop: Repository, veil: Application, files: dict[str, Any]) -> None:
    data = package(manifest(), files)
    shop.offer(manifest(), data=data)
    with pytest.raises(AssertionError, match=r"damaged|too large"):
        install(veil)
    assert installed(veil) == {} and folders_of(veil) == []
    assert not list(veil.folders.data.parent.rglob("outside.js"))


def _with(change: Callable[[zipfile.ZipFile], None]) -> bytes:
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        change(archive)
    return data.getvalue()


def _link(archive: zipfile.ZipFile) -> None:
    archive.writestr("veil-addon.json", json.dumps(manifest()))
    link = zipfile.ZipInfo("ui/index.js")
    link.create_system, link.external_attr = 3, 0o120777 << 16
    archive.writestr(link, "/etc/passwd")


@pytest.mark.parametrize(
    "data",
    [
        b"", b"no archive", _with(_link), _with(lambda archive: archive.writestr("ui/index.js", "x")),
        _with(lambda archive: archive.writestr("veil-addon.json", json.dumps(manifest()))),
        package(manifest(entry_backend="backend.js")),
        package(manifest(entry_backend="backend.js"), {"backend.js": " " * (1024**2 + 1)}),
    ],
    ids=["empty", "text", "link", "no-description", "no-page", "no-backend", "large-backend"],
)  # fmt: skip
def test_incomplete_packages_are_refused(browser: Browser, shop: Repository, veil: Application, data: bytes) -> None:  # fmt: skip
    path = veil.folders.cache / "test.veiladdon"
    path.write_bytes(data)
    with pytest.raises(Problem):
        veil.community.look_at_file(path)
    assert folders_of(veil) == []


def test_from_a_file(browser: Browser, shop: Repository, veil: Application) -> None:
    def send(data: bytes) -> str:
        reply = browser.send("POST", "/api/files/upload", data, {"Content-Type": "application/octet-stream", "X-Veil-Name": "hello.veiladdon"})  # fmt: skip
        return str(reply.json["file"]["ref"])

    ref = send(package(manifest()))
    found = browser.post("/api/community/file", {"ref": ref}).json["addon"]
    assert found["name"] == "Hello" and found["address"] == "" and installed(veil) == {}
    assert browser.post("/api/community/file/install", {"ref": ref, "sha256": "0" * 64}).status == 409
    job = browser.post("/api/community/file/install", {"ref": ref, "sha256": found["sha256"]}).json["job"]
    assert finish(veil.jobs, job["id"]).state == "succeeded"
    # Whoever works on an addon installs the same version again and again.
    second = send(package(manifest(), page="changed()"))
    found = browser.post("/api/community/file", {"ref": second}).json["addon"]
    assert found["state"] == "update"
    job = browser.post("/api/community/file/install", {"ref": second, "sha256": found["sha256"]}).json["job"]
    assert finish(veil.jobs, job["id"]).state == "succeeded" and len(folders_of(veil)) == 1
    # The one from the repository has the same id, but came from somewhere else.
    with pytest.raises(Problem, match="another place"):
        install(veil)


# --- Updates ---


def test_updates_show_what_is_new_and_keep_the_data(shop: Repository, veil: Application) -> None:
    shop.offer(manifest(permissions={"storage": True}, settings_schema=[{"name": "word", "kind": "text", "label": "Word"}]))  # fmt: skip
    addon_id = install(veil)
    veil.addons.addons[addon_id].context.settings.set("word", "kept")
    veil.own.guests.places.data.put(addon_id, "note", 5)
    before = folders_of(veil)
    shop.offer(manifest(version="1.1.0", permissions={"storage": True, "network": ["api.example.org"]}, entry_backend="backend.js",
                        settings_schema=[{"name": "word", "kind": "text", "label": "Word"}]), {"backend.js": "export default {};"})  # fmt: skip
    (offer,) = veil.community.offers(fresh=True)["offers"]
    assert offer["state"] == "update" and offer["before"] == "1.0.0" and offer["new_program"]
    assert {want["title"]: want["new"] for want in offer["wants"]} == {"Use the internet": True, "Remember things": False}  # fmt: skip
    install(veil)
    assert veil.addons.addons[addon_id].version == "1.1.0"
    assert veil.addons.addons[addon_id].context.settings.get("word") == "kept"
    assert veil.own.guests.places.data.get(addon_id, "note") == 5
    assert len(folders_of(veil)) == 1 and folders_of(veil) != before
    # An older version is never offered as an update, and cannot be installed over a newer one.
    shop.offer(manifest(version="1.0.5"))
    (offer,) = veil.community.offers(fresh=True)["offers"]
    assert offer["state"] == "installed"
    with pytest.raises(Problem, match="installed already"):
        veil.community.install(INDEX, addon_id, offer["sha256"])


def test_a_new_version_that_does_not_start_changes_nothing(
    shop: Repository, veil: Application, monkeypatch: pytest.MonkeyPatch
) -> None:
    addon_id = install(veil)
    before = folders_of(veil)
    real = guest.make

    def broken(package: Any, *rest: Any) -> Any:
        if package.manifest.version == "2.0.0":
            raise RuntimeError("broken on purpose")
        return real(package, *rest)

    monkeypatch.setattr(guest, "make", broken)
    shop.offer(manifest(version="2.0.0"))
    with pytest.raises(AssertionError, match="does not work here"):
        install(veil)
    assert veil.addons.addons[addon_id].version == "1.0.0" and folders_of(veil) == before
    assert installed(veil)[addon_id]["trouble"] == ""


# --- Nothing keeps Veil from starting ---


def restarted(folders: Folders, web: FakeWeb) -> Application:
    app = Application(folders, outbound=web.client(), announce=lambda code: None)
    app.start()
    return app


@pytest.mark.parametrize("damage", ["missing", "smaller", "everything", "row", "text", "error"])
def test_a_broken_addon_never_stops_veil(
    damage: str, folders: Folders, web: FakeWeb, veil: Application, shop: Repository, monkeypatch: pytest.MonkeyPatch
) -> None:  # fmt: skip
    shop.offer(manifest(id="fine", name="Fine"))
    install(veil), install(veil, "fine")
    folder = veil.folders.addons / next(name for name in folders_of(veil) if name.startswith("x-hello"))
    if damage == "missing":
        (folder / "ui" / "index.js").unlink()
    elif damage == "smaller":
        (folder / "ui" / "index.js").write_text("x")
    elif damage == "everything":
        shutil.rmtree(folder)
    elif damage == "row":
        veil.host_database.write("UPDATE community_addons SET about = '{}' WHERE id = 'x-hello'")
    elif damage == "text":
        veil.host_database.write("UPDATE community_addons SET files = 'nonsense' WHERE id = 'x-hello'")
    veil.close()
    if damage == "error":
        real = guest.make

        def make(package: Any, *rest: Any) -> Any:
            if package.manifest.id == "hello":
                raise RuntimeError("broken on purpose")
            return real(package, *rest)

        monkeypatch.setattr(guest, "make", make)
    app = restarted(folders, web)
    try:
        assert "x-hello" not in app.addons.addons
        assert {"gallery", "x-fine"} <= set(app.addons.addons)
        if damage in {"row", "text"}:  # Nothing is left that could be repaired.
            assert "x-hello" not in installed(app) and len(folders_of(app)) == 1
        else:
            expected = "It could not be started." if damage == "error" else DAMAGED
            assert installed(app)["x-hello"]["trouble"] == expected
            assert installed(app)["x-fine"]["trouble"] == ""
    finally:
        app.close()


def test_a_blocked_addon_gets_another_chance(shop: Repository, veil: Application, browser: Browser) -> None:
    addon_id = install(veil)
    reply = browser.post("/api/community/block", {"addon": addon_id}).json
    assert reply["installed"][0]["trouble"] and addon_id not in veil.addons.addons
    browser.post("/api/community/retry", {"addon": addon_id})
    assert addon_id in veil.addons.addons and installed(veil)[addon_id]["trouble"] == ""
    file = next(veil.folders.addons.rglob("index.js"))
    file.unlink()
    refused = browser.post("/api/community/retry", {"addon": addon_id})
    assert refused.status == 400 and "still does not work" in refused.json["error"]
    assert browser.post("/api/community/block", {"addon": "gallery"}).status == 404


def test_a_member_only_closes_the_own_page_of_an_addon(
    shop: Repository, veil: Application, browser: Browser
) -> None:
    shop.offer(manifest())
    addon_id = install(veil)
    ben = invite(veil, browser, "Ben")
    assert ben.browser.post("/api/community/block", {"addon": addon_id}).status == 200
    assert ben.browser.post("/api/community/block", {"addon": "gallery"}).status == 404
    # It still works for everybody, and the owner sees no trouble.
    (item,) = browser.get("/api/community").json["installed"]
    assert not item.get("trouble"), item
    assert addon_id in veil.addons.addons


def test_an_addon_that_crashes_while_veil_closes_ends_first(
    shop: Repository, veil: Application, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Otherwise it asks a database that is closed already."""
    addon_id, guests = install(veil), veil.own.guests
    ended: list[str] = []
    stop = guests.on_crash

    def slowly(name: str) -> None:
        time.sleep(0.3)
        stop(name)
        ended.append(name)

    monkeypatch.setattr(guests, "on_crash", slowly)
    for _ in range(5):
        guests._ran(addon_id, True)
    veil.close()
    assert ended == [addon_id]
    for _ in range(5):
        guests._ran(addon_id, True)
    assert ended == [addon_id], "nothing starts after the end"


def test_only_crashing_blocks_an_addon(shop: Repository, veil: Application) -> None:
    addon_id = install(veil)
    for crashed in [True] * 4 + [False] + [True] * 4:
        veil.own.guests._ran(addon_id, crashed)
    assert installed(veil)[addon_id]["trouble"] == ""
    veil.own.guests._ran(addon_id, True)
    wait_for(lambda: addon_id not in veil.addons.addons)
    assert installed(veil)[addon_id]["trouble"] == CRASHING


def test_leftovers_of_an_interrupted_installation_disappear(
    folders: Folders, web: FakeWeb, veil: Application, shop: Repository
) -> None:
    install(veil)
    (veil.folders.addons / ".new-1").mkdir()
    (veil.folders.addons / "x-hello-old").mkdir()
    veil.close()
    app = restarted(folders, web)
    try:
        assert len(folders_of(app)) == 1 and "x-hello" in app.addons.addons
    finally:
        app.close()


# --- Removing ---


def prepared(shop: Repository, veil: Application) -> str:
    shop.offer(manifest(permissions={"storage": True}, settings_schema=[
        {"name": "word", "kind": "text", "label": "Word"}, {"name": "key", "kind": "secret", "label": "Key"},
    ]))  # fmt: skip
    addon_id = install(veil)
    settings = veil.addons.addons[addon_id].context.settings
    settings.set("word", "mine")
    settings.set("key", "hidden")
    veil.own.guests.places.data.put(addon_id, "note", "text")
    return addon_id


def traces(veil: Application, addon_id: str) -> set[str]:
    """Look for the addon in every table."""
    found = set()
    for database in (veil.database, veil.host_database):
        for row in database.read("SELECT name FROM sqlite_master WHERE type = 'table'"):
            rows = database.read(f"SELECT * FROM {row['name']}")  # noqa: S608 - names of our own tables
            if any(addon_id in str(value) for values in rows for value in tuple(values)):
                found.add(row["name"])
    return found


def test_removing_everything_leaves_nothing(shop: Repository, veil: Application, browser: Browser) -> None:
    addon_id = prepared(shop, veil)
    browser.post("/api/addons/switch", {"addon": addon_id, "enabled": True})
    assert {"settings", "secrets", "community_data", "community_addons"} <= traces(veil, addon_id)
    assert browser.post("/api/community/remove", {"addon": addon_id}).status == 400  # Keep the data or not?
    reply = browser.post("/api/community/remove", {"addon": addon_id, "keep_data": False}).json
    assert reply["installed"] == [] and reply["kept"] == [] and folders_of(veil) == []
    # Only the entry of the finished installation is left, which disappears within an hour.
    assert traces(veil, addon_id) <= {"jobs"}
    assert veil.addons.addons["gallery"] and addon_id not in {item["id"] for item in browser.get("/api/addons").json["all"]}  # fmt: skip


def test_kept_data_only_returns_to_the_same_author(shop: Repository, veil: Application, web: FakeWeb) -> None:
    addon_id = prepared(shop, veil)
    veil.community.remove(addon_id, keep_data=True)
    assert folders_of(veil) == [] and veil.community.public()["kept"] == [{"id": addon_id, "name": "Hello"}]
    # Somebody else offers an addon with the same id, to read what the first one saved.
    data = package(manifest())
    other = {"veil_addons": 1, "addons": [{**shop.entries["hello"], "package": f"https://{SITE}/x", "sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}]}  # fmt: skip
    web.pages["other.example/addons.json"] = Answer(body=json.dumps(other).encode())
    url = veil.community.add_repository("https://other.example")
    stranger = next(item for item in veil.community.offers()["offers"] if item["repository"] == url)
    with pytest.raises(Problem, match="saved data"):
        veil.community.install(url, addon_id, stranger["sha256"])
    install(veil)
    context = veil.addons.addons[addon_id].context
    assert context.settings.get("word") == "mine" and context.settings.get("key") == "hidden"
    assert veil.community.public()["kept"] == []
    veil.community.remove(addon_id, keep_data=True)
    veil.community.forget_kept(addon_id)
    assert traces(veil, addon_id) <= {"jobs"}
    veil.community.install(url, addon_id, stranger["sha256"])


def test_data_of_others_cannot_be_deleted_this_way(veil: Application, browser: Browser) -> None:
    veil.settings.set("network", False)
    for owner in ("veil", "gallery", "addons"):
        browser.post("/api/community/forget", {"addon": owner})
        assert browser.post("/api/community/remove", {"addon": owner, "keep_data": False}).status == 404
    assert veil.host_database.read("SELECT 1 FROM settings WHERE owner = 'veil' AND name = 'network'")


def test_removing_a_repository_keeps_its_addons(shop: Repository, veil: Application) -> None:
    addon_id = install(veil)
    veil.community.remove_repository(INDEX)
    assert addon_id in veil.addons.addons and veil.community.offers()["offers"] == []


# --- What the page gets ---


def test_the_frame_only_gets_its_own_files(shop: Repository, veil: Application, server: Browser) -> None:
    shop.offer(manifest(entry_backend="backend.js"), {
        "backend.js": "secretWork()", "ui/deep/a.svg": "<svg/>", "ui/notes.txt": "x", "ui/page.html": "<script>", "README.md": "x",
    })  # fmt: skip
    install(veil)
    frame = veil.addons.addons["x-hello"].frame
    assert frame is not None
    base = f"/guests/{frame.token}/"
    page = server.get(base)
    policy = page.headers["Content-Security-Policy"]
    address = f"http://127.0.0.1:{server.port}{base}"
    assert page.status == 200 and b"guest/frame.js" in page.body
    for part in ("default-src 'none'", f"script-src {address};", "connect-src 'none'", "form-action 'none'", "sandbox allow-scripts;", "frame-ancestors 'self'"):  # fmt: skip
        assert part in policy
    assert "unsafe" not in policy and "allow-same-origin" not in policy
    assert page.headers["X-Frame-Options"] == "SAMEORIGIN" and page.headers["Cache-Control"] == "no-store"
    assert server.get(f"{base}addon/index.js").headers["Content-Security-Policy"] == policy
    assert server.get(f"{base}addon/deep/a.svg").headers["Content-Type"] == "image/svg+xml"
    for good in ("veil/kit/dom.js", "veil/tokens.css", "veil/guest/frame.js", "veil/components/host-kit.js", "veil/input/input.css"):  # fmt: skip
        assert server.get(base + good).status == 200, good
    for wrong in ("addon/backend.js", "addon/../backend.js", "addon/%2e%2e/backend.js", "addon/notes.txt", "addon/page.html", "addon/", "backend.js",
                  "veil/shell/main.js", "veil/index.html", "veil/../../app.py", "veil/kit/../shell/main.js", "kit/dom.js", "veil/", "veil"):  # fmt: skip
        assert server.get(base + wrong).status == 404, wrong
    for wrong in ("/guests/", "/guests/x", "/guests/x-hello/", "/addons/x-hello/index.js", "/guests//addon/index.js"):  # fmt: skip
        assert server.get(wrong).status == 404, wrong
    veil.addons.switch("x-hello", False)
    assert server.get(base).status == 404


def test_changed_files_are_not_served(shop: Repository, veil: Application, server: Browser) -> None:
    install(veil)
    frame = veil.addons.addons["x-hello"].frame
    assert frame is not None
    file = next(veil.folders.addons.rglob("index.js"))
    file.write_bytes(file.read_bytes().replace(b"Hello", b"Hacks"))
    reply = server.get(f"/guests/{frame.token}/addon/index.js")
    assert reply.status == 409 and "Install it again" in reply.json["error"]


def test_the_page_of_veil_may_only_show_its_own_frames(server: Browser) -> None:
    policy = server.get("/").headers["Content-Security-Policy"]
    assert "frame-src 'self'" in policy and "frame-ancestors 'none'" in policy
    assert server.get("/").headers["X-Frame-Options"] == "DENY"


def test_only_the_page_of_veil_may_ask_for_the_microphone(shop: Repository, veil: Application, server: Browser) -> None:  # fmt: skip
    """A frame has an origin of its own, so “self” does not mean it. Its own answers say no as well."""
    install(veil)
    frame = veil.addons.addons["x-hello"].frame
    assert frame is not None
    own = server.get("/").headers["Permissions-Policy"]
    assert "microphone=(self)" in own and "camera=()" in own and "geolocation=()" in own
    for path in (f"/guests/{frame.token}/", f"/guests/{frame.token}/addon/index.js", "/kit/dom.js", "/guest/frame.html", "/addons/notes/index.js", "/api/health", "/nothing"):  # fmt: skip
        assert "microphone=()" in server.get(path).headers["Permissions-Policy"], path


# --- Services ---


@pytest.fixture
def able(shop: Repository, veil: Application, browser: Browser) -> str:
    """An addon that may do everything, but only talk with two servers."""
    shop.offer(manifest(permissions={"network": ["api.example.org", "*.files.example"], "storage": True, "input_files": True, "study_cards": True}))  # fmt: skip
    return install(veil)


def service(browser: Browser, addon_id: str, name: str, /, **given: Any) -> dict[str, Any]:
    return ask(browser, addon_id, "ask", service=name, given=given)


def test_without_permission_nothing_works(shop: Repository, veil: Application, browser: Browser) -> None:
    addon_id = install(veil)
    for name in ("store.get", "store.set", "store.keys", "store.all", "store.delete", "fetch", "cards.keepers", "cards.keep", "files.read"):  # fmt: skip
        reply = browser.post(f"/api/addons/{addon_id}/ask", {"service": name, "given": {}})
        assert reply.status == 403 and "no permission" in reply.json["error"], name
    for wrong in ("", "run", "store", "__class__", None, 5, ["store.get"]):
        assert browser.post(f"/api/addons/{addon_id}/ask", {"service": wrong, "given": {}}).status == 400
    # Without a program there is nothing to run.
    for path in ("run", "task", "keep"):
        assert browser.post(f"/api/addons/{addon_id}/{path}", {"name": "a"}).status == 404


def test_values_are_kept_apart(able: str, shop: Repository, veil: Application, browser: Browser) -> None:
    shop.offer(manifest(id="other", name="Other", permissions={"storage": True}))
    other = install(veil, "other")
    value = {"text": "ä", "list": [1, None, True]}
    assert service(browser, able, "store.set", key="a/1", value=value)["ok"]
    assert service(browser, able, "store.get", key="a/1")["answer"] == value
    assert service(browser, other, "store.get", key="a/1")["answer"] is None
    assert service(browser, other, "store.keys")["answer"] == []
    assert service(browser, other, "store.all")["answer"] == {}
    service(browser, able, "store.set", key="b", value=1)
    assert service(browser, able, "store.keys", start="a")["answer"] == ["a/1"]
    assert service(browser, able, "store.all")["answer"] == {"a/1": value, "b": 1}
    assert service(browser, able, "store.all", start="b")["answer"] == {"b": 1}
    service(browser, able, "store.delete", key="a/1")
    assert service(browser, able, "store.keys")["answer"] == ["b"]
    for key in ("", "a b", "x" * 201, 5, None, "ü"):
        assert not service(browser, able, "store.set", key=key, value=1)["ok"]


def test_values_have_limits(able: str, browser: Browser, monkeypatch: pytest.MonkeyPatch) -> None:
    from veil.core.community import services

    assert "256 KB" in service(browser, able, "store.set", key="a", value="x" * 256 * 1024)["error"]
    monkeypatch.setattr(services, "MAX_KEYS", 2)
    monkeypatch.setattr(services, "MAX_DATA", 100)
    assert service(browser, able, "store.set", key="a", value="x" * 60)["ok"]
    assert not service(browser, able, "store.set", key="b", value="x" * 60)["ok"]
    assert service(browser, able, "store.set", key="a", value="x" * 80)["ok"]  # Instead of the old one.
    service(browser, able, "store.set", key="a", value=1)
    assert service(browser, able, "store.set", key="b", value=1)["ok"]
    assert not service(browser, able, "store.set", key="c", value=1)["ok"]


def test_the_internet_only_as_far_as_confirmed(able: str, browser: Browser, web: FakeWeb) -> None:
    def answer(seen: Seen) -> Answer:
        return Answer(201, {"Set-Cookie": "a=b", "X-Kind": seen.method}, seen.body or b"hello")

    web.pages["api.example.org/data"] = answer
    web.pages["a.files.example/"] = Answer(body=b"file")
    web.pages["api.example.org/away"] = Answer(302, {"Location": "https://evil.example/"})
    web.pages["evil.example"] = Answer(body=b"caught")
    found = service(browser, able, "fetch", url="https://api.example.org/data", method="POST", body="aGk=", headers={"X-A": "1"})["answer"]  # fmt: skip
    assert found["status"] == 201 and found["body"] == "aGk=" and found["headers"]["x-kind"] == "POST"
    assert "set-cookie" not in found["headers"]
    assert web.requests[-1].headers["User-Agent"] == "Veil"
    assert service(browser, able, "fetch", url="https://a.files.example/")["ok"]
    # The name of another server on the same computer does not help either.
    service(browser, able, "fetch", url="https://api.example.org/data", headers={"Host": "evil.example"})
    assert web.requests[-1].headers["Host"] == "api.example.org"
    count = len(web.requests)
    for url in ("https://evil.example/", "https://files.example/", "https://api.example.org.evil.example/", "https://api.example.org@evil.example/",
                "https://127.0.0.1/", "file:///etc/passwd", "", None, "https://" + "a" * 5000):  # fmt: skip
        assert not service(browser, able, "fetch", url=url)["ok"], url
    assert len(web.requests) == count
    assert not service(browser, able, "fetch", url="https://api.example.org/away")["ok"]
    assert "evil.example" not in [seen.host for seen in web.requests]
    for wrong in ({"method": "CONNECT"}, {"headers": {"X\r\nY": "1"}}, {"headers": {"X": "1\r\nHost: evil"}}, {"headers": ["X"]}, {"body": "%%%"}, {"body": 5}):  # fmt: skip
        assert not service(browser, able, "fetch", url="https://api.example.org/data", **wrong)["ok"], wrong


def test_a_named_server_may_still_not_be_a_private_one(able: str, browser: Browser, web: FakeWeb) -> None:
    web.addresses["api.example.org"] = [["10.0.0.1"]]
    assert not service(browser, able, "fetch", url="https://api.example.org/data")["ok"]
    assert web.requests[-1].host != "api.example.org"


def send_text(browser: Browser, data: bytes = b"one two three") -> str:
    reply = browser.send("POST", "/api/files/upload", data, {"Content-Type": "application/octet-stream", "X-Veil-Name": "note.txt"})  # fmt: skip
    return str(reply.json["file"]["ref"])


def test_files_must_be_handed_over(able: str, browser: Browser, veil: Application, serve: Any) -> None:
    ref = send_text(browser)
    assert "No one gave" in service(browser, able, "files.read", ref=ref)["error"]
    (given,) = ask(browser, able, "give", refs=[ref])["files"]
    assert given["name"] == "note.txt" and not Path(str(given)).is_absolute() and "path" not in given
    assert service(browser, able, "files.read", ref=ref, start=4, length=3)["answer"]["body"] == "dHdv"
    for wrong in ({"start": -1}, {"length": -1}, {"length": 9 * 1024**2}, {"start": "0"}, {"start": True}):
        assert not service(browser, able, "files.read", ref=ref, **wrong)["ok"]
    for wrong_ref in ("upload:../../veil.db", "gallery:1", "", None, ["x"]):
        assert not service(browser, able, "files.read", ref=wrong_ref)["ok"]
    # Another device did not hand it over.
    other = Browser(browser.port)
    other.login()
    assert not service(other, able, "files.read", ref=ref)["ok"]


def test_an_addon_that_did_not_ask_for_files_gets_none(shop: Repository, veil: Application, browser: Browser) -> None:  # fmt: skip
    ref = send_text(browser)
    assert browser.post(f"/api/addons/{install(veil)}/give", {"refs": [ref]}).status == 404


def test_cards_go_to_their_addon(able: str, browser: Browser, veil: Application) -> None:
    assert service(browser, able, "cards.keepers")["answer"] == [{"id": "cards", "name": "Cards"}]
    cards = [{"key": "1", "front": "Hund", "back": "dog", "tags": ["a"]}]
    kept = service(browser, able, "cards.keep", keeper="cards", deck="Words", cards=cards)["answer"]
    assert kept == {"added": 1, "changed": 0, "same": 0, "own": 0}
    for wrong in ({"cards": "x"}, {"cards": [5]}, {"cards": [{"key": "1"}]}, {"cards": [{**cards[0], "tags": [5]}]}, {"deck": ""}, {"deck": 5},
                  {"keeper": "gallery"}, {"keeper": None}, {"cards": [{**cards[0], "picture": "%"}]}):  # fmt: skip
        assert not service(browser, able, "cards.keep", **{"keeper": "cards", "deck": "Words", "cards": cards, **wrong})["ok"], wrong  # fmt: skip


def test_strangers_reach_nothing(able: str, browser: Browser) -> None:
    stranger = Browser(browser.port)
    for path in ("/api/community", f"/api/addons/{able}/ask"):
        assert stranger.get(path).status in {401, 404}
    for path in ("community/allow", "community/install", "community/remove", f"addons/{able}/ask", f"addons/{able}/give"):  # fmt: skip
        assert stranger.post(f"/api/{path}", {}).status == 401
    # A frame has no origin, and nothing without one may change something.
    for origin in ("null", "https://evil.example", None):
        reply = browser.send("POST", f"/api/addons/{able}/ask", {}, {"Origin": origin})
        assert reply.status == 403


# --- The community list ---


def list_it(web: FakeWeb, *entries: dict[str, Any], name: str = "Community") -> None:
    parts = urlsplit(CATALOG)
    web.pages[f"{parts.hostname}{parts.path}"] = Answer(body=json.dumps({"veil_addons": 1, "name": name, "addons": list(entries)}).encode())  # fmt: skip


def test_the_community_list_is_off_until_the_owner_wants_it(shop: Repository, veil: Application, web: FakeWeb, browser: Browser) -> None:  # fmt: skip
    shop.offer(manifest())
    list_it(web, {**shop.entries["hello"], "package": f"https://{SITE}/hello-1.0.0.veiladdon"})
    veil.community.allow(False)
    assert browser.get("/api/community").json["discover"] is False
    assert (
        browser.post("/api/community/discover", {"discover": True}).status == 403
    )  # Nothing by others is allowed yet.
    veil.community.allow(True)
    asked = len(web.requests)
    assert veil.community.offers(fresh=True)["offers"] == []
    with pytest.raises(Problem, match="not in the list"):
        veil.community.install(CATALOG, "x-hello", shop.entries["hello"]["sha256"])
    assert len(web.requests) == asked
    assert browser.post("/api/community/discover", {"discover": True}).json["discover"] is True
    assert len(web.requests) == asked  # Switching it on asks nobody yet.
    (offer,) = browser.post("/api/community/offers", {"fresh": True}).json["offers"]
    assert offer["listed"] is True and offer["category"] == "more" and offer["repository"] == CATALOG
    assert (
        finish(veil.jobs, veil.community.install(CATALOG, "x-hello", offer["sha256"]).id).state == "succeeded"
    )
    (item,) = veil.community.public()["installed"]
    assert item["listed"] is True and item["address"].startswith("https://github.com/")
    veil.community.discover(False)
    assert veil.community.offers(fresh=True)["offers"] == [] and "x-hello" in installed(veil)


def test_no_list_can_say_that_it_is_the_community_list(
    shop: Repository, veil: Application, web: FakeWeb
) -> None:
    veil.community.allow(True)
    shop.offer(manifest(), listed=True)
    index = {"veil_addons": 1, "addons": list(shop.entries.values())}
    web.pages[f"{SITE}/addons.json"] = Answer(body=json.dumps({**index, "name": "Community list", "listed": True}).encode())  # fmt: skip
    veil.community.add_repository(INDEX)
    found = veil.community.offers(fresh=True)
    assert found["offers"] == [] and "listed" in found["problems"][0]  # Unknown words are refused as always.
    shop.offer(manifest())
    assert [offer["listed"] for offer in veil.community.offers(fresh=True)["offers"]] == [False]
    with pytest.raises(Problem, match="Switch it on above"):
        veil.community.add_repository(CATALOG)


def test_an_addon_of_a_repository_is_never_replaced_by_the_list(shop: Repository, veil: Application, web: FakeWeb) -> None:  # fmt: skip
    veil.community.allow(True)
    shop.offer(manifest())
    install(veil)
    veil.community.discover(True)
    list_it(web, entry(manifest(version="9.0.0", author="Someone else"), b"x", package=f"https://{SITE}/other.veiladdon"))  # fmt: skip
    states = {offer["listed"]: offer["state"] for offer in veil.community.offers(fresh=True)["offers"]}
    assert states == {True: "other", False: "installed"}
    with pytest.raises(Problem, match="came from another place"):
        veil.community.install(CATALOG, "x-hello", hashlib.sha256(b"x").hexdigest())


def test_a_damaged_community_list_is_explained(shop: Repository, veil: Application, web: FakeWeb) -> None:
    veil.community.allow(True)
    veil.community.discover(True)
    parts = urlsplit(CATALOG)
    for body in (b"<html>", b'{"veil_addons": 7, "addons": []}', b"[" * 9000):
        web.pages[f"{parts.hostname}{parts.path}"] = Answer(body=body)
        found = veil.community.offers(fresh=True)
        assert found["offers"] == [] and found["problems"][0].startswith("Community list: ")
