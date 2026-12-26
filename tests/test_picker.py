# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Choosing folders by clicking."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

import pytest

from tests.helpers import Browser
from veil.addons.gallery.addon import GalleryAddon
from veil.core import picker
from veil.security import paths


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


def test_long_lists_come_in_parts_and_memory_is_limited(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(picker, "MAX_SHOWN", 3)
    monkeypatch.setattr(picker, "MAX_KNOWN", 30)
    for number in range(20):
        (home / "Documents" / f"Year {number}").mkdir()
    choice = picker.FolderPicker()
    documents = choice.describe(home / "Documents")["id"]
    reply = choice.open(documents)
    assert [item["name"] for item in reply["folders"]] == ["Year 0", "Year 1", "Year 2"]
    assert reply["total"] == 20
    assert [item["name"] for item in choice.open(documents, start=18)["folders"]] == ["Year 18", "Year 19"]
    # Whoever comes back from a folder far down finds it in the first part.
    back = choice.open(documents, start=9)["folders"][0]
    assert choice.open(documents, near=back["id"])["folders"][-1] == back
    for number in range(40):
        choice.describe(home / str(number))
    assert len(choice._known) == 30


def test_a_long_list_can_be_searched(browser: Browser, home: Path) -> None:
    for name in ("Café 2024", "Cafeteria", "Garden"):
        (home / "Documents" / name).mkdir()
    documents = folders(browser, folders(browser)["home"])["Documents"]
    reply = browser.post("/api/folders", {"id": documents, "search": "cafe"}).json
    assert [item["name"] for item in reply["folders"]] == ["Café 2024", "Cafeteria"] and reply["total"] == 2
    assert browser.post("/api/folders", {"id": documents, "search": "../"}).json["total"] == 0


# --- A typed address ---


def asked(browser: Browser, address: Any) -> Any:
    return browser.post("/api/folders", {"address": address})


def test_a_typed_address_opens_the_folder(browser: Browser, tmp_path: Path) -> None:
    summer = tmp_path / "My Pictures" / "Summer"
    summer.mkdir(parents=True)
    for address in (str(summer), f'  "{summer}"  ', f"{summer}{os.sep}"):
        reply = asked(browser, address)
        assert reply.status == 200 and reply.json["name"] == "Summer"
        assert str(tmp_path) not in str(reply.json), "the page only gets a name and a number"
    # Nothing is chosen until the owner does so.
    assert not any(item["values"].get("folders") for item in browser.get("/api/addons").json["addons"])


@pytest.mark.parametrize(
    "address",
    ["", "  ", "Pictures", "./x", "../x", "{base}/../secret", "{base}/a/../../secret", "{base}/.hidden", "{base}/file.txt",
     "{base}/missing", "//server/share", "\\\\server\\share", "\\\\?\\C:\\Windows", "\\\\.\\pipe\\x", "//./x", "file://{base}",
     "{base}\0", "{base}\n/a", "{base}\r/a", "x" * 5000, 5, ["{base}"], {"a": 1}, True],
)  # fmt: skip
def test_other_addresses_are_refused(browser: Browser, tmp_path: Path, address: Any) -> None:
    base = tmp_path / "base"
    for folder in (base / "a", base / ".hidden", tmp_path / "secret"):
        folder.mkdir(parents=True)
    (base / "file.txt").touch()
    if isinstance(address, str):
        address = address.replace("{base}", str(base))
    reply = asked(browser, address)
    assert reply.status == 400 or (not address and reply.json["parent"] is None)
    assert "secret" not in str(reply.json)


def test_an_address_in_a_network_is_never_looked_at(monkeypatch: pytest.MonkeyPatch) -> None:
    """Windows would send the hash of the user's password there."""

    def looked(*args: Any, **more: Any) -> Any:
        raise AssertionError("looked at the address")

    monkeypatch.setattr(Path, "resolve", looked)
    monkeypatch.setattr(os, "stat", looked)
    for address in ("//server/share", "\\\\server\\share", "\\\\?\\UNC\\server\\share", " //s/x "):
        assert paths.typed_folder(address) is None


@pytest.mark.skipif(os.name == "nt", reason="needs a special right on Windows")
def test_what_a_typed_link_leads_to_is_checked(browser: Browser, tmp_path: Path) -> None:
    hidden, plain = tmp_path / ".hidden" / "deep", tmp_path / "plain"
    hidden.mkdir(parents=True)
    plain.mkdir()
    (tmp_path / "to hidden").symlink_to(hidden, target_is_directory=True)
    (tmp_path / "to plain").symlink_to(plain, target_is_directory=True)
    assert asked(browser, str(tmp_path / "to hidden")).status == 400
    assert asked(browser, str(tmp_path / "to plain")).json["name"] == "plain"
    (tmp_path / "two\nlines").mkdir()
    assert asked(browser, str(tmp_path / "two\nlines")).status == 400
    if sys.platform == "linux":
        for address in ("/proc", "/proc/self", "/sys", "/dev"):
            assert asked(browser, address).status == 400
