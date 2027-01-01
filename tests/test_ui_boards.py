# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Favorites of Boards as files, in a real browser."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from tests.browser import CHECK_DESIGN, OpenPage, playwright  # type: ignore[attr-defined]
from tests.files import picture
from tests.helpers import Answer, FakeWeb, wait_for
from tests.looks import CHECK_STRUCTURE
from tests.test_booru_favorites import post
from tests.test_keep import PNG, files, media  # noqa: F401 - a fixture
from tests.test_source_discovery import LISTING
from veil.addons.booru.addon import BooruAddon
from veil.app import Application

expect = playwright.expect
SHOTS = os.environ.get("SHOTS")


@pytest.mark.parametrize("phone", [False, True], ids=["wide", "phone"])
def test_saved_posts_are_stored_as_files(
    veil: Application, booru: BooruAddon, media: Path, web: FakeWeb, open_page: OpenPage, phone: bool  # noqa: F811
) -> None:  # fmt: skip
    web.pages["gallery.example"] = Answer(body=LISTING, headers={"Content-Type": "text/html"})
    web.pages["img.gallery.example"] = Answer(body=picture(1), headers=PNG)
    booru.library.save(booru.sources.client("gallery").definition, [post()])
    page = open_page("#/booru/gallery/saved", viewport={"width": 320, "height": 700} if phone else {"width": 1280, "height": 900}, expect="400")  # fmt: skip
    assert not [seen for seen in web.requests if seen.host == "gallery.example"], (
        "saved posts need nothing of the website"
    )
    page.get_by_role("button", name="Favorites as files").click()
    dialog = page.get_by_role("dialog", name="Favorites as files")
    now = dialog.get_by_role("button", name="Store the saved posts of this source now")
    expect(now).to_be_hidden()
    dialog.get_by_text("Also store saved posts as files").click()
    expect(now).to_be_visible()
    expect(dialog.get_by_text("media / Board Favorites")).to_be_visible()
    if SHOTS:
        page.screenshot(path=f"{SHOTS}/favorites-{'phone' if phone else 'wide'}.png")
    assert not [*page.evaluate(CHECK_DESIGN), *page.evaluate(CHECK_STRUCTURE)]
    now.click()
    wait_for(lambda: "Board Favorites/gallery/7 abc.png" in files(media))
    expect(page.get_by_text("1 saved to “media”.")).to_be_visible()
    page.get_by_role("button", name="Posts", exact=True).click()
    expect(page.locator(".tile")).to_have_count(1)
    wait_for(lambda: any(seen.host == "gallery.example" for seen in web.requests))
