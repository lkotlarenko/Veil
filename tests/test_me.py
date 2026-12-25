# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What people decide about themselves: name, colour, picture."""

from __future__ import annotations

import base64
import io
from pathlib import Path

import pytest
from PIL import Image

from tests.helpers import Browser
from tests.household import invite
from veil.addons.gallery.addon import GalleryAddon
from veil.app import Application


def photo(colour: str = "red", size: tuple[int, int] = (300, 200)) -> bytes:
    made = io.BytesIO()
    extra = Image.Exif()
    extra[0x010E] = "taken at home"
    Image.new("RGB", size, colour).save(made, "JPEG", exif=extra)
    return made.getvalue()


def sent(data: bytes) -> dict[str, str]:
    return {"picture": base64.b64encode(data).decode()}


def test_people_change_their_own_name_and_nobody_elses(veil: Application, browser: Browser) -> None:
    anna, ben = invite(veil, browser, "Anna"), invite(veil, browser, "Ben")
    body = {"id": ben.id, "profile": ben.id, "name": "Annabel", "colour": "green"}
    reply = anna.browser.post("/api/me", body)
    assert reply.json["person"] == {"id": anna.id, "name": "Annabel", "colour": "green", "owner": False, "picture": ""}  # fmt: skip
    assert [profile.name for profile in veil.household.people.all()] == ["Owner", "Annabel", "Ben"]
    assert anna.browser.get("/api/addons").json["person"]["name"] == "Annabel"
    for name in ("ben", " BEN ", "", "x" * 41, 7, "a\x00b"):
        assert anna.browser.post("/api/me", {"name": name, "colour": "green"}).status == 400, name
    assert Browser(browser.port).post("/api/me", body).status == 401


def test_a_picture_is_written_anew_and_only_for_people_who_are_logged_in(
    veil: Application, browser: Browser
) -> None:
    anna = invite(veil, browser, "Anna")
    version = anna.browser.post("/api/me/picture", sent(photo(size=(600, 600)))).json["person"]["picture"]
    address = f"/api/people/{anna.id}/{version}"
    reply = browser.get(address)
    assert reply.status == 200 and reply.headers["content-type"] == "image/webp"
    with Image.open(io.BytesIO(reply.body)) as made:
        assert made.size == (256, 256) and made.format == "WEBP"
    assert b"taken at home" not in reply.body
    assert Browser(browser.port).get(address).status == 401
    # Whoever only opens the page for logging in learns the name, and nothing more.
    assert all(
        profile["picture"] == "" for profile in Browser(browser.port).get("/api/session").json["profiles"]
    )
    assert browser.get(f"/api/people/{anna.id}/other").status == 404
    assert anna.browser.post("/api/me/picture", {"picture": ""}).json["person"]["picture"] == ""
    assert browser.get(address).status == 404


@pytest.mark.parametrize("data", [b"no picture", b"RIFF\x00\x00\x00\x00WEBP", b"<svg xmlns='http://www.w3.org/2000/svg'/>", b"\x89PNG" * 50])  # fmt: skip
def test_what_is_no_picture_changes_nothing(veil: Application, browser: Browser, data: bytes) -> None:
    before = browser.post("/api/me/picture", sent(photo())).json["person"]["picture"]
    assert browser.post("/api/me/picture", sent(data)).status == 400
    assert browser.post("/api/me/picture", {"picture": "%%%"}).status == 400
    assert veil.household.people.owner.picture == before
    assert not list(veil.folders.cache.glob("portrait-*")), "nothing stays behind"


def test_a_picture_of_the_gallery_can_be_cut(
    veil: Application, browser: Browser, gallery: GalleryAddon, tmp_path: Path
) -> None:
    anna = invite(veil, browser, "Anna")
    (tmp_path / "media" / "holiday.jpg").write_bytes(photo())
    gallery.index.scan(lambda: None, lambda count: None)
    item = browser.get("/api/files?source=gallery&kinds=image").json["items"][0]
    seen = browser.post("/api/me/look", {"ref": item["ref"]})
    assert seen.status == 200
    with Image.open(io.BytesIO(seen.body)) as made:
        assert made.format == "WEBP"
    # Nothing of the Gallery is open for Anna.
    assert anna.browser.post("/api/me/look", {"ref": item["ref"]}).status in {400, 404}
    for ref in ("", "gallery:../../etc/passwd", "nobody:1"):
        assert browser.post("/api/me/look", {"ref": ref}).status in {400, 404}


def test_the_picture_goes_with_the_person(veil: Application, browser: Browser) -> None:
    anna = invite(veil, browser, "Anna")
    anna.browser.post("/api/me/picture", sent(photo()))
    assert browser.post("/api/users/delete", {"id": anna.id}).status == 200
    assert not veil.household._database.read("SELECT 1 FROM pictures")
