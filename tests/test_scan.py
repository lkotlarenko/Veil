# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Scan: documents, their pages, and pictures from other devices."""

from __future__ import annotations

import io
import json
import shutil
import threading
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest
from PIL import ExifTags, Image

from tests.helpers import Browser
from veil.addons.scan import addon as scan_addon
from veil.addons.scan import store
from veil.addons.scan.addon import ScanAddon
from veil.addons.scan.recipe import read_recipe
from veil.app import Application
from veil.core.contract import Addon
from veil.core.errors import Problem
from veil.core.jobs import DISK_RESERVE
from veil.core.media import arriving

RECIPE = {"corners": [[0, 0], [1, 0], [1, 1], [0.1, 0.9]], "look": "black", "turn": 1}


def photo(size: tuple[int, int] = (300, 400), color: str = "white", *, place: bool = False) -> bytes:
    file = io.BytesIO()
    exif = Image.Exif()
    if place:
        exif[ExifTags.Base.Model] = "Secret Phone"
        exif.get_ifd(ExifTags.IFD.GPSInfo)[ExifTags.GPS.GPSLatitude] = (52.0, 31.0, 0.0)
    Image.new("RGB", size, color).save(file, "JPEG", exif=exif)
    return file.getvalue()


class Desk:
    def __init__(self, veil: Application, browser: Browser) -> None:
        addon: Addon = veil.addons.addons["scan"]
        assert isinstance(addon, ScanAddon)
        self.veil, self.browser, self.addon = veil, browser, addon

    def get(self, path: str) -> Any:
        return self.browser.get(f"/api/addons/scan/{path}")

    def post(self, path: str, **data: Any) -> Any:
        return self.browser.post(f"/api/addons/scan/{path}", data)

    def send(self, path: str, data: bytes) -> Any:
        return self.browser.send(
            "POST", f"/api/addons/scan/{path}", data, {"Content-Type": "application/octet-stream"}
        )

    def document(self, name: str = "Letter") -> int:
        return int(self.post("create", name=name).json["document"]["id"])

    def add(self, document: int, data: bytes | None = None) -> dict[str, Any]:
        reply = self.send(f"photo?document={document}", photo() if data is None else data)
        assert reply.status == 200, reply.json
        return dict(reply.json["page"])

    def finish(self, page: int, version: int = 0, recipe: Any = None, data: bytes | None = None) -> Any:
        text = quote(json.dumps(recipe or RECIPE))
        return self.send(f"result?page={page}&version={version}&recipe={text}", photo((200, 280), "black") if data is None else data)  # fmt: skip

    def pages(self, document: int) -> list[int]:
        return [page["id"] for page in self.get(f"document?id={document}").json["pages"]]

    def files(self) -> set[str]:
        folder = self.addon.context.storage / "pages"
        return {
            str(path.relative_to(folder)).replace("\\", "/") for path in folder.rglob("*") if path.is_file()
        }


@pytest.fixture
def desk(veil: Application, browser: Browser) -> Desk:
    return Desk(veil, browser)


def test_a_photo_becomes_a_page_and_can_be_changed_later(desk: Desk) -> None:
    document = desk.document("  Letter \n from  school ")
    page = desk.add(document)
    assert (page["version"], page["recipe"]) == (0, None)
    before = desk.browser.get(page["addresses"]["page"])
    assert before.headers["Content-Type"] == "image/jpeg"
    assert Image.open(io.BytesIO(before.body)).size == (300, 400)  # Without a result, the photo is shown.
    done = desk.finish(page["id"]).json["page"]
    assert (done["version"], done["recipe"]) == (1, RECIPE)
    assert Image.open(io.BytesIO(desk.browser.get(done["addresses"]["page"]).body)).size == (200, 280)
    assert Image.open(io.BytesIO(desk.browser.get(done["addresses"]["photo"]).body)).size == (300, 400)
    assert desk.browser.get(done["addresses"]["small"]).headers["Content-Type"] == "image/webp"
    again = desk.finish(page["id"], 1, {**RECIPE, "look": "photo"}, photo((100, 100)))
    assert again.json["page"]["version"] == 2
    assert desk.files() == {f"{page['id']}/{name}" for name in ("photo.jpg", "photo-small.webp", "page-2.jpg", "page-2-small.webp")}  # fmt: skip
    (listed,) = desk.get("documents").json["documents"]
    assert (listed["name"], listed["pages"]) == ("Letter from school", 1)
    assert listed["cover"] == again.json["page"]["addresses"]["small"]


def test_two_devices_do_not_overwrite_each_other(desk: Desk) -> None:
    page = desk.add(desk.document())["id"]
    results: list[int] = []
    threads = [threading.Thread(target=lambda: results.append(desk.finish(page).status)) for _ in range(3)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(results) == [200, 409, 409]
    assert desk.finish(page).json["code"] == "changed"


def test_pages_are_sorted_and_deleted_with_their_files(desk: Desk) -> None:
    document, other = desk.document(), desk.document("Other")
    pages = [desk.add(document)["id"] for _ in range(3)]
    left = desk.add(other)["id"]
    assert desk.pages(document) == pages
    turned = [pages[2], pages[0], pages[1]]
    assert [page["id"] for page in desk.post("order", id=document, pages=turned).json["pages"]] == turned
    for wrong in (
        pages[:2],
        [*pages, left],
        [pages[0]] * 3,
        "123",
        None,
        [str(page) for page in pages],
        [True, 2, 3],
    ):
        assert desk.post("order", id=document, pages=wrong).status in {400, 409}, wrong
    assert desk.pages(document) == turned
    assert desk.post("remove-page", id=pages[0]).status == 200
    assert desk.pages(document) == [pages[2], pages[1]]
    assert desk.post("remove", ids=[document]).status == 200
    assert desk.get(f"document?id={document}").status == 404
    assert {name.split("/")[0] for name in desk.files()} == {str(left)}
    for wrong in ([], None, ["1"], [True], [1.5], [1] * 2001):
        assert desk.post("remove", ids=wrong).status == 400, wrong


def test_pictures_lose_the_place_and_the_camera(desk: Desk) -> None:
    given = photo(place=True)
    assert b"Secret Phone" in given
    page = desk.add(desk.document(), given)
    desk.finish(page["id"], data=given)
    for path in (desk.addon.context.storage / "pages").rglob("*.*"):
        assert b"Secret Phone" not in path.read_bytes()
        assert not Image.open(io.BytesIO(path.read_bytes())).getexif(), path.name


@pytest.mark.parametrize(
    "data", [b"", b"no picture", b"<svg xmlns='http://www.w3.org/2000/svg'/>", photo()[:200], b"%PDF-1.7"]
)
def test_only_pictures_are_taken(desk: Desk, data: bytes) -> None:
    document = desk.document()
    assert desk.send(f"photo?document={document}", data).status in {400, 411, 413, 422}
    assert desk.pages(document) == [] and desk.files() == set()
    page = desk.add(document)["id"]
    assert desk.finish(page, data=data or b" ").status >= 400
    assert desk.get(f"page?id={page}").json["page"]["version"] == 0
    assert list(desk.addon.arrivals.folder.iterdir()) == []


@pytest.mark.parametrize("recipe", [
    {}, [], None, 5, {**RECIPE, "look": "other"}, {**RECIPE, "turn": 4}, {**RECIPE, "turn": -1}, {**RECIPE, "turn": True}, {**RECIPE, "turn": 1.0},
    {**RECIPE, "corners": [[0, 0]] * 3}, {**RECIPE, "corners": [[0, 0, 0]] * 4}, {**RECIPE, "corners": [[0, 2]] * 4},
    {**RECIPE, "corners": [["0", 0]] * 4}, {**RECIPE, "corners": [[True, 0]] * 4}, {**RECIPE, "corners": 7}, {**RECIPE, "corners": [None] * 4},
])  # fmt: skip
def test_a_recipe_is_checked(recipe: Any) -> None:
    with pytest.raises(Problem):
        read_recipe(json.dumps(recipe))


@pytest.mark.parametrize("text", ["", "{", "NaN", "[" * 900, json.dumps({**RECIPE, "corners": [[0, 0]] * 4}).replace("0", "NaN", 1), json.dumps(RECIPE).replace("0.9", "1e999")])  # fmt: skip
def test_a_broken_recipe_is_refused(text: str) -> None:
    with pytest.raises(Problem):
        read_recipe(text)


def test_a_recipe_keeps_nothing_else() -> None:
    assert json.loads(read_recipe(json.dumps({**RECIPE, "more": "x" * 100}))) == RECIPE


@pytest.mark.parametrize("path", [
    "picture/1?what=../veil.db", "picture/..%2F..%2Fveil.db?what=page", "picture/1%2F..%2F2?what=page", "picture/%D9%A1?what=page",
    "picture/99?what=page", "picture/1", "picture/" + "9" * 40 + "?what=page", "picture/-1?what=page", "document?id=99", "document", "page?id=x",
])  # fmt: skip
def test_only_pictures_of_pages_are_shown(desk: Desk, path: str) -> None:
    desk.add(desk.document())
    assert desk.get(path).status == 404


def test_limits(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(store, "MAX_PAGES", 2)
    monkeypatch.setattr(scan_addon, "MAX_PAGES", 2)
    monkeypatch.setattr(store, "MAX_DOCUMENTS", 2)
    document, full = desk.document(), desk.document()
    assert desk.post("create", name="Third").status == 507
    page = desk.add(full)["id"]
    desk.add(full)
    assert desk.send(f"photo?document={full}", photo()).status == 507
    assert desk.post("bring", document=full, files=[f"scan:{page}"]).status == 507
    assert desk.send("photo?document=99", photo()).status == 404
    monkeypatch.setattr(arriving, "MAX_PHOTO", 100)
    assert desk.send(f"photo?document={document}", photo()).status == 413


def test_the_disk_never_gets_full(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    document = desk.document()
    page = desk.add(document)["id"]
    real = shutil.disk_usage(desk.addon.arrivals.folder)
    monkeypatch.setattr(shutil, "disk_usage", lambda path: real._replace(free=DISK_RESERVE + 100))
    assert desk.send(f"photo?document={document}", photo()).status == 507
    assert desk.finish(page).status == 507
    assert desk.post("bring", document=document, files=[f"scan:{page}"]).status == 507
    monkeypatch.undo()
    assert [desk.send(f"photo?document={document}", photo()).status for _ in range(6)] == [200] * 6


def test_only_a_few_pictures_arrive_at_once(desk: Desk) -> None:
    document = desk.document()
    for _ in range(arriving.MAX_ARRIVING):
        desk.addon.arrivals.take_place()
    assert desk.send(f"photo?document={document}", photo()).status == 503
    for _ in range(arriving.MAX_ARRIVING):
        desk.addon.arrivals.leave_place()
    desk.add(document)


def test_what_an_interruption_left_is_removed(desk: Desk) -> None:
    page = desk.add(desk.document())["id"]
    folder = desk.addon.context.storage / "pages"
    for name in ("new-1234", "999"):
        (folder / name).mkdir()
        (folder / name / "photo.jpg").write_bytes(b"x")
    store.ScanStore(desk.addon.context.database, desk.addon.context.storage, lambda: None)
    assert [path.name for path in folder.iterdir()] == [str(page)]


def test_other_addons_use_the_pages(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    letter, receipt = desk.document("Letter: 1/2"), desk.document("Receipt")
    pages = [desk.add(letter)["id"] for _ in range(3)]
    desk.finish(pages[1])
    (last,) = [desk.add(receipt)["id"]]
    found = desk.browser.get("/api/files?source=scan&kinds=image&limit=2&from=1").json
    names = [item["name"] for item in found["items"]]
    assert found["total"] == 4 and names == ["Letter  1 2, page 1.jpg", "Letter  1 2, page 2.jpg"]
    assert (
        desk.browser.get("/api/files?source=scan&kinds=image&search=receipt").json["items"][0]["ref"]
        == f"scan:{last}"
    )
    assert desk.browser.get("/api/files?source=scan&kinds=video").json.get("total", 0) == 0
    offered = desk.addon.locate_file(str(pages[1]))
    assert offered is not None and offered.name == "Letter  1 2, page 2.jpg"
    assert Image.open(io.BytesIO(offered.path.read_bytes())).size == (200, 280)
    for wrong in ("0", "x", "../1", "9" * 30, "١"):
        assert desk.addon.locate_file(wrong) is None
    brought = desk.post("bring", document=receipt, files=[f"scan:{pages[1]}"])
    assert [page["recipe"] for page in brought.json["pages"]] == [None, None]


def test_everything_is_gone_after_a_stop_in_the_middle(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    """A full disk, or a computer that is switched off, never leaves a page without its photo."""
    document = desk.document()

    def broken(path: Path, data: bytes) -> None:
        if path.name.endswith(".webp"):
            raise OSError("full")
        path.write_bytes(data)

    monkeypatch.setattr(store, "write_private", broken)
    with pytest.raises(OSError, match="full"):
        desk.addon.store.add(document, store.Pictures(b"a", b"b"))
    assert desk.pages(document) == [] and desk.files() == set()
