# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Pictures from the web in the Gallery: only pictures and videos, only from public addresses."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from tests.files import picture
from tests.helpers import Answer, Browser, FakeWeb, finish
from tests.test_gallery_marks import BASE, shown
from veil.addons.gallery.addon import GalleryAddon
from veil.core.jobs import FAILED, SUCCEEDED, Job

PNG = {"Content-Type": "image/png"}
PAGE = b"<html><script>alert(1)</script></html>"


@pytest.fixture
def media(gallery: GalleryAddon) -> Path:
    return gallery.context.folders("folders")[0]


def save(browser: Browser, gallery: GalleryAddon, addresses: list[str], **more: Any) -> Job:
    folder = browser.get(f"{BASE}library").json["folders"][0]["id"]
    reply = browser.post(f"{BASE}links/save", {"addresses": addresses, "folder": folder, **more})
    return finish(gallery.context._jobs, reply.json["job"]["id"])


def test_a_picture_is_saved_into_a_folder_and_an_album(browser: Browser, gallery: GalleryAddon, media: Path, web: FakeWeb) -> None:  # fmt: skip
    web.pages["pictures.example/cat.png"] = Answer(headers=PNG, body=picture(1))
    web.pages["pictures.example/show"] = Answer(302, {"Location": "https://cdn.example/x/dog%20one"})
    web.pages["cdn.example"] = Answer(headers=PNG, body=picture(2))
    album = browser.post(f"{BASE}albums/new", {"name": "Animals"}).json["id"]
    job = save(browser, gallery, ["https://pictures.example/cat.png", "https://pictures.example/show"], inside="Web", album=album)  # fmt: skip
    assert (job.state, job.result["saved"], job.result["failed"]) == (SUCCEEDED, 2, 0)
    assert (media / "Web" / "cat.png").read_bytes() == picture(1)
    assert len(list((media / "Web").iterdir())) == 2
    assert len(shown(browser, album=album)) == 2, "it is there at once"
    save(browser, gallery, ["https://pictures.example/cat.png"], inside="Web")
    assert (media / "Web" / "cat (2).png").exists(), "nothing is replaced"


def test_a_link_is_shown_through_veil(
    browser: Browser, gallery: GalleryAddon, media: Path, web: FakeWeb
) -> None:
    data = picture(1, 400, 300)
    web.pages["pictures.example"] = lambda seen: (
        Answer(206, {**PNG, "Content-Range": f"bytes 0-3/{len(data)}"}, data[:4])
        if "Range" in seen.headers else Answer(headers=PNG, body=data)
    )  # fmt: skip
    number = browser.post(f"{BASE}links/add", {"address": "https://pictures.example/a/cat.png?size=9"}).json[
        "id"
    ]
    assert (
        browser.post(f"{BASE}links/add", {"address": "https://pictures.example/a/cat.png?size=9"}).json["id"]
        == number
    )
    item = browser.get(f"{BASE}about/{number}").json["item"]
    assert (item["name"], item["place"], item["web"]) == ("cat.png", "On the web/pictures.example", True)
    reply = browser.get(item["url"])
    assert reply.body == data and reply.headers["Content-Type"] == "image/png"
    part = browser.send("GET", item["url"], headers={"Range": "bytes=0-3"})
    assert (part.status, part.body) == (206, data[:4])
    before = len(web.requests)
    assert browser.get(item["thumb"]).body[8:12] == b"WEBP" and browser.get(item["thumb"]).status == 200
    assert len(web.requests) == before + 1, "the small picture is kept"
    assert not any("Cookie" in seen.headers or "Referer" in seen.headers for seen in web.requests)
    # It can get tags and a star like every other file, but nothing else can open it.
    browser.post(f"{BASE}mark", {"ids": [number], "add": ["x"]})
    assert shown(browser, tags=["x"]) == ["cat.png"]
    assert browser.get("/api/files?source=gallery").json["total"] == 0
    assert browser.post(f"{BASE}rename", {"id": number, "name": "x"}).status == 400
    folder = browser.get(f"{BASE}library").json["folders"][0]["id"]
    assert browser.post(f"{BASE}move", {"ids": [number], "folder": folder}).status == 400
    job = browser.post(f"{BASE}links/save", {"ids": [number], "folder": folder}).json["job"]["id"]
    assert finish(gallery.context._jobs, job).state == SUCCEEDED and (media / "cat.png").read_bytes() == data
    browser.post(f"{BASE}delete", {"ids": [number]})
    assert browser.get(item["url"]).status == 404 and shown(browser, folder=0) == []


REFUSED: dict[str, Answer | Callable[..., Answer]] = {
    "a page": Answer(headers={"Content-Type": "text/html"}, body=PAGE),
    "a page that calls itself a picture": Answer(headers=PNG, body=PAGE),
    "a picture that calls itself a page": Answer(headers={"Content-Type": "text/html"}, body=picture(1)),
    "a drawing with scripts": Answer(
        headers={"Content-Type": "image/svg+xml"}, body=b"<svg onload='alert(1)'/>"
    ),
    "a drawing without a type": Answer(headers={"Content-Type": "application/octet-stream"}, body=b"<svg/>"),
    "a packed answer": Answer(headers={**PNG, "Content-Encoding": "gzip"}, body=picture(1)),
    "nothing there": Answer(404, PNG, picture(1)),
    "empty": Answer(headers=PNG, body=b""),
    "to this computer": Answer(302, {"Location": "https://127.0.0.1/a.png"}),
    "to a plain address": Answer(302, {"Location": "http://cdn.example/a.png"}),
    "to a file": Answer(302, {"Location": "file:///etc/passwd"}),
    "to a private name": Answer(302, {"Location": "https://router.example/a.png"}),
}


@pytest.mark.parametrize("answer", REFUSED.values(), ids=REFUSED.keys())
def test_everything_else_is_refused(browser: Browser, gallery: GalleryAddon, media: Path, web: FakeWeb, answer: Any) -> None:  # fmt: skip
    web.pages["evil.example"] = answer
    web.pages["cdn.example"] = web.pages["router.example"] = Answer(headers=PNG, body=picture(1))
    web.addresses["router.example"] = [["192.168.1.1"]]
    assert browser.post(f"{BASE}links/add", {"address": "https://evil.example/a.png"}).status in {400, 502}
    job = save(browser, gallery, ["https://evil.example/a.png"])
    assert job.state == FAILED and job.error and not list(media.iterdir())
    assert not browser.get(f"{BASE}library").json["links"]


@pytest.mark.parametrize(
    "address",
    ["", "http://a.example/x.png", "file:///etc/passwd", "javascript:alert(1)", "https://", "//a.example/x.png",
     "https://a.example/x y.png", "https://a.example/\n.png", "https://" + "a" * 5000, "ftp://a.example/x.png",
     "https://[::1/x.png"],
)  # fmt: skip
def test_other_addresses_never_leave_veil(browser: Browser, gallery: GalleryAddon, media: Path, web: FakeWeb, address: str) -> None:  # fmt: skip
    folder = browser.get(f"{BASE}library").json["folders"][0]["id"]
    assert browser.post(f"{BASE}links/add", {"address": address}).status == 400
    assert browser.post(f"{BASE}links/save", {"addresses": [address], "folder": folder}).status == 400
    assert web.connections == [] and not list(media.iterdir())


@pytest.mark.parametrize("address", ["https://127.0.0.1/a.png", "https://[::1]/a.png", "https://10.0.0.5/a.png",
                                     "https://a.example:8443/a.png", "https://user:word@a.example/a.png"])  # fmt: skip
def test_the_own_network_is_never_asked(browser: Browser, gallery: GalleryAddon, media: Path, web: FakeWeb, address: str) -> None:  # fmt: skip
    assert browser.post(f"{BASE}links/add", {"address": address}).status == 502
    assert save(browser, gallery, [address]).state == FAILED
    assert web.connections == [] and not list(media.iterdir())


def test_one_bad_address_does_not_stop_the_others(browser: Browser, gallery: GalleryAddon, media: Path, web: FakeWeb) -> None:  # fmt: skip
    web.pages["good.example"] = Answer(headers=PNG, body=picture(1))
    job = save(
        browser, gallery, ["https://bad.example/a.png", "https://good.example/%2e%2e%2f%2e%2e%2fevil.png"]
    )
    assert (job.state, job.result["saved"], job.result["failed"]) == (SUCCEEDED, 1, 1)
    (new,) = media.iterdir()
    assert new.parent == media and not new.name.startswith(".") and new.suffix == ".png"
