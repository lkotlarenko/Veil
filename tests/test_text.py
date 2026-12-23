# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The part of Text that opens and saves files. The rest runs in the browser, see test_ui_text.py."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.helpers import Browser
from veil.addons.drop.addon import DropAddon
from veil.addons.text.addon import MAX_FILE, TextAddon
from veil.app import Application

API = "/api/addons/text"


@pytest.fixture
def drop(veil: Application) -> DropAddon:
    addon = veil.addons.addons["drop"]
    assert isinstance(addon, DropAddon)
    return addon


def put(drop: DropAddon, folder: Path, name: str, data: bytes) -> str:
    path = folder / "source"
    path.write_bytes(data)
    kept = drop.keep_file(name, path)
    (found,) = (item for item in drop.find_files("", ("text", "image"), 0, 60).items if item["name"] == kept)
    return f"drop:{found['id']}"


def test_a_text_goes_to_drop_and_comes_back(browser: Browser, drop: DropAddon, veil: Application) -> None:
    text = "Olá\u200b, 👩\u200d👧\r\nline two\n" * 1000
    reply = browser.post(f"{API}/save", {"to": "drop", "name": "Notes.txt", "text": text})
    assert reply.status == 200 and reply.json["name"] == "Notes.txt"
    (item,) = browser.get("/api/files?source=drop&kinds=text").json["items"]
    file = browser.get(f"{API}/file?ref={item['ref']}")
    assert file.status == 200 and file.body == text.encode()
    assert file.headers["Content-Type"] == "application/octet-stream"
    assert "attachment" in file.headers["Content-Disposition"]
    folder = veil.addons.addons["text"].context.cache
    assert not list(folder.iterdir())  # Nothing stays behind.


@pytest.mark.parametrize(
    ("name", "saved"),
    [("letter", "letter.txt"), ("run.exe", "run.exe.txt"), ("page.html", "page.html.txt"),
     ("data.json", "data.json"), ("  ", "Text.txt"), ("a.TXT", "a.TXT")],
)  # fmt: skip
def test_only_text_files_are_made(browser: Browser, name: str, saved: str) -> None:
    assert browser.post(f"{API}/save", {"to": "drop", "name": name, "text": "x"}).json["name"] == saved


@pytest.mark.parametrize("name", ["../../evil.txt", "/etc/evil.txt", "C:\\evil.txt", "a\0b.txt", "CON.txt"])
def test_a_name_never_becomes_a_path(browser: Browser, drop: DropAddon, tmp_path: Path, name: str) -> None:
    kept = browser.post(f"{API}/save", {"to": "drop", "name": name, "text": "x"}).json["name"]
    assert not set(kept) & set('/\\:\0"<>|?*')
    assert not list(tmp_path.rglob("*evil*"))


def test_what_cannot_be_saved(browser: Browser, monkeypatch: pytest.MonkeyPatch) -> None:
    def save(**data: object) -> tuple[int, str]:
        reply = browser.post(f"{API}/save", {"to": "drop", "name": "a.txt", "text": "x", **data})
        return reply.status, reply.json.get("error", "")

    assert save(text="") == (400, "There is no text yet.")
    assert save(text=["x"]) == (400, "There is no text yet.")
    assert save(to="gallery") == (400, "Choose where the file should go.")
    assert save(to="") == (400, "Choose where the file should go.")
    assert save(text="€" * (MAX_FILE // 3 + 1))[0] == 413
    assert save(text="half \ud83d emoji")[0] == 200


def test_only_small_text_files_are_opened(browser: Browser, drop: DropAddon, tmp_path: Path) -> None:
    def status(ref: str) -> int:
        return browser.get(f"{API}/file?ref={ref}").status

    assert status(put(drop, tmp_path, "ok.md", b"# Title")) == 200
    assert status(put(drop, tmp_path, "large.txt", b"x" * (MAX_FILE + 1))) == 413
    assert status(put(drop, tmp_path, "picture.png", b"x")) == 400
    for ref in ("", "drop:", "drop:../../veil.db", "upload:" + "0" * 32, "/etc/passwd", "nothing:1"):
        assert status(ref) == 400


def test_strangers_get_nothing(veil: Application, browser: Browser) -> None:
    stranger = Browser(browser.port)
    assert stranger.get(f"{API}/file?ref=drop:1").status == 401
    assert stranger.post(f"{API}/save", {"to": "drop", "name": "a", "text": "x"}).status in (401, 403)
    browser.csrf = "wrong"
    assert browser.post(f"{API}/save", {"to": "drop", "name": "a", "text": "x"}).status == 403


def test_it_declares_only_what_it_needs() -> None:
    capabilities = TextAddon.capabilities
    assert capabilities.input_files
    assert not (capabilities.network or capabilities.storage or capabilities.folders)
    assert not (capabilities.shared_folders or capabilities.required_binaries)
