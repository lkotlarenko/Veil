# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Choosing folders by clicking."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.helpers import Browser
from veil.addons.gallery.addon import GalleryAddon
from veil.core import picker


@pytest.fixture(autouse=True)
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """No test looks at the real folders of this computer."""
    folder = tmp_path / "home"
    for name in ("Pictures/Summer", "Pictures/.secret", "Documents"):
        (folder / name).mkdir(parents=True)
    (folder / "Pictures" / "a.jpg").write_bytes(b"x")
    monkeypatch.setattr(picker, "places", lambda: [folder, folder / "Pictures"])
    return folder


def folders(browser: Browser, folder_id: str = "") -> dict[str, str]:
    reply = browser.post("/api/folders", {"id": folder_id})
    assert reply.status == 200
    return {item["name"]: item["id"] for item in reply.json["folders"]}


def test_a_folder_is_chosen_step_by_step(browser: Browser, gallery: GalleryAddon, home: Path) -> None:
    start = folders(browser)
    assert set(start) == {"home", "Pictures"}
    assert set(folders(browser, start["home"])) == {"Documents", "Pictures"}
    inside = folders(browser, start["Pictures"])
    assert set(inside) == {"Summer"}, "files and hidden folders are not shown"
    reply = browser.post("/api/folders", {"id": inside["Summer"]}).json
    assert (reply["name"], reply["parent"], reply["folders"]) == ("Summer", start["Pictures"], [])

    change = {"addon": "gallery", "values": {"folders": [inside["Summer"]]}}
    values = browser.post("/api/settings", change)
    assert [(item["name"], item["missing"]) for item in values.json["values"]["folders"]] == [
        ("Summer", False)
    ]
    assert gallery.context.folders("folders") == [(home / "Pictures" / "Summer").resolve()]
    assert str(home).encode() not in values.body + browser.get("/api/addons").body


@pytest.mark.parametrize("wrong", ["/etc", "..", "../..", "\\\\server\\share", "C:\\", "0" * 32])
def test_paths_are_never_accepted(browser: Browser, gallery: GalleryAddon, wrong: str) -> None:
    before = gallery.context.folders("folders")
    assert browser.post("/api/folders", {"id": wrong}).status == 400
    change = {"addon": "gallery", "values": {"folders": [wrong]}}
    assert browser.post("/api/settings", change).status == 400
    assert gallery.context.folders("folders") == before


def test_strangers_see_no_folders(server: Browser) -> None:
    assert Browser(server.port).post("/api/folders", {}).status == 401


def test_long_lists_are_cut_and_memory_is_limited(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(picker, "MAX_SHOWN", 3)
    monkeypatch.setattr(picker, "MAX_KNOWN", 10)
    for number in range(20):
        (home / "Documents" / f"{number:02}").mkdir()
    choice = picker.FolderPicker()
    documents = choice.describe(home / "Documents")["id"]
    reply = choice.open(documents)
    assert [item["name"] for item in reply["folders"]] == ["00", "01", "02"] and reply["more"] is True
    for number in range(20):
        choice.describe(home / str(number))
    assert len(choice._known) == 10
