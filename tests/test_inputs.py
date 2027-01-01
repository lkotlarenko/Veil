# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Files that go from one addon to another, and uploads."""

from __future__ import annotations

import os
import socket
import time
from pathlib import Path
from typing import Any

import pytest

from tests.files import picture
from tests.helpers import Browser, Reply, finish, wait_for
from veil.addons.gallery.addon import GalleryAddon
from veil.addons.gallery.choice import Choice
from veil.app import Application
from veil.core import inputs as inputs_module
from veil.core.capabilities import Accepts, Capabilities
from veil.core.contract import Addon
from veil.core.described import ContractError
from veil.core.errors import Problem
from veil.core.inputs import InputFiles
from veil.core.job import Job, JobHandler
from veil.core.registry import AddonRegistry
from veil.web import server as server_module

UPLOAD = "/api/files/upload"
RAW = {"Content-Type": "application/octet-stream"}


@pytest.fixture
def inputs(veil: Application) -> InputFiles:
    return veil.addons.inputs


def upload(
    browser: Browser, name: str, data: bytes = b"data", headers: dict[str, str | None] | None = None
) -> Reply:
    return browser.send("POST", UPLOAD, data, {**RAW, "X-Veil-Name": name, **(headers or {})})


def stored(inputs: InputFiles) -> list[str]:
    return sorted(path.name for path in inputs._folder.rglob("*") if path.is_file())


# --- Uploads ---


def test_an_upload_can_be_used_and_removed(browser: Browser, inputs: InputFiles) -> None:
    data = picture(1) * 3000  # Larger than one piece.
    file = upload(browser, "Ferien%20%C3%BC.PNG", data).json["file"]
    assert (file["name"], file["kind"], file["size"]) == ("Ferien ü.PNG", "image", len(data))
    assert inputs.open(file["ref"]).path.read_bytes() == data
    assert str(inputs._folder) not in str(file)
    browser.post("/api/files/remove", {"ref": file["ref"]})
    assert stored(inputs) == []
    with pytest.raises(Problem):
        inputs.open(file["ref"])


@pytest.mark.parametrize(
    "name",
    ["../../evil.png", "..%2F..%2Fevil.png", "/etc/evil.png", "C:\\evil.png", ".hidden.png", "%00evil.png"],
)
def test_a_name_never_becomes_a_path(browser: Browser, inputs: InputFiles, name: str) -> None:
    file = upload(browser, name).json["file"]
    path = inputs.open(file["ref"]).path
    assert path.parent.parent == inputs._folder and not path.name.startswith(".")
    assert "/" not in file["name"] and "\\" not in file["name"]


@pytest.mark.parametrize(
    ("name", "headers", "status"),
    [("run.exe", {}, 415), ("page.svg", {}, 415), ("", {}, 415), ("a.png", {"Content-Type": "application/json"}, 415),
     ("a.png", {"Content-Type": "text/plain"}, 415), ("a.png", {"X-Veil-CSRF": None}, 403),
     ("a.png", {"Origin": "http://evil.example"}, 403), ("a.png", {"Cookie": None}, 401)],
)  # fmt: skip
def test_unwanted_uploads_are_refused(
    browser: Browser, inputs: InputFiles, name: str, headers: dict[str, str | None], status: int
) -> None:
    assert upload(browser, name, headers=headers).status == status
    assert stored(inputs) == []


def raw_upload(browser: Browser, length: int, sent: bytes) -> socket.socket:
    connection = socket.create_connection(("127.0.0.1", browser.port), timeout=10)
    head = (
        f"POST {UPLOAD} HTTP/1.1\r\nHost: 127.0.0.1:{browser.port}\r\nOrigin: http://127.0.0.1:{browser.port}\r\n"
        f"Cookie: {browser.cookie}\r\nX-Veil-CSRF: {browser.csrf}\r\nX-Veil-Name: a.mp4\r\n"
        f"Content-Type: application/octet-stream\r\nContent-Length: {length}\r\n\r\n"
    )
    connection.sendall(head.encode() + sent)
    return connection


def test_an_interrupted_upload_leaves_nothing(browser: Browser, inputs: InputFiles) -> None:
    with raw_upload(browser, 5000, b"x" * 100):
        wait_for(lambda: stored(inputs) == [".part"])
        assert inputs._arriving
        (folder,) = inputs._folder.iterdir()
        with pytest.raises(Problem):
            inputs.open(f"upload:{folder.name}")  # It cannot be used before it is complete.
    wait_for(lambda: not inputs._arriving and stored(inputs) == [])


def test_a_long_upload_may_last_longer_than_other_requests(
    browser: Browser, inputs: InputFiles, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(server_module, "READ_DEADLINE", 0.6)
    with raw_upload(browser, 60, b"x" * 10) as connection:
        for _ in range(5):
            time.sleep(0.3)
            connection.sendall(b"x" * 10)
        assert b"200 OK" in connection.recv(200)
    with raw_upload(browser, 60, b"x" * 10) as connection:  # But silence ends it.
        assert connection.recv(200) == b""
    wait_for(lambda: not inputs._arriving)
    assert stored(inputs) == ["a.mp4"]


def test_uploads_have_limits(browser: Browser, inputs: InputFiles, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(inputs_module, "MAX_UPLOAD", 100)
    monkeypatch.setattr(inputs_module, "MAX_ALL_UPLOADS", 150)
    assert upload(browser, "a.png", b"x" * 101).status == 413
    assert upload(browser, "a.png", b"").status == 413
    assert upload(browser, "a.png", b"x" * 100).status == 200
    assert upload(browser, "b.png", b"x" * 100).status == 507
    monkeypatch.setattr(inputs_module, "DISK_RESERVE", 10**18)
    assert "disk space" in upload(browser, "c.png", b"x").json["error"]
    assert stored(inputs) == ["a.png"]


def test_old_uploads_are_removed(browser: Browser, inputs: InputFiles) -> None:
    file = upload(browser, "a.png").json["file"]
    inputs.clean_up()
    assert stored(inputs) == ["a.png"]
    os.utime(inputs.open(file["ref"]).path.parent, (1, 1))
    inputs.clean_up()
    assert stored(inputs) == []


# --- Files of other addons ---


def test_gallery_files_are_offered_by_reference(browser: Browser, gallery: GalleryAddon) -> None:
    media = gallery.context.folders("folders")[0]
    for name in ("one.png", "two.mp4", "three.mp3"):
        (media / name).write_bytes(picture(1))
    gallery.index.scan(lambda: None, lambda seen: None)
    assert browser.get("/api/files").json["sources"] == [
        {"id": "gallery", "name": "Gallery", "kinds": ["image", "video", "audio", "subtitle"]},
        {
            "id": "drop",
            "name": "Drop",
            "kinds": [
                "image",
                "video",
                "audio",
                "text",
                "deck",
                "book",
                "ebook",
                "document",
                "table",
                "backup",
                "extension",
                "subtitle",
                "calendar",
                "export",
            ],
        },
        {
            "id": "fetch",
            "name": "Fetch",
            "kinds": [
                "image",
                "video",
                "audio",
                "text",
                "deck",
                "book",
                "ebook",
                "document",
                "table",
                "backup",
                "extension",
                "subtitle",
                "calendar",
            ],
        },
        {"id": "notes", "name": "Notes", "kinds": ["text", "image", "audio"]},
        {"id": "tunes", "name": "Tunes", "kinds": ["audio"]},
        {"id": "books", "name": "Books", "kinds": ["ebook", "book"]},
        {"id": "feeds", "name": "Feeds", "kinds": ["text"]},
        {"id": "docs", "name": "Docs", "kinds": ["text"]},
        {"id": "scan", "name": "Scan", "kinds": ["image"]},
        {"id": "seek", "name": "Seek", "kinds": ["image", "text"]},
        {"id": "folio", "name": "Folio", "kinds": ["book"]},
        {"id": "downloader", "name": "Media Downloader", "kinds": ["video", "audio"]},
    ]
    page = browser.get("/api/files?source=gallery&kinds=image,audio&limit=1").json
    assert page["total"] == 2 and len(page["items"]) == 1
    (sound,) = browser.get("/api/files?source=gallery&kinds=audio").json["items"]
    assert (sound["name"], sound["kind"]) == ("three.mp3", "audio") and str(media) not in str(sound)
    inputs = _inputs(gallery)
    assert inputs.open(sound["ref"]).path == media / "three.mp3"
    with pytest.raises(Problem, match="cannot be used"):
        inputs.open_all([sound["ref"]], ["image"])
    (media / "three.mp3").unlink()
    with pytest.raises(Problem, match="no longer available"):
        inputs.open(sound["ref"])


def _inputs(gallery: GalleryAddon) -> InputFiles:
    return gallery.context._inputs


def test_sound_only_appears_when_asked_for(gallery: GalleryAddon) -> None:
    media = gallery.context.folders("folders")[0]
    (media / "song.mp3").write_bytes(b"x")
    gallery.index.scan(lambda: None, lambda seen: None)
    assert len(gallery.index.find()) == 0
    assert len(gallery.index.find(Choice(kinds=["audio"]))) == 1


@pytest.mark.parametrize(
    "ref", ["", "gallery", "gallery:", "gallery:1", "gallery:../x", "upload:..", "upload:../../x", "unknown:1",
            "/etc/passwd", "file:///etc/passwd", "upload:" + "a" * 32, "upload:" + "a" * 32 + "/../.."],
)  # fmt: skip
def test_made_up_references_open_nothing(inputs: InputFiles, ref: str) -> None:
    with pytest.raises(Problem):
        inputs.open(ref)


@pytest.mark.parametrize("refs", [None, [], "gallery:1", [1], [["x"]], ["upload:x"] * 101])
def test_made_up_lists_are_refused(inputs: InputFiles, refs: Any) -> None:
    with pytest.raises(Problem):
        inputs.open_all(refs, ["image"])


# --- Contract ---


@pytest.mark.parametrize(
    "wrong",
    [{"category": "other"}, {"accepts": Accepts("Do", ("image",))},
     {"accepts": Accepts("Do", ("nonsense",)), "capabilities": Capabilities(input_files=True)}],
)  # fmt: skip
def test_wrong_declarations_are_noticed(wrong: dict[str, Any]) -> None:
    parts = {
        "id": "wrong",
        "name": "Wrong",
        "description": "Wrong.",
        "icon": "x",
        "__module__": __name__,
        **wrong,
    }
    with pytest.raises(ContractError):
        AddonRegistry.migrations([type("Wrong", (Addon,), parts)])


def test_an_addon_only_gets_input_files_if_it_asked(gallery: GalleryAddon) -> None:
    with pytest.raises(ContractError):
        _ = gallery.context.inputs


def test_the_page_learns_categories_and_folders(browser: Browser, gallery: GalleryAddon) -> None:
    reply = browser.get("/api/addons").json
    assert list(reply["categories"]) == ["browse", "devices", "life", "words", "media-tools", "more"]
    assert {addon["category"] for addon in reply["addons"]} <= set(reply["categories"])
    shared = browser.get("/api/shared-folders").json
    assert [folder["name"] for folder in shared["folders"]] == ["media"]
    assert shared["owners"] == [
        {"id": "gallery", "name": "Gallery"},
        {"id": "fetch", "name": "Fetch"},
        {"id": "tunes", "name": "Tunes"},
        {"id": "books", "name": "Books"},
    ]
    assert str(gallery.context.folders("folders")[0]) not in str(shared)
    assert shared["folders"][0]["shown_in"] == {"id": "gallery", "name": "Gallery"}


def test_a_folder_says_where_its_new_files_can_be_seen(
    veil: Application, browser: Browser, gallery: GalleryAddon, tmp_path: Path
) -> None:
    """Fetch shares its folders, too, but it does not show what others put there."""
    (tmp_path / "loads").mkdir()
    settings = veil.addons.addons["fetch"].context.settings
    settings.set("folders", [str(tmp_path / "loads"), str(tmp_path / "media")])
    folders = browser.get("/api/shared-folders").json["folders"]
    assert [(folder["name"], folder["shown_in"]) for folder in folders] == [
        ("media", {"id": "gallery", "name": "Gallery"}),
        ("loads", None),
    ]


def test_files_are_not_found_outside_the_folder(gallery: GalleryAddon, tmp_path: Path) -> None:
    if os.name == "nt":
        pytest.skip("links need special rights on Windows")
    media = gallery.context.folders("folders")[0]
    (media / "a.png").write_bytes(picture(1))
    gallery.index.scan(lambda: None, lambda seen: None)
    (tmp_path / "secret.png").write_bytes(b"secret")
    (media / "a.png").unlink()
    (media / "a.png").symlink_to(tmp_path / "secret.png")
    with pytest.raises(Problem):
        _inputs(gallery).open(f"gallery:{gallery.index.find()[0]}")


def test_a_sent_file_goes_to_an_addon_that_keeps_files(browser: Browser) -> None:
    headers: dict[str, str | None] = {"Content-Type": "application/octet-stream", "X-Veil-Name": "Letter.pdf"}
    sent = browser.send("POST", "/api/files/upload", b"%PDF-1.5 test", headers).json["file"]
    kept = browser.post("/api/files/keep", {"ref": sent["ref"], "keeper": "drop"})
    assert kept.json["name"] == "Letter.pdf"
    assert [file["name"] for file in browser.get("/api/addons/drop/files").json["files"]] == ["Letter.pdf"]
    for ref, keeper in ((sent["ref"], "text"), (sent["ref"], ""), (sent["ref"], "../drop"), ("upload:../../x", "drop"), ("upload:" + "0" * 32, "drop"), ("", "drop")):  # fmt: skip
        assert browser.post("/api/files/keep", {"ref": ref, "keeper": keeper}).status in {400, 404}, (
            ref,
            keeper,
        )
    assert len(browser.get("/api/addons/drop/files").json["files"]) == 1


def test_a_file_is_put_where_it_can_be_shared(browser: Browser, monkeypatch: pytest.MonkeyPatch) -> None:
    headers: dict[str, str | None] = {"Content-Type": "application/octet-stream", "X-Veil-Name": "Letter.pdf"}
    sent = browser.send("POST", "/api/files/upload", b"%PDF-1.5 test", headers).json["file"]
    lent = browser.post("/api/files/lend", {"ref": sent["ref"], "keeper": "drop"}).json
    kept = browser.get("/api/addons/drop/files").json["files"]
    assert [(file["id"], file["name"]) for file in kept] == [(lent["item"], "Letter.pdf")]
    assert lent["name"] == "Letter.pdf"
    # Tools that keep files, but have nothing that somebody could share like this, and made up ones.
    for ref, keeper in ((sent["ref"], "gallery"), (sent["ref"], "notes"), (sent["ref"], "nothing"), ("upload:../../x", "drop"), ("job:1", "drop"), ("", "drop")):  # fmt: skip
        assert browser.post("/api/files/lend", {"ref": ref, "keeper": keeper}).status in {400, 404}, (
            ref,
            keeper,
        )
    monkeypatch.setattr("veil.web.system.MAX_AT_ONCE", 5)
    assert browser.post("/api/files/lend", {"ref": sent["ref"], "keeper": "drop"}).status == 413
    assert len(browser.get("/api/addons/drop/files").json["files"]) == 1


def test_small_files_are_saved_in_a_folder(browser: Browser, gallery: GalleryAddon) -> None:
    """Another addon can save there with one press. Nothing is ever replaced."""
    media = gallery.context.folders("folders")[0]
    folder = browser.get("/api/shared-folders").json["folders"][0]["id"]
    first = upload(browser, "Shot.png", picture(1)).json["file"]["ref"]
    second = upload(browser, "Shot.png", picture(2)).json["file"]["ref"]
    saved = browser.post("/api/files/save", {"refs": [first, second], "folder": folder})
    assert saved.json == {"ok": True, "names": ["Shot.png", "Shot (2).png"], "folder": "media"}
    assert (media / "Veil" / "Shot.png").read_bytes() == picture(1)
    assert (media / "Veil" / "Shot (2).png").read_bytes() == picture(2)
    assert {path.name for path in (media / "Veil").iterdir()} == {"Shot.png", "Shot (2).png"}


def test_saving_refuses_what_is_wrong(
    browser: Browser, gallery: GalleryAddon, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    media = gallery.context.folders("folders")[0]
    folder = browser.get("/api/shared-folders").json["folders"][0]["id"]
    ref = upload(browser, "Shot.png", picture(1)).json["file"]["ref"]

    def save(refs: Any, place: Any) -> int:
        return browser.post("/api/files/save", {"refs": refs, "folder": place}).status

    for refs in ([], None, "x", ["upload:../../x"], ["gallery:1/../2"], [str(tmp_path)], [7]):
        assert 400 <= save(refs, folder) < 500, refs
    for place in ("", "0" * 32, str(tmp_path), "../media", None, 7):
        assert 400 <= save([ref], place) < 500, place
    monkeypatch.setattr("veil.core.shared.has_room", lambda folder, needed: False)
    assert save([ref], folder) == 507
    monkeypatch.undo()
    monkeypatch.setattr("veil.web.system.MAX_SAVED", 1)
    assert save([ref, upload(browser, "Other.png", picture(2)).json["file"]["ref"]], folder) == 413
    monkeypatch.setattr("veil.web.system.MAX_AT_ONCE", 10)
    assert save([ref], folder) == 413
    monkeypatch.undo()
    monkeypatch.setattr("veil.core.shared.MAX_AT_ONCE", 10)
    assert save([ref], folder) == 413
    monkeypatch.undo()
    assert not (media / "Veil").exists() or not list((media / "Veil").iterdir())
    if os.name != "nt":
        (tmp_path / "outside").mkdir()
        if (media / "Veil").exists():
            (media / "Veil").rmdir()
        (media / "Veil").symlink_to(tmp_path / "outside")
        assert save([ref], folder) == 400
        assert not list((tmp_path / "outside").iterdir())


def test_only_a_finished_result_can_be_handed_over(veil: Application, tmp_path: Path) -> None:
    """While a task runs, its file is not complete."""

    def run(job: Job, params: dict[str, Any]) -> dict[str, Any]:
        (job.folder / "Letter.txt").write_text("Hello")
        job.file = "Letter.txt"
        job.pause(30 if params["wait"] else 0)
        return {}

    veil.jobs.register("text", {"write": JobHandler(run=run, parallel=2)})
    done = finish(veil.jobs, veil.jobs.submit("text", "write", {"wait": False}, title="Writing").id)
    waiting = veil.jobs.submit("text", "write", {"wait": True}, title="Writing")
    wait_for(lambda: bool((job := veil.jobs.get(waiting.id)) and job.file))
    inputs = veil.addons.inputs
    assert (inputs.open(f"job:{done.id}").name, inputs.open(f"job:{done.id}").path.read_text()) == (
        "Letter.txt",
        "Hello",
    )
    for wrong in (waiting.id, "", "../x", "0" * 32):
        with pytest.raises(Problem):
            inputs.open(f"job:{wrong}")
    veil.jobs.cancel(waiting.id)
