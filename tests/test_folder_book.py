# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""All folders in one place: names of one's own, the default folder, and what other people may see of it."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tests.helpers import Browser
from veil.app import Application


@pytest.fixture
def chosen(veil: Application, tmp_path: Path) -> list[Path]:
    made = [tmp_path / name for name in ("one", "two")]
    for folder in made:
        folder.mkdir()
    veil.addons.stands["gallery"].context.settings.set("folders", [str(folder) for folder in made])
    return made


def gallery(state: dict[str, Any]) -> list[dict[str, Any]]:
    return next(list(group["folders"]) for group in state["groups"] if group["addon"]["id"] == "gallery")


def test_a_name_of_ones_own_changes_nothing_on_the_disk(browser: Browser, chosen: list[Path]) -> None:
    first = gallery(browser.get("/api/my-folders").json)[0]
    assert (first["name"], first["real"], first["missing"]) == ("one", "one", False)
    state = browser.post("/api/my-folders/name", {"id": first["id"], "name": "  Summer\n\tpictures "}).json
    assert (gallery(state)[0]["name"], gallery(state)[0]["real"]) == ("Summer pictures", "one")
    assert chosen[0].is_dir()
    shared = browser.get("/api/shared-folders").json["folders"]
    assert [folder["name"] for folder in shared] == ["Summer pictures", "two"]
    listed = browser.get("/api/addons/gallery/library").json["folders"]
    assert [folder["name"] for folder in listed] == ["Summer pictures", "two"]
    assert "Summer pictures" in str(browser.get("/api/addons/gallery/folders?place=0").json)
    # Somebody who looks for a folder on the disk sees the names there.
    assert browser.post("/api/folders", {"address": str(chosen[0])}).json["name"] == "one"
    state = browser.post("/api/my-folders/name", {"id": first["id"], "name": ""}).json
    assert gallery(state)[0]["name"] == "one"
    assert str(chosen[0].parent) not in str(state)


def test_the_default_folder_is_one_that_can_be_used(
    browser: Browser, chosen: list[Path], veil: Application
) -> None:
    second = gallery(browser.get("/api/my-folders").json)[1]
    state = browser.post("/api/my-folders/main", {"id": second["id"]}).json
    assert state["main"] and [folder["main"] for folder in gallery(state)] == [False, True]
    assert [folder["main"] for folder in browser.get("/api/shared-folders").json["folders"]] == [False, True]
    first = gallery(state)[0]
    assert [folder["main"] for folder in gallery(browser.post("/api/my-folders/main", {"id": first["id"]}).json)] == [True, False]  # fmt: skip
    # A folder that is not used any more is not the default one either.
    veil.addons.stands["gallery"].context.settings.set("folders", [str(chosen[1])])
    assert not browser.get("/api/my-folders").json["main"]
    assert browser.post("/api/my-folders/main", {"id": first["id"]}).status == 400
    assert not browser.post("/api/my-folders/main", {"id": ""}).json["main"]


@pytest.mark.parametrize("data", [{"id": "0" * 32, "name": "x"}, {"name": "x"}, {"id": 5, "name": "x"}])
def test_only_known_folders_get_a_name(browser: Browser, chosen: list[Path], data: dict[str, Any]) -> None:
    assert browser.post("/api/my-folders/name", data).status == 400


def test_a_name_has_a_limit(browser: Browser, chosen: list[Path]) -> None:
    first = gallery(browser.get("/api/my-folders").json)[0]
    for name in ("x" * 61, None, 5):
        assert browser.post("/api/my-folders/name", {"id": first["id"], "name": name}).status == 400
