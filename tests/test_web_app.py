# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Veil as an app of a phone or a computer: its description, its pictures, and the only page that stays on the device."""

from __future__ import annotations

import json
import struct
from pathlib import Path

import make_icons
import pytest
from PIL import Image

from tests.helpers import Browser
from veil import __version__
from veil.desktop import logo
from veil.web.pages import STATIC


def _manifest(browser: Browser) -> dict[str, object]:
    answer = browser.get("/manifest.webmanifest")
    assert answer.status == 200 and answer.headers["Content-Type"].startswith("application/manifest+json")
    return dict(json.loads(answer.body))


def test_the_description_has_everything_that_browsers_ask_for(browser: Browser) -> None:
    manifest = _manifest(browser)
    assert (manifest["id"], manifest["scope"], manifest["start_url"], manifest["display"]) == ("/", "/", "/", "standalone")  # fmt: skip
    icons = manifest["icons"]
    assert isinstance(icons, list)
    assert {(icon["sizes"], icon["purpose"]) for icon in icons} >= {("192x192", "any"), ("512x512", "any"), ("192x192", "maskable"), ("512x512", "maskable")}  # fmt: skip
    # Chrome would take a picture without a size before the others, also where it cannot be used.
    assert all(icon["type"] == "image/png" for icon in icons)
    for icon in icons:
        answer = browser.get(icon["src"])
        assert answer.status == 200 and answer.headers["Content-Type"] == icon["type"]
        if icon["type"] == "image/png":
            width, height = struct.unpack(">II", answer.body[16:24])
            assert icon["sizes"] == f"{width}x{height}"


@pytest.mark.parametrize("name", make_icons.WEB)
def test_the_pictures_are_those_of_the_logo(name: str) -> None:
    size, margin = make_icons.WEB[name]
    drawn = logo.draw(size, margin=margin, full=margin > 0)
    with Image.open(
        STATIC / "icons" / f"{name}.png"
    ) as picture:  # Every computer packs the same dots differently.
        assert picture.size == (size, size) and picture.convert("RGBA").tobytes() == bytes(drawn)
    corner, middle = drawn[3], drawn[(size * (size // 2) + size // 2) * 4 + 3]
    assert middle == 255 and corner == (255 if margin else 0), "phones cut out their own shape"


def test_the_helper_of_the_browser_only_keeps_public_files(browser: Browser) -> None:
    """Whatever it lists is loaded without a login, so nothing private can be in it."""
    helper = (STATIC / "worker.js").read_text("utf-8")
    kept = json.loads(helper.split("const KEPT = ")[1].split(";")[0].replace("PAGE", '"/offline.html"').replace("'", '"'))  # fmt: skip
    stranger = Browser(browser.port)
    policy = stranger.get("/worker.js").headers["Content-Security-Policy"]
    assert policy == "default-src 'none'; connect-src 'self'"
    for path in kept:
        answer = stranger.get(path)
        assert answer.status == 200 and "Set-Cookie" not in answer.headers, path
    page = stranger.get("/offline.html").body.decode()
    assert "Veil cannot be reached" in page and "__VEIL" not in page
    assert __version__ in stranger.get("/").body.decode()


def test_what_works_next_to_a_page_may_load_its_own_parts(browser: Browser) -> None:
    """A browser applies the policy of such a file to everything it loads. Firefox also does that for its first imports."""
    workers = sorted((STATIC.parents[1] / "addons").glob("*/ui/worker.js"))
    assert len(workers) >= 2
    for file in workers:
        policy = browser.get(f"/addons/{file.parts[-3]}/worker.js").headers["Content-Security-Policy"]
        assert policy == "default-src 'none'; script-src 'self'; frame-ancestors 'none'"
    assert "script-src" not in browser.get("/addons/text/run.js").headers["Content-Security-Policy"]


def test_the_page_asks_for_its_picture_on_apple_devices(browser: Browser) -> None:
    page = browser.get("/").body.decode()
    assert "apple-touch-icon" in page and "__VEIL_ABOUT__" not in page
    assert Path(STATIC / "icons" / "touch-180.png").is_file()
