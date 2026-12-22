# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
from __future__ import annotations

import time

import pytest

from tests.helpers import Answer, FakeWeb
from veil_media.application import Application
from veil_media.discovery import BOORU_PROBE_MAX_IMAGE, discover_booru_source, normalize_booru_input

THUMB = "https://thumbs.site.example/thumbnails/105/thumbnail_abcdef.jpg"
LISTING = (
    '<title>My Site - Booru</title><span class="thumb"><a href="/index.php?page=post&s=view&id=123">'
    f'<img src="{THUMB}"></a></span>'
).encode()


def test_input_becomes_an_https_listing_url() -> None:
    listing, origin = normalize_booru_input("site.example/")
    assert listing == "https://site.example/index.php?page=post&s=list&tags=all"
    assert origin == "https://site.example/"
    listing, _origin = normalize_booru_input("https://site.example/booru/index.php?foo=bar&pid=200")
    assert listing.startswith("https://site.example/booru/index.php?")
    assert "pid=" not in listing


@pytest.mark.parametrize(
    "url", ["http://site.example/", "https://user:pass@site.example/", "https://site.example:8443/", ""]
)
def test_unsafe_input_is_rejected(url: str) -> None:
    with pytest.raises(ValueError):
        normalize_booru_input(url)


def test_a_compatible_site_is_recognised(web: FakeWeb) -> None:
    web.pages["site.example"] = Answer(body=LISTING, headers={"Content-Type": "text/html"})
    # Real pictures are larger than the part that is read to recognise them.
    picture = b"\xff\xd8\xff\xe0" + bytes(BOORU_PROBE_MAX_IMAGE * 4)
    web.pages["thumbs.site.example/images/105/abcdef.jpg"] = Answer(
        body=picture, headers={"Content-Type": "image/jpeg"}
    )
    phases: list[str] = []
    found = discover_booru_source(web.client(), "https://site.example/", phases.append)
    assert found["source_img_path"] == "https://thumbs.site.example/images/"
    assert found["validated_post"].endswith("id=123")
    assert phases
    assert len(web.requests) == 2


def test_a_site_inside_the_home_network_is_refused(web: FakeWeb) -> None:
    web.addresses["router.example"] = [["192.168.1.1"]]
    with pytest.raises(ValueError, match="local network"):
        discover_booru_source(web.client(), "https://router.example/")
    assert web.connections == []


def test_sources_are_added_in_the_background(veil: Application, web: FakeWeb) -> None:
    web.pages["site.example"] = Answer(body=LISTING, headers={"Content-Type": "text/html"})
    web.pages["thumbs.site.example"] = Answer(body=b"\xff\xd8\xff", headers={"Content-Type": "image/jpeg"})
    job_id = veil.source_jobs.start("me", ["https://site.example/", "https://offline.example/"])
    deadline = time.monotonic() + 10
    while not (snapshot := veil.source_jobs.snapshot(job_id, "me") or {}).get("done"):
        assert time.monotonic() < deadline
        time.sleep(0.01)
    assert [result["status"] for result in snapshot["results"]] == ["valid", "failed"]
    assert snapshot["added"] == 1
    assert "site_example" in veil.registry.clients
    assert "site_example" in veil.batches.sources, "new sources must work in downloads without a restart"
    assert veil.source_jobs.snapshot(job_id, "someone-else") is None
