# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Pictures in Notes: what goes in, who sees it, and when it disappears."""

from __future__ import annotations

import io
import shutil
import stat
import sys
from pathlib import Path
from typing import Any

import pytest
from PIL import ExifTags, Image

from tests.animations import DELAYS, difference, drawn, gif, gif_frame, moving, pictures_in
from tests.helpers import Browser
from veil.addons.notes import attached, images
from veil.addons.notes.addon import NotesAddon
from veil.app import Application
from veil.core.contract import Addon
from veil.core.database import Database
from veil.core.jobs import DISK_RESERVE
from veil.core.media import arriving
from veil.security.files import write_private

API = "/api/addons/notes/"


def picture(form: str = "PNG", size: tuple[int, int] = (60, 40), **options: Any) -> bytes:
    file = io.BytesIO()
    mode = "RGBA" if form in {"PNG", "WEBP"} else "RGB"
    Image.new(mode, size, options.pop("color", "red")).save(file, form, **options)
    return file.getvalue()


class Desk:
    def __init__(self, veil: Application, browser: Browser) -> None:
        addon: Addon = veil.addons.addons["notes"]
        assert isinstance(addon, NotesAddon)
        self.veil, self.browser, self.addon = veil, browser, addon

    def send(self, data: bytes, query: str = "name=Shot.png", browser: Browser | None = None) -> Any:
        return (browser or self.browser).send(
            "POST", f"{API}picture?{query}", data, {"Content-Type": "application/octet-stream"}
        )

    def add(self, data: bytes | None = None, query: str = "name=Shot.png") -> dict[str, Any]:
        reply = self.send(picture() if data is None else data, query)
        assert reply.status == 200, reply.json
        return dict(reply.json["picture"])

    def note(self, body: str, **data: Any) -> dict[str, Any]:
        reply = self.browser.post(f"{API}save", {"body": body, **data})
        assert reply.status == 200, reply.json
        return dict(reply.json["note"])

    def clips(self) -> list[dict[str, Any]]:
        return list(self.browser.get(f"{API}clips").json["clips"])

    def there(self) -> set[str]:
        """Pictures on the disk. They have to be the same as in the database."""
        found = {entry.name for entry in self.addon.images._folder.iterdir()}
        assert found == {row["id"] for row in self.veil.database.read("SELECT id FROM notes_images")}
        return found

    def later(self, seconds: float) -> None:
        self.veil.database.write("UPDATE notes_images SET loose = loose - ?", seconds)
        self.addon.images.tidy()


@pytest.fixture
def desk(veil: Application, browser: Browser) -> Desk:
    return Desk(veil, browser)


def shown(image: dict[str, Any]) -> str:
    return f"![{image['name']}](image:{image['id']})"


# --- What goes in ---


@pytest.mark.parametrize(("form", "ending", "kind"), [
    ("PNG", ".png", "image/png"), ("BMP", ".png", "image/png"), ("JPEG", ".jpg", "image/jpeg"), ("WEBP", ".webp", "image/webp"), ("GIF", ".jpg", "image/jpeg"),
])  # fmt: skip
def test_a_picture_is_written_again(desk: Desk, form: str, ending: str, kind: str) -> None:
    image = desk.add(picture(form) + b"<script>alert(1)</script>PK\x03\x04", "name=My%20shot.png")
    assert (image["name"], image["file"], image["width"], image["height"]) == (
        "My shot",
        f"My shot{ending}",
        60,
        40,
    )
    reply = desk.browser.get(image["full"])
    assert reply.headers["Content-Type"] == kind and reply.headers["X-Content-Type-Options"] == "nosniff"
    assert "Content-Security-Policy" in reply.headers and "attachment" not in reply.headers.get(
        "Content-Disposition", ""
    )
    assert b"script" not in reply.body and b"PK\x03\x04" not in reply.body
    with Image.open(io.BytesIO(reply.body)) as read:
        assert read.size == (60, 40)
    assert desk.browser.get(image["small"]).headers["Content-Type"] == "image/webp"
    assert "attachment" in desk.browser.get(image["download"]).headers["Content-Disposition"]


def test_the_details_of_a_photo_are_removed(desk: Desk) -> None:
    exif = Image.Exif()
    exif[ExifTags.Base.Model] = "Secret Phone"
    exif.get_ifd(ExifTags.IFD.GPSInfo)[ExifTags.GPS.GPSLatitude] = (52.0, 31.0, 0.0)
    image = desk.add(picture("JPEG", exif=exif))
    for path in (desk.addon.images._folder / image["id"]).iterdir():
        assert b"Secret Phone" not in path.read_bytes() and b"Exif" not in path.read_bytes()


@pytest.mark.parametrize("data", [
    b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>", b"<!doctype html><p>Hello", b"%PDF-1.7\n", b"GIF89a", b"\x89PNG\r\n\x1a\n" + b"\0" * 500,
    b"\xff\xd8\xff" + b"x" * 5000, b"MZ" + b"\0" * 100, b"x", picture()[:60],
])  # fmt: skip
def test_what_is_no_picture_is_refused(desk: Desk, data: bytes) -> None:
    reply = desk.send(data, "name=a.png&share=1")
    assert reply.status == 400 and "could not be read" in reply.json["error"]
    assert desk.there() == set() and desk.clips() == [] and list(desk.addon.arrivals.folder.iterdir()) == []


@pytest.mark.parametrize(
    ("form", "ending"), [("GIF", ".gif"), ("WEBP", ".webp"), ("PNG", ".png"), ("AVIF", ".webp")]
)
def test_moving_pictures_keep_moving(desk: Desk, form: str, ending: str) -> None:
    data = moving(form, plays=0 if form == "AVIF" else 3) + (b"<script>" if form == "GIF" else b"")
    image = desk.add(data, "name=Ball.gif&share=1")
    assert (image["moving"], image["file"], image["width"], image["height"]) == (
        True,
        f"Ball{ending}",
        121,
        80,
    )
    reply = desk.browser.get(image["full"])
    assert reply.headers["Content-Type"] == f"image/{ending[1:]}" and b"<script>" not in reply.body
    frames, times = pictures_in(reply.body)
    assert tuple(times) == DELAYS and (form == "AVIF" or difference(frames, drawn()) < 90)
    assert len(pictures_in(desk.browser.get(image["small"]).body)[0]) == 1
    assert desk.clips()[0]["image"]["moving"] is True and desk.add()["moving"] is False
    # Another tool gets the same file.
    reply = desk.browser.post("/api/addons/converter/look", {"files": [f"notes:image-{image['id']}"]})
    assert reply.json["moving"] == [f"notes:image-{image['id']}"]


def test_nothing_hidden_stays_in_a_moving_picture(desk: Desk) -> None:
    exif = Image.Exif()
    exif[ExifTags.Base.Model] = "Secret Phone"
    for data in (
        moving("WEBP", exif=exif, xmp=b"Secret Place"),
        moving("PNG", exif=exif),
        moving("GIF", comment=b"Secret"),
    ):
        assert b"Secret" in data
        image = desk.add(data)
        for path in (desk.addon.images._folder / image["id"]).iterdir():
            assert b"Secret" not in path.read_bytes()


def test_a_long_moving_picture_becomes_smaller_or_is_explained(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    with monkeypatch.context() as patch:
        patch.setattr(images, "MOVING_POINTS", 121 * 80 * 10 // 4)
        image = desk.add(moving("GIF"))
        assert (image["width"], image["height"]) == (60, 40)
    with monkeypatch.context() as patch:
        noise = [Image.effect_noise((200, 160), 90).convert("RGBA") for _ in range(3)]
        usual = desk.add(moving("WEBP", noise, [50] * 3))
        size = desk.addon.images.file(desk.addon.images.get(usual["id"])).stat().st_size
        patch.setattr(images, "MAX_KEPT", size - 1)
        image = desk.add(moving("WEBP", noise, [50] * 3))
        assert (image["width"], image["height"]) == (120, 96) and usual["width"] == 200
        patch.setattr(images, "MAX_KEPT", 100)
        reply = desk.send(moving("GIF"))
        assert reply.status == 400 and "too large for Notes" in reply.json["error"]
    with monkeypatch.context() as patch:
        patch.setattr(images, "MOVING_SOURCE", 1000)
        assert "too large for Notes" in desk.send(moving("GIF")).json["error"]
    assert len(desk.there()) == 3


@pytest.mark.parametrize(
    "data",
    [
        gif(65535, 65535, [gif_frame()] * 3),
        gif(8, 8, [gif_frame()] * 6000),
        moving("GIF")[:-150],
        moving("WEBP")[:-100],
    ],
)
def test_bad_moving_pictures_leave_nothing(desk: Desk, data: bytes) -> None:
    reply = desk.send(data, "name=a.gif&share=1")
    assert reply.status == 400 and "moving picture" in reply.json["error"]
    assert desk.there() == set() and desk.clips() == [] and list(desk.addon.arrivals.folder.iterdir()) == []


def test_a_huge_picture_becomes_smaller(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(images, "EDGE", 50)
    monkeypatch.setattr(images, "MAX_KEPT", 100)
    image = desk.add(picture(size=(200, 100)))
    assert (image["width"], image["height"], image["file"]) == (50, 25, "Shot.jpg")


def test_there_is_an_end(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    desk.add()
    with monkeypatch.context() as patch:
        patch.setattr(images, "MAX_IMAGES", 1)
        assert desk.send(picture()).status == 507
    with monkeypatch.context() as patch:
        patch.setattr(images, "MAX_ALL", 10)
        assert desk.send(picture()).status == 507
    with monkeypatch.context() as patch:
        patch.setattr(arriving, "MAX_PHOTO", 100)
        assert desk.send(picture(size=(300, 300))).status == 413
    real = shutil.disk_usage(desk.addon.arrivals.folder)
    with monkeypatch.context() as patch:
        patch.setattr(shutil, "disk_usage", lambda path: real._replace(free=DISK_RESERVE + 10))
        assert desk.send(picture()).status == 507
    assert len(desk.there()) == 1 and desk.send(picture()).status == 200


@pytest.mark.parametrize(
    "name",
    ["../../evil.png", "a](javascript:alert(1)).png", "C:\\x\\y.png", "\x00.png", "", ".png", "x" * 500],
)
def test_a_name_is_only_a_name(desk: Desk, name: str) -> None:
    from urllib.parse import quote

    image = desk.add(query=f"name={quote(name)}")
    assert not set(image["name"]) & set("[]()/\\:`!\0") and 0 < len(image["name"]) <= 80
    (path,) = [entry for entry in (desk.addon.images._folder / image["id"]).iterdir() if entry.stem == "full"]
    assert path.parent.parent == desk.addon.images._folder


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has other rights")
def test_only_the_owner_can_read_the_files(desk: Desk) -> None:
    image = desk.add()
    folder = desk.addon.images._folder / image["id"]
    assert stat.S_IMODE(folder.stat().st_mode) == 0o700
    assert {stat.S_IMODE(path.stat().st_mode) for path in folder.iterdir()} == {0o600}


def test_nobody_sees_a_picture_without_a_login(desk: Desk, server: Browser) -> None:
    image = desk.add()
    stranger = Browser(server.port)
    assert stranger.get(image["full"]).status == 401
    assert desk.send(picture(), browser=stranger).status in {401, 403}


@pytest.mark.parametrize(
    "image_id", ["..", "%2e%2e", "0" * 32, "a", "A" * 32, "..%2f..%2fveil.db", "0" * 5000]
)
def test_only_own_pictures_can_be_asked_for(desk: Desk, image_id: str) -> None:
    desk.add()
    assert desk.browser.get(f"{API}picture/{image_id}").status in {400, 404, 414}
    assert desk.addon.locate_file(f"image-{image_id}") is None


# --- Shared pictures ---


def test_a_shared_picture_is_there_for_every_device(desk: Desk) -> None:
    image = desk.add(query="name=a.png&share=1")
    (clip,) = desk.clips()
    assert clip["text"] == "" and clip["image"] == image
    desk.browser.post(f"{API}unshare", {"id": clip["id"]})
    assert desk.clips() == [] and desk.there() == set()


def test_a_picture_stays_while_something_shows_it(desk: Desk) -> None:
    image = desk.add(query="name=a.png&share=1")
    note = desk.note(shown(image))
    desk.browser.post(f"{API}unshare", {"all": True})
    assert desk.there() == {image["id"]}
    second = desk.note(f"Again {shown(image)} and {shown(image)}")
    desk.browser.post(f"{API}remove", {"ids": [note["id"]]})
    assert desk.there() == {image["id"]}
    desk.browser.post(f"{API}remove", {"ids": [second["id"]]})
    assert desk.there() == set()


def test_shared_pictures_disappear_with_their_time(desk: Desk) -> None:
    reply = desk.browser.post("/api/settings", {"addon": "notes", "values": {"keep": "1 hour"}})
    assert reply.status == 200
    desk.add(query="name=a.png&share=1")
    desk.veil.database.write("UPDATE notes_clips SET expires = 5")
    desk.addon.clips.time_has_come()
    assert desk.clips() == [] and desk.there() == set()


def test_the_oldest_shared_picture_makes_room(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("veil.addons.notes.clips.MAX_CLIPS", 2)
    first, second, third = (desk.add(query=f"name={name}&share=1")["id"] for name in "abc")
    assert [clip["image"]["id"] for clip in desk.clips()] == [third, second] and desk.there() == {
        second,
        third,
    }
    assert first not in desk.there()


# --- Pictures in notes ---


def test_a_picture_that_was_taken_out_waits_a_day(desk: Desk) -> None:
    image = desk.add()
    note = desk.note(f"Look: {shown(image)}")
    note = desk.note("Look:", id=note["id"], version=note["version"])
    desk.later(attached.GRACE - 60)
    assert desk.there() == {image["id"]}
    note = desk.note(shown(image), id=note["id"], version=note["version"])
    desk.later(attached.GRACE + 60)
    assert desk.there() == {image["id"]}, "it is shown again"
    desk.note("", id=note["id"], version=note["version"])
    desk.later(attached.GRACE + 60)
    assert desk.there() == set()


def test_a_picture_that_never_got_a_note_is_deleted(desk: Desk) -> None:
    desk.add()
    desk.later(attached.GRACE - 60)
    assert len(desk.there()) == 1
    desk.later(120)
    assert desk.there() == set()


def test_a_note_can_only_show_what_is_there(desk: Desk) -> None:
    note = desk.note(f"![x](image:{'0' * 32}) ![y](image:../../a)")
    assert desk.veil.database.read("SELECT * FROM notes_shown") == []
    desk.browser.post(f"{API}remove", {"ids": [note["id"]]})


def test_the_id_of_a_picture_is_never_text(desk: Desk) -> None:
    image = desk.add(query="name=Kitchen.png")
    note = desk.note(f"Before {shown(image)} after")
    (row,) = desk.browser.get(f"{API}list?search=kitchen").json["notes"]
    assert row["excerpt"] == "Before Kitchen after"
    assert desk.browser.get(f"{API}list?search={image['id'][:12]}").json["notes"] == []
    found = desk.addon.locate_file(str(note["id"]))
    assert found and found.path.read_text() == "Before Kitchen after"


# --- Other addons, a restart and a backup ---


def test_other_addons_find_pictures_behind_the_notes(desk: Desk) -> None:
    for number in range(3):
        desk.note(f"Note {number}")
    ids = [desk.add(query=f"name=p{number}.png&share=1")["id"] for number in range(3)]
    desk.add(query="name=loose.png")
    names: list[str] = []
    for start in range(0, 8, 2):
        page = desk.addon.find_files("", ("text", "image"), start, 2)
        assert page.total == 6
        names += [item["name"] for item in page.items]
    assert names == ["Note 2.md", "Note 1.md", "Note 0.md", "p2.png", "p1.png", "p0.png"]
    page = desk.addon.find_files("P1", ("image",), 0, 10)
    assert [(item["id"], item["kind"]) for item in page.items] == [
        (f"image-{ids[1]}", "image")
    ] and page.total == 1
    found = desk.addon.locate_file(f"image-{ids[1]}")
    assert found and found.name == "p1.png" and found.path.is_file()


def test_pictures_come_from_other_addons(desk: Desk) -> None:
    image = desk.add(query="name=First.png&share=1")
    reply = desk.browser.post(
        f"{API}bring-pictures", {"files": [f"notes:image-{image['id']}"], "share": True}
    )
    assert reply.status == 200, reply.json
    assert [item["name"] for item in reply.json["pictures"]] == ["First"] and len(desk.clips()) == 2
    for wrong in ([], ["notes:1"], ["x"], "a", [f"notes:image-{image['id']}"] * 3 + ["notes:image-0"]):
        assert desk.browser.post(f"{API}bring-pictures", {"files": wrong}).status == 400


def test_only_some_pictures_at_once_and_no_other_files(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    headers: dict[str, str | None] = {"Content-Type": "application/octet-stream"}
    refs = [
        desk.browser.send("POST", "/api/files/upload", data, {**headers, "X-Veil-Name": name}).json["file"][
            "ref"
        ]
        for name, data in (("a.png", picture()), ("b.png", picture(color="blue")), ("c.txt", b"text"))
    ]
    monkeypatch.setattr("veil.addons.notes.addon.MAX_BROUGHT", 1)
    assert desk.browser.post(f"{API}bring-pictures", {"files": refs[:2]}).status == 400
    refused = desk.browser.post(f"{API}bring-pictures", {"files": refs[2:]})
    assert refused.status == 400 and "cannot be used here" in refused.json["error"]
    assert desk.there() == set()
    assert desk.browser.post(f"{API}bring-pictures", {"files": refs[:1]}).status == 200


def test_nothing_stays_of_a_picture_that_could_not_be_kept(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(images, "has_room", lambda folder, needed: False)
    assert desk.send(picture()).status == 507
    monkeypatch.undo()

    def full(path: Path, data: bytes) -> None:
        if path.name == "small.webp":
            raise OSError(28, "No space left on device")
        write_private(path, data)

    monkeypatch.setattr(images, "write_private", full)
    assert desk.send(picture()).status >= 500
    assert desk.there() == set()


def test_leftovers_are_removed_at_the_start(desk: Desk) -> None:
    image = desk.add(query="name=a.png&share=1")
    folder = desk.addon.images._folder
    (folder / ("b" * 32)).mkdir()
    (folder / "notes.txt").write_text("mine")
    (folder / "Holiday").mkdir()
    (folder / "new-abc").mkdir()
    images.ImageStore(desk.veil.database, folder, desk.addon.workers, desk.addon.animated)
    assert {entry.name for entry in folder.iterdir()} == {image["id"], "notes.txt", "Holiday"}


def test_a_restored_note_says_that_its_picture_is_missing(desk: Desk, tmp_path: Path) -> None:
    kept, lost = desk.add(query="name=a.png&share=1"), desk.add(query="name=b.png&share=1")
    desk.note(f"{shown(kept)} {shown(lost)}")
    database: Database = desk.veil.database
    (tmp_path / "images" / kept["id"]).mkdir(parents=True)
    NotesAddon.restored(database, tmp_path)
    assert [clip["image"]["id"] for clip in desk.clips()] == [kept["id"]]
    assert [row["image"] for row in database.read("SELECT image FROM notes_shown")] == [kept["id"]]
    assert lost["id"] in desk.browser.get(f"{API}note?id=1").json["note"]["body"]


def test_old_shared_texts_stay_after_the_update(desk: Desk) -> None:
    desk.browser.post(f"{API}share", {"text": "Hello"})
    desk.browser.post(f"{API}share", {"text": "Hello"})
    (clip,) = desk.clips()
    assert clip["text"] == "Hello" and clip["image"] is None
