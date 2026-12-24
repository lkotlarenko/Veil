# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The frames that a page gets to play a moving picture."""

from __future__ import annotations

import io
from typing import Any
from urllib.parse import urlencode

import pytest
from PIL import Image

from tests.animations import DELAYS, drawn, gif, gif_frame, moving
from tests.files import picture
from tests.helpers import Browser
from tests.test_media_tools import Desk
from veil.addons.gallery.addon import GalleryAddon
from veil.app import Application
from veil.core.media import playback


@pytest.fixture
def desk(veil: Application, gallery: GalleryAddon, browser: Browser) -> Desk:
    return Desk(veil, gallery, browser)


def look(desk: Desk, name: str) -> tuple[str, Any]:
    (ref,) = desk.refs(name)
    return ref, desk.browser.get(f"/api/animated?{urlencode({'ref': ref})}").json["moving"]


def sheet(desk: Desk, ref: str, version: str, edge: object = 480, number: object = 0) -> Any:
    query = urlencode({"ref": ref, "version": version, "edge": edge, "number": number})
    return desk.browser.get(f"/api/animated/sheet?{query}")


@pytest.mark.parametrize("form", ["GIF", "WEBP", "PNG", "AVIF"])
def test_a_page_gets_facts_and_frames(desk: Desk, monkeypatch: pytest.MonkeyPatch, form: str) -> None:
    monkeypatch.setattr(playback, "SHEET_FRAMES", 4)
    (desk.media / f"a.{form.lower()}").write_bytes(moving(form, drawn(clear=False)))
    ref, facts = look(desk, f"a.{form.lower()}")
    assert facts["delays"] == list(DELAYS) and facts["sheets"]["480"] == {
        "width": 121,
        "height": 80,
        "count": 4,
    }
    for number, frames in ((0, 4), (2, 2), (1, 4)):
        reply = sheet(desk, ref, facts["version"], number=number)
        assert reply.headers["Content-Type"] == "image/webp" and "immutable" in reply.headers["Cache-Control"]
        with Image.open(io.BytesIO(reply.body)) as image:
            assert image.size == (121, 80 * frames) and getattr(image, "n_frames", 1) == 1
    assert len(list(desk.veil.playback._cache._folder.glob("*/*.webp"))) == 3
    assert str(desk.media) not in str(facts)


def test_large_frames_come_in_the_size_of_the_screen(desk: Desk) -> None:
    (desk.media / "a.gif").write_bytes(moving("GIF", drawn(30, (2400, 1200), clear=False), [50] * 30))
    _ref, facts = look(desk, "a.gif")
    assert facts["sheets"]["480"] == {"width": 480, "height": 240, "count": 24}
    for entry in facts["sheets"].values():
        points = entry["width"] * entry["height"] * entry["count"]
        assert points <= playback.SHEET_POINTS and entry["height"] * entry["count"] <= playback.SHEET_HEIGHT


def test_still_and_broken_pictures_do_not_move(desk: Desk) -> None:
    (desk.media / "a.png").write_bytes(picture(1))
    (desk.media / "b.gif").write_bytes(gif(65535, 65535, [gif_frame()] * 3))
    (desk.media / "c.jpg").write_bytes(moving("GIF"))  # Browsers would play it, but nobody expects it.
    for name in ("a.png", "b.gif", "c.jpg"):
        ref, facts = look(desk, name)
        assert facts is None and sheet(desk, ref, "0" * 16).status == 404


def test_made_up_questions_are_refused(desk: Desk, server: Browser) -> None:
    (desk.media / "a.gif").write_bytes(moving("GIF"))
    ref, facts = look(desk, "a.gif")
    version = facts["version"]
    for edge, number in ((481, 0), (0, 0), ("x", 0), (480, 1), (480, -1), (480, "x"), (480, 99999), ("²", 0)):
        assert sheet(desk, ref, version, edge, number).status == 404
    for wrong in ("", "gallery:999", "nobody:1", "../../a.gif", "/etc/passwd", "x" * 900):
        assert desk.browser.get(f"/api/animated?{urlencode({'ref': wrong})}").status == 400
        assert sheet(desk, wrong, version).status == 400
    stranger = Browser(server.port)
    assert stranger.get(f"/api/animated?{urlencode({'ref': ref})}").status == 401
    assert (
        stranger.get(
            f"/api/animated/sheet?{urlencode({'ref': ref, 'version': version, 'edge': 480, 'number': 0})}"
        ).status
        == 401
    )


def test_a_changed_file_never_answers_for_the_old_address(desk: Desk) -> None:
    path = desk.media / "a.gif"
    path.write_bytes(moving("GIF"))
    ref, facts = look(desk, "a.gif")
    path.write_bytes(moving("GIF", drawn(4)))
    reply = sheet(desk, ref, facts["version"])
    assert reply.status == 404 and "changed" in reply.json["error"]


def test_the_cache_has_an_end(desk: Desk) -> None:
    assert desk.veil.playback._cache._limit == playback.MAX_CACHE <= 256 * 1024**2
