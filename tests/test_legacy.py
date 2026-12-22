# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Updating from versions up to 0.10.0 keeps everything and leaves no plain secrets."""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from tests.conftest import booru_of
from tests.helpers import SOURCES, FakeWeb
from veil.app import Application
from veil.core.folders import Folders
from veil.legacy import read_sources_file

Start = Callable[[], Application]


@pytest.fixture
def old(tmp_path: Path) -> Path:
    """The program folder of an old version."""
    folder = tmp_path / "old"
    folder.mkdir()
    return folder


@pytest.fixture
def start(folders: Folders, old: Path, web: FakeWeb) -> Iterator[Start]:
    apps: list[Application] = []

    def run() -> Application:
        for app in apps:
            app.close()
        apps[:] = [Application(folders, old=old, outbound=web.client(), announce=lambda code: None)]
        return apps[0]

    yield run
    for app in apps:
        app.close()


def write(old: Path, local: dict[str, Any] | None = None, **sources: Any) -> Path:
    file = old / "sources.json"
    file.write_text(json.dumps({"local": local or {}, **sources}), encoding="utf-8")
    return file


def everything_in(*folders: Path) -> bytes:
    return b"".join(file.read_bytes() for base in folders for file in base.rglob("*") if file.is_file())


def test_everything_is_taken_over_once(start: Start, folders: Folders, old: Path, tmp_path: Path) -> None:
    media = tmp_path / "media"
    media.mkdir()
    file = write(
        old,
        {"alias": "Mine", "local_path": str(media), "local_password": "correct horse"},
        **{name: entry for name, entry in SOURCES.items() if name != "local"},
        broken={"alias": "Broken", "source_url": "http://insecure.example/"},
        off={**SOURCES["gallery"], "alias": "Off", "source_url": "https://off.example/index.php",
             "source_img_path": "https://off.example/images/", "enabled": False},
    )  # fmt: skip
    backup = old / "sources.json.backup-20260101-000000"
    backup.write_bytes(file.read_bytes())

    app = start()
    gallery = app.addons.addons["gallery"].context
    assert (gallery.settings.get("name"), gallery.folder("folder")) == ("Mine", media.resolve())
    assert app.owner.verify("correct horse")
    sources = booru_of(app).sources
    assert set(sources.clients) == {"gallery", "openapi", "keyed"}
    assert sources.client("keyed")._api_credentials() == ("1234567", "test-key")
    assert any("broken" in note for note in app.notes)
    assert not any("test-key" in note or "correct horse" in note for note in app.notes)

    for secret in (b"test-key", b"1234567", b"correct horse"):
        assert secret not in everything_in(old, folders.data), "secrets must not stay readable"
    assert set(json.loads(file.read_text(encoding="utf-8"))) >= {"gallery", "openapi", "keyed", "broken"}
    if os.name == "posix":
        assert all(item.stat().st_mode & 0o077 == 0 for item in (file, backup))

    sources.remove("gallery")
    app = start()
    assert app.notes == []
    assert "gallery" not in booru_of(app).sources.clients, "a removed source must not come back"


def test_a_password_hash_of_0_10_is_moved(start: Start, folders: Folders, tmp_path: Path) -> None:
    before = Folders(folders.data, folders.cache, folders.logs, tmp_path / "config")
    before.before.mkdir()
    app = start()
    app.owner.set("correct horse")
    app.close()
    (folders.data / "auth.json").replace(before.before / "auth.json")
    moved = Application(before, announce=lambda code: None)
    assert moved.owner.verify("correct horse")
    assert not (before.before / "auth.json").exists()
    moved.close()


def test_an_existing_owner_password_is_never_replaced(start: Start, old: Path) -> None:
    start().owner.set("the owner's choice")
    write(old, {"local_password": "from the old file"})
    app = start()
    assert app.owner.verify("the owner's choice")
    assert b"from the old file" not in everything_in(old)


def test_the_text_files_of_0_9_are_imported(start: Start, old: Path, tmp_path: Path) -> None:
    media = tmp_path / "media"
    media.mkdir()
    (old / "local.path").write_text(f"{media}\n", encoding="utf-8")
    (old / "local.password").write_text("old-secret\n", encoding="utf-8")
    app = start()
    assert app.addons.addons["gallery"].context.folder("folder") == media.resolve()
    assert app.owner.verify("old-secret")
    assert not list(old.glob("local.*"))


def test_unescaped_windows_paths_are_understood(old: Path) -> None:
    file = old / "sources.json"
    file.write_text(r'{"local": {"local_path": "C:\Media\Pictures"}}', encoding="utf-8")
    assert read_sources_file(file)["local"]["local_path"] == "C:\\Media\\Pictures"


def test_a_damaged_file_is_kept_and_tried_again_later(start: Start, old: Path) -> None:
    file = old / "sources.json"
    file.write_text('{"local": {', encoding="utf-8")
    assert "damaged" in start().notes[0]
    assert file.read_text(encoding="utf-8") == '{"local": {'
    write(old, None, gallery=SOURCES["gallery"])
    assert "gallery" in booru_of(start()).sources.clients


def test_a_missing_folder_is_explained(start: Start, old: Path, tmp_path: Path) -> None:
    write(old, {"local_path": str(tmp_path / "unplugged")})
    assert any("Settings" in note for note in start().notes)


def test_old_unfinished_downloads_are_deleted(start: Start, folders: Folders) -> None:
    job = folders.before / "downloads" / "job-1"
    job.mkdir(parents=True)
    (job / "download.zip").write_bytes(b"x")
    start()
    assert not job.parent.exists()


def test_a_new_installation_starts_empty(start: Start) -> None:
    app = start()
    assert app.notes == []
    assert booru_of(app).sources.public() == []
    assert not app.owner.is_set and not app.network.allowed
