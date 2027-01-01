# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Folders that the owner opened for a member: some only to look at, some also to change, and all others not at all."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest

from tests.files import picture
from tests.helpers import Answer, Browser, FakeWeb, finish
from tests.household import Person, invite, open_folders
from tests.test_gallery_folders import number, place, scan
from veil.addons.gallery.addon import GalleryAddon
from veil.app import Application
from veil.core.errors import Problem
from veil.core.job import FAILED, SUCCEEDED
from veil.security.paths import FolderRights, Grant

BASE = "/api/addons/gallery/"


@pytest.fixture
def looks(gallery: GalleryAddon, tmp_path: Path) -> Path:
    return tmp_path / "media"


@pytest.fixture
def works(gallery: GalleryAddon, looks: Path) -> Path:
    folder = looks.with_name("works")
    folder.mkdir()
    gallery.context.settings.set("folders", [str(looks), str(folder)])
    return folder


@pytest.fixture
def anna(veil: Application, browser: Browser, looks: Path, works: Path) -> Person:
    """She may look at one folder, and also change things in the other one."""
    person = invite(veil, browser, "Anna")
    for folder in (looks, works):
        (folder / "Trips").mkdir()
        (folder / "Empty").mkdir()
        for name in (f"{folder.name}.png", f"Trips/{folder.name}-trip.png", f"Trips/{folder.name}-trip.srt"):
            (folder / name).write_bytes(picture(len(name)))
    open_folders(browser, person, {looks: False, works: True})
    scan(person.gallery)
    return person


def tree(folder: Path) -> dict[str, bytes]:
    return {path.relative_to(folder).as_posix(): path.read_bytes() if path.is_file() else b"" for path in folder.rglob("*")}  # fmt: skip


def spot(person: Person, folder: Path, directory: str) -> int:
    rows = person.gallery.context.database.read(
        "SELECT p.id FROM gallery_places p JOIN gallery_media m ON m.folder = p.folder"
        " WHERE p.directory = ? AND m.relative = ?", directory, f"{folder.name}.png",
    )  # fmt: skip
    return int(rows[0]["id"])


def changes(person: Person, folder: Path, web: FakeWeb) -> dict[str, Any]:
    """Every request that writes into a folder. Each one is tried there and gives its status and what its job said."""
    browser, found = person.browser, {}
    web.pages["pictures.example"] = Answer(headers={"Content-Type": "image/png"}, body=picture(1))
    numbers = {item["name"]: item["id"] for item in browser.get(f"{BASE}library").json["folders"]}
    picture_id = number(person.gallery, f"{folder.name}.png")
    other = number(person.gallery, "works.png")
    headers: dict[str, str | None] = {"Content-Type": "application/octet-stream", "X-Veil-Name": "Shot.png"}
    ref = browser.send("POST", "/api/files/upload", picture(1), headers).json["file"]["ref"]
    shared = person.space.picker.describe(folder)["id"]
    for name, path, body in (
        ("rename", f"{BASE}rename", {"id": picture_id, "name": "changed"}),
        ("move into", f"{BASE}move", {"ids": [other], "folder": numbers[folder.name], "inside": "New"}),
        ("copy into", f"{BASE}move", {"ids": [other], "folder": numbers[folder.name], "inside": "New", "copy": True}),
        ("new folder", f"{BASE}folders/new", {"place": spot(person, folder, "Trips"), "name": "New"}),
        ("remove folder", f"{BASE}folders/remove", {"place": spot(person, folder, "Empty")}),
        ("links", f"{BASE}links/save", {"addresses": ["https://pictures.example/cat.png"], "folder": numbers[folder.name]}),
        ("save", "/api/files/save", {"refs": [ref], "folder": shared}),
        ("delete", f"{BASE}delete", {"ids": [number(person.gallery, f"{folder.name}-trip.png")]}),
    ):  # fmt: skip
        reply = browser.post(path, body)
        state = finish(person.space.jobs, reply.json["job"]["id"]).state if "job" in reply.json else ""
        found[name] = (reply.status, state)
    return found


def test_looking_is_not_changing(anna: Person, looks: Path, web: FakeWeb) -> None:
    before = tree(looks)
    for name, (status, state) in changes(anna, looks, web).items():
        assert status in {400, 403, 404, 409} or state == FAILED, name
        assert tree(looks) == before, name
    picture_id = number(anna.gallery, "media.png")
    assert anna.browser.get(f"{BASE}media/{picture_id}").body == picture(9)
    assert anna.browser.get(f"{BASE}download/{picture_id}").status == 200
    # Marks belong to Anna and not to the file.
    assert anna.browser.post(f"{BASE}mark", {"ids": [picture_id], "add": ["mine"], "stars": 5}).status == 200
    assert tree(looks) == before


def test_somebody_who_may_change_a_folder_can(anna: Person, works: Path, web: FakeWeb) -> None:
    for name, (status, state) in changes(anna, works, web).items():
        assert status == 200 and state in {"", SUCCEEDED}, name


def test_a_copy_out_of_a_folder_is_looking_but_a_move_is_changing(
    anna: Person, looks: Path, works: Path
) -> None:
    before, numbers = tree(looks), {item["name"]: item["id"] for item in anna.browser.get(f"{BASE}library").json["folders"]}  # fmt: skip
    body = {"ids": [number(anna.gallery, "media.png")], "folder": numbers["works"], "inside": "From there"}
    moved = finish(anna.space.jobs, anna.browser.post(f"{BASE}move", body).json["job"]["id"])
    assert moved.state == FAILED or moved.result["failed"] == 1
    assert tree(looks) == before
    copied = finish(anna.space.jobs, anna.browser.post(f"{BASE}move", {**body, "copy": True}).json["job"]["id"])  # fmt: skip
    assert copied.state == SUCCEEDED, copied.error
    assert (works / "From there" / "media.png").is_file() and tree(looks) == before


def test_the_page_knows_where_something_can_be_changed(anna: Person, looks: Path, works: Path) -> None:
    said = {item["name"]: item["change"] for item in anna.browser.get(f"{BASE}library").json["folders"]}
    assert said == {"media": False, "works": True}
    shown = anna.browser.post(f"{BASE}browse", {}).json["list"]
    files = anna.browser.get(f"{BASE}items?list={shown}").json["items"]
    assert {item["place"].split("/")[0]: item["change"] for item in files} == said
    offered = [item["name"] for item in anna.browser.get("/api/shared-folders").json["folders"]]
    assert offered == ["works"], "other addons only offer folders in which they can save"


def test_a_folder_that_is_closed_meanwhile(anna: Person, browser: Browser, works: Path) -> None:
    """Whatever Anna deleted there stays where it is. She can neither bring it back nor delete it for good."""
    kept = anna.browser.post(f"{BASE}delete", {"ids": [number(anna.gallery, "works.png")]}).json["ids"]
    open_folders(browser, anna, {works: False})
    before = tree(works)
    assert anna.browser.get(f"{BASE}deleted").json["files"] == []
    for forever in (False, True):
        reply = anna.browser.post(f"{BASE}deleted/change", {"ids": kept, "forever": forever})
        assert reply.status != 200 or reply.json["count"] == 0
        assert tree(works) == before
    open_folders(browser, anna, {})
    for forever in (False, True):
        anna.browser.post(f"{BASE}deleted/change", {"ids": kept, "forever": forever})
        assert tree(works) == before
    assert anna.browser.get(f"{BASE}deleted").json.get("files", []) == []


@pytest.mark.skipif(os.name == "nt", reason="links need special rights on Windows")
def test_a_link_leads_nowhere_else(anna: Person, looks: Path, works: Path, tmp_path: Path) -> None:
    """A link in a folder that Anna may change opens neither a closed folder nor one that she may only look at."""
    (tmp_path / "closed").mkdir()
    (tmp_path / "closed" / "secret.png").write_bytes(picture(77))
    (works / "closed").symlink_to(tmp_path / "closed")
    (works / "secret.png").symlink_to(tmp_path / "closed" / "secret.png")
    (works / "into").symlink_to(looks)
    scan(anna.gallery)
    names = {item["name"] for item in anna.gallery.index.describe(anna.gallery.index.find()) if item}
    assert "secret.png" not in names
    numbers = {item["name"]: item["id"] for item in anna.browser.get(f"{BASE}library").json["folders"]}
    before = tree(looks)
    reply = anna.browser.post(f"{BASE}move", {"ids": [number(anna.gallery, "works.png")], "folder": numbers["works"], "inside": "into"})  # fmt: skip
    if reply.status == 200:
        finish(anna.space.jobs, reply.json["job"]["id"])
    assert tree(looks) == before


def test_the_closest_folder_decides(tmp_path: Path) -> None:
    def rights(*grants: Grant) -> FolderRights:
        return FolderRights(lambda: list(grants))

    inner = tmp_path / "a" / "inner"
    outside = rights(Grant("gallery", tmp_path / "a", True), Grant("gallery", inner, False))
    assert outside.may_change(tmp_path / "a" / "x.png") and not outside.may_change(inner / "x.png")
    inside = rights(Grant("gallery", tmp_path / "a", False), Grant("gallery", inner, True))
    assert not inside.may_change(tmp_path / "a" / "x.png") and inside.may_change(inner / "x.png")
    # For the same folder in two addons, the stricter one counts. And similar names are not the same.
    twice = rights(Grant("gallery", tmp_path / "a", True), Grant("other", tmp_path / "a", False))
    assert not twice.may_change(tmp_path / "a" / "x.png")
    assert not rights(Grant("gallery", tmp_path / "a", True)).may_change(tmp_path / "ab" / "x.png")
    assert not rights().may_change(tmp_path) and FolderRights().may_change(tmp_path)
    # A link in an open folder counts as the place that it leads to.
    inner.mkdir(parents=True)
    link = tmp_path / "a" / "link"
    try:
        link.symlink_to(inner, target_is_directory=True)
    except OSError:
        pass  # Windows only allows links to some people.
    else:
        assert not outside.may_change(link / "x.png") and inside.may_change(link / "x.png")
    with pytest.raises(Problem) as caught:
        inside.check_change(inner / "x.png", tmp_path / "a" / "x.png")
    assert (caught.value.status, caught.value.code) == (403, "read_only")


def test_two_people_in_one_folder(
    veil: Application, browser: Browser, gallery: GalleryAddon, anna: Person, works: Path
) -> None:
    """The file is the same, but the marks, the list and the numbers belong to each person."""
    scan(gallery)
    anna.browser.post(f"{BASE}mark", {"ids": [number(anna.gallery, "works.png")], "add": ["hers"]})
    about = browser.get(f"{BASE}about/{number(gallery, 'works.png')}").json
    assert "hers" not in str(about)
    assert anna.browser.post(f"{BASE}rename", {"id": number(anna.gallery, "works.png"), "name": "new"}).status == 200  # fmt: skip
    scan(gallery)
    assert number(gallery, "new.png") and place(gallery, "Trips")


def test_nothing_is_put_next_to_a_file_that_somebody_may_only_look_at(
    anna: Person, looks: Path, works: Path
) -> None:
    inputs, before = anna.space.addons.inputs, tree(looks)
    items = anna.browser.get("/api/files?source=gallery&limit=60").json["items"]
    results = []
    for item in items:
        path = inputs.open(item["ref"]).path
        try:
            results.append((path.is_relative_to(works), inputs.add_beside(item["ref"], ".srt", b"text")))
        except Problem as exc:
            assert path.is_relative_to(looks), exc
    assert results and all(allowed for allowed, _name in results)
    assert tree(looks) == before and (works / "works.srt").read_bytes() == b"text"
    with pytest.raises(Problem):
        inputs.add_beside(items[0]["ref"], ".sh", b"text")


def test_a_member_names_the_opened_folders_for_the_own_profile_only(
    browser: Browser, anna: Person, looks: Path
) -> None:
    state = anna.browser.get("/api/my-folders").json
    (group,) = [group for group in state["groups"] if group["folders"]]
    assert not state["chooses"] and {folder["name"]: folder["change"] for folder in group["folders"]} == {
        looks.name: False, "works": True,
    }  # fmt: skip
    ids = {folder["name"]: folder["id"] for folder in group["folders"]}
    assert anna.browser.post("/api/my-folders/name", {"id": ids["works"], "name": "Mine"}).status == 200
    assert "Mine" in str(anna.browser.get(f"{BASE}library").json)
    assert "Mine" not in str(browser.get("/api/my-folders").json) + str(browser.get("/api/users").json)
    # New files cannot go where somebody may only look.
    assert anna.browser.post("/api/my-folders/main", {"id": ids[looks.name]}).status == 403
    assert anna.browser.post("/api/my-folders/main", {"id": ids["works"]}).json["main"]
    assert not browser.get("/api/my-folders").json["main"]
    owned = next(group for group in browser.get("/api/my-folders").json["groups"] if group["folders"])[
        "folders"
    ]
    assert anna.browser.post("/api/my-folders/name", {"id": owned[0]["id"], "name": "x"}).status == 400
