# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The page of Caption: pictures from anywhere, with their words."""

from __future__ import annotations

import io
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from tests.captions import SAID, Eyes, pretend
from tests.files import picture
from tests.helpers import Browser, finish, wait_for
from tests.household import invite
from tests.test_backup import Again, again, make, prepare  # noqa: F401
from veil.addons.caption import store as caption_store
from veil.addons.caption.addon import CaptionAddon
from veil.addons.gallery.addon import GalleryAddon
from veil.app import Application
from veil.core.captions.store import fingerprint
from veil.core.captions.words import SHORT
from veil.core.job import FAILED, SUCCEEDED
from veil.core.subtitles import Cue
from veil.core.transcription import Transcript

BASE = "/api/addons/caption/"


@pytest.fixture
def eyes(monkeypatch: pytest.MonkeyPatch) -> Eyes:
    return pretend(monkeypatch)


class Page:
    def __init__(self, veil: Application, browser: Browser) -> None:
        addon = veil.addons.addons["caption"]
        assert isinstance(addon, CaptionAddon)
        self.veil, self.browser, self.addon = veil, browser, addon

    def upload(self, name: str, data: bytes) -> str:
        reply = self.browser.send("POST", "/api/files/upload", data, {"Content-Type": "application/octet-stream", "X-Veil-Name": name})  # fmt: skip
        assert reply.status == 200, reply.json
        return str(reply.json["file"]["ref"])

    def add(self, *refs: str) -> Any:
        return finish(self.veil.jobs, self.browser.post(f"{BASE}add", {"files": list(refs)}).json["job"]["id"])  # fmt: skip

    def list(self, search: str = "") -> list[dict[str, Any]]:
        return list(self.browser.get(f"{BASE}pictures?search={search}").json["pictures"])

    def describe(self, *ids: int) -> Any:
        reply = self.browser.post(f"{BASE}captions/write", {"ids": [str(item) for item in ids]})
        return finish(self.veil.jobs, reply.json["job"]["id"])


@pytest.fixture
def page(veil: Application, browser: Browser) -> Page:
    return Page(veil, browser)


def large(color: str = "red") -> bytes:
    file = io.BytesIO()
    Image.effect_noise((2000, 1500), 60).convert("RGB").save(file, "JPEG", comment=color.encode())
    return file.getvalue()


def test_a_picture_of_this_device_is_described(page: Page, eyes: Eyes) -> None:
    job = page.add(page.upload("Sea.jpg", large()))
    assert job.state == SUCCEEDED, job.error
    (number,) = job.result["added"]
    (one,) = page.list()
    assert (one["id"], one["name"], one["text"]) == (number, "Sea.jpg", "")
    shown = page.browser.get(one["picture"])
    with Image.open(io.BytesIO(shown.body)) as small:
        assert max(small.size) == 1024 and shown.headers["Content-Type"] == "image/jpeg"
    assert page.describe(number).state == SUCCEEDED
    assert page.list()[0]["text"] == SAID[SHORT]
    assert page.list("square")[0]["id"] == number and page.list("nothing") == []
    assert "Sea.jpg" in str(page.browser.get("/api/search?text=square").json)


def test_the_same_picture_is_there_only_once(page: Page, eyes: Eyes) -> None:
    data = picture(1)
    first = page.add(page.upload("a.png", data), page.upload("b.png", picture(2))).result["added"]
    second = page.add(page.upload("c.png", data)).result["added"]
    assert second == first[:1] and [one["name"] for one in page.list()] == ["c.png", "b.png"]


def test_the_gallery_knows_the_words_too(page: Page, eyes: Eyes, gallery: GalleryAddon) -> None:
    folder = gallery.context.folders("folders")[0]
    (folder / "wood.png").write_bytes(picture(9))
    finish(page.veil.jobs, gallery.start_scan()["id"])
    media = gallery.context.database.read("SELECT id FROM gallery_media")[0]["id"]
    (number,) = page.add(f"gallery:{media}").result["added"]
    page.describe(number)
    about = page.browser.post("/api/addons/gallery/captions/about", {"id": str(media)}).json
    assert [one["text"] for one in about["captions"]] == [SAID[SHORT]]
    listed = page.browser.post("/api/addons/gallery/browse", {"search": "square"}).json
    assert listed["count"] == 1, "no one had to open it in the Gallery first"


def test_removing_leaves_the_words_with_the_picture(page: Page, eyes: Eyes) -> None:
    ref = page.upload("a.png", picture(1))
    (number,) = page.add(ref).result["added"]
    page.describe(number)
    file = page.addon.pictures.file(number)
    assert file.is_file()
    assert page.browser.post(f"{BASE}remove", {"ids": [number]}).status == 200
    assert not file.exists() and page.list() == []
    assert page.browser.get(f"{BASE}picture/{number}").status == 404
    page.add(page.upload("again.png", picture(1)))
    assert page.list()[0]["text"] == SAID[SHORT]


def test_what_is_no_picture_is_left_out(page: Page) -> None:
    good, bad = page.upload("a.png", picture(1)), page.upload("b.png", b"no picture")
    assert page.add(good, bad).result["failed"] == 1 and len(page.list()) == 1
    assert page.add(bad).state == FAILED
    text = page.upload("a.txt", b"words")
    assert page.browser.post(f"{BASE}add", {"files": [text]}).status == 400
    assert not list((page.addon.context.storage / "pictures").glob(".*"))


def test_there_is_a_limit(page: Page, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(caption_store, "MAX_PICTURES", 1)
    page.add(page.upload("a.png", picture(1)))
    job = page.add(page.upload("b.png", picture(2)))
    assert job.state == FAILED and "Remove some first" in job.error and len(page.list()) == 1


@pytest.mark.parametrize("ids", [None, [], ["1"], [True], "1", [1.5]])
def test_only_numbers_can_be_removed(page: Page, ids: Any) -> None:
    assert page.browser.post(f"{BASE}remove", {"ids": ids}).status == 400


def test_a_restored_page_forgets_pictures_without_a_file(page: Page, tmp_path: Path) -> None:
    kept, lost = page.add(page.upload("a.png", picture(1)), page.upload("b.png", picture(2))).result["added"]
    (tmp_path / "pictures").mkdir()
    (tmp_path / "pictures" / f"{kept}.jpg").write_bytes(b"x")
    CaptionAddon.restored(page.veil.database, tmp_path)
    assert [one["id"] for one in page.list()] == [kept] and lost != kept


def test_the_statistics_only_count(page: Page, eyes: Eyes) -> None:
    assert page.addon.figures() is None
    (number,) = page.add(page.upload("a.png", picture(1))).result["added"]
    page.describe(number)
    figures = page.addon.figures()
    assert figures and [item.value for item in figures.numbers] == ["1", "1"]
    assert SAID[SHORT] not in str(figures)


def test_nobody_else_in_the_household_sees_words(page: Page, eyes: Eyes) -> None:
    (number,) = page.add(page.upload("a.png", picture(1))).result["added"]
    page.describe(number)
    anna = invite(page.veil, page.browser, "Anna")
    assert anna.browser.get(f"{BASE}pictures").json == {"ok": True, "pictures": [], "total": 0}
    assert anna.browser.get(f"{BASE}picture/{number}").status == 404
    assert anna.browser.post(f"{BASE}captions/about", {"id": str(number)}).status == 404
    # The same picture is a new one for her.
    ref = Page.upload(Page(page.veil, anna.browser), "mine.png", picture(1))
    job = anna.browser.post(f"{BASE}add", {"files": [ref]}).json["job"]["id"]
    wait_for(lambda: anna.browser.get(f"{BASE}pictures").json["total"] == 1)
    assert job and anna.browser.get(f"{BASE}pictures").json["pictures"][0]["text"] == ""


@pytest.mark.parametrize("files", [["caption/pictures"], []], ids=["with pictures", "without"])
def test_words_come_back_from_a_backup(
    page: Page,
    eyes: Eyes,
    tmp_path: Path,
    again: Again,  # noqa: F811 - the fixture above
    files: list[str],
) -> None:
    (number,) = page.add(page.upload("a.png", picture(1))).result["added"]
    page.describe(number)
    path = make(page.browser, page.veil, tmp_path / "a.veil", files=files)
    page.browser.post(
        f"{BASE}captions/save", {"id": str(number), "style": SHORT, "language": "en", "text": ""}
    )
    page.browser.post(f"{BASE}remove", {"ids": [number]})
    assert prepare(page.browser, page.veil, path).state == SUCCEEDED
    page.veil.backups.apply()
    new = again(page.veil)
    addon = new.addons.addons["caption"]
    assert isinstance(addon, CaptionAddon)
    rows, _ = addon.pictures.list((), lambda word: (), 0, 9)
    assert [row["name"] for row in rows] == (["a.png"] if files else [])
    print_ = fingerprint_of(tmp_path, picture(1))
    assert [one["text"] for one in new.addons.captions.store.all(print_)] == [SAID[SHORT]]


def fingerprint_of(folder: Path, data: bytes) -> str:
    (folder / "same.png").write_bytes(data)
    return fingerprint(folder / "same.png")


def test_the_statistics_count_the_videos_with_subtitles(page: Page) -> None:
    spoken = page.addon.context.captions.spoken
    spoken.write("one", Transcript((Cue(0, 1000, "Hello."),), "en"), "Fast")
    spoken.write("one", Transcript((Cue(0, 1000, "Hola."),), "es"), "Translation", "es")
    spoken.write("two", Transcript((), ""), "Fast")  # Nobody speaks there.
    figures = page.addon.figures()
    assert figures and [(item.label, item.value) for item in figures.numbers] == [
        ("Videos with subtitles", "1")
    ]
    today = date.today()
    assert sum(page.addon.measured("spoken", today - timedelta(days=1), today).values()) == 2
    shown = {item.label: item.value for item in page.addon.insight(today, today).numbers}
    assert (shown["Videos with subtitles"], shown["Translated subtitles"]) == ("1", "1")
