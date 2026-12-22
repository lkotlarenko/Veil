# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
from __future__ import annotations

import time
from typing import Any

import pytest

import app
from veil_media import source
from veil_media.source import discover_booru_source, normalize_booru_input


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


def test_a_compatible_site_is_recognised(monkeypatch: pytest.MonkeyPatch) -> None:
    thumb = "https://thumbs.site.example/thumbnails/105/thumbnail_abcdef.jpg"
    page = f'<title>My Site - Booru</title><span class="thumb"><a href="/index.php?page=post&s=view&id=123"><img src="{thumb}"></a></span>'
    requested: list[str] = []

    def probe(url: str, *_args: Any, **_kwargs: Any) -> tuple[dict[str, str], bytes, str]:
        requested.append(url)
        if "/index.php?" in url:
            return {"Content-Type": "text/html"}, page.encode(), url
        return {"Content-Type": "image/jpeg"}, b"\xff\xd8\xff\xe0", url

    monkeypatch.setattr(source, "_host_is_public", lambda host: True)
    monkeypatch.setattr(source, "_probe_request", probe)
    phases: list[str] = []
    found = discover_booru_source("https://site.example/", progress=phases.append)
    assert found["source_img_path"] == "https://thumbs.site.example/images/"
    assert found["validated_post"].endswith("id=123")
    assert phases
    assert len(requested) == 2


@pytest.mark.usefixtures("configured")
def test_sources_are_added_in_the_background(monkeypatch: pytest.MonkeyPatch) -> None:
    found = {
        "key": "added",
        "alias": "Added",
        "source_url": "https://added.example/index.php?page=post&s=list&tags=all",
        "source_img_path": "https://img.added.example/images/",
    }
    monkeypatch.setattr(app, "discover_booru_source", lambda raw, progress=None: found)
    job_id = app._new_source_add_job("client", ["https://added.example/"])
    deadline = time.monotonic() + 5
    while not (snapshot := app._source_add_job_snapshot(job_id, "client") or {}).get("done"):
        assert time.monotonic() < deadline
        time.sleep(0.01)
    assert snapshot["added"] == 1
    assert "added" in app.SOURCE_CLIENTS
    assert app._source_add_job_snapshot(job_id, "someone-else") is None
