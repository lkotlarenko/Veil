# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
from __future__ import annotations

import json
import os
import stat
from pathlib import Path

import pytest

from tests.helpers import EXAMPLE, SOURCES
from veil_media.application import Application
from veil_media.config import MAX_BACKUPS, ConfigStore, load_source_config


def store(folder: Path, local: object = None, **sources: object) -> ConfigStore:
    if local is not None:
        (folder / "sources.json").write_text(json.dumps({"local": local, **sources}), encoding="utf-8")
    return ConfigStore(folder / "sources.json", EXAMPLE)


def is_private(path: Path) -> bool:
    return os.name != "posix" or stat.S_IMODE(path.stat().st_mode) & 0o077 == 0


def test_first_run_creates_a_private_empty_configuration(tmp_path: Path) -> None:
    config = store(tmp_path)
    assert set(config.load()) == {"local"}
    assert config.local_root() is None
    assert is_private(config.path)


def test_an_existing_configuration_is_kept_but_made_private(config_file: Path) -> None:
    before = config_file.read_bytes()
    config_file.chmod(0o644)
    ConfigStore(config_file, EXAMPLE)
    assert config_file.read_bytes() == before
    assert is_private(config_file)


def test_changes_are_private_from_the_first_moment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config = store(tmp_path, {"alias": "Mine"})
    seen: list[bool] = []
    real_replace = Path.replace

    def replace(self: Path, target: Path) -> Path:
        seen.append(is_private(self))
        return real_replace(self, target)

    monkeypatch.setattr(Path, "replace", replace)
    old_mask = os.umask(0)
    try:
        config.update(lambda raw: {**raw, "zeta": {}, "Alpha": {}}, lambda: None)
    finally:
        os.umask(old_mask)
    assert seen == [True, True]
    assert all(is_private(file) for file in tmp_path.iterdir())
    assert list(json.loads(config.path.read_text(encoding="utf-8"))) == ["local", "Alpha", "zeta"]


def test_only_the_newest_backups_are_kept(tmp_path: Path) -> None:
    config = store(tmp_path, {"alias": "0"})
    for number in range(1, 10):
        config.update(lambda raw, n=number: {"local": {"alias": str(n)}}, lambda: None)  # type: ignore[misc]
    backups = [
        json.loads(file.read_text(encoding="utf-8")) for file in tmp_path.glob("sources.json.backup-*")
    ]
    assert sorted(backup["local"]["alias"] for backup in backups) == ["4", "5", "6", "7", "8"]
    assert len(backups) == MAX_BACKUPS


def test_a_failed_change_restores_the_previous_sources(veil: Application) -> None:
    def reload() -> object:
        return veil.registry.reload_from_config(veil.config.path)

    with pytest.raises(ValueError, match="HTTPS"):
        veil.config.update(lambda raw: {**raw, "bad": {"alias": "Bad", "source_url": "http://x"}}, reload)
    assert set(veil.config.load()) == set(SOURCES)
    assert "gallery" in veil.registry.clients


def test_unescaped_windows_paths_are_repaired(tmp_path: Path) -> None:
    path = tmp_path / "sources.json"
    path.write_text(
        '{"local": {"local_path": "C:\\Media\\Pictures"}}'.replace("\\\\", "\\"), encoding="utf-8"
    )
    assert load_source_config(path)["local"]["local_path"] == "C:\\Media\\Pictures"
    assert json.loads(path.read_text(encoding="utf-8"))["local"]["local_path"] == "C:\\Media\\Pictures"
    assert is_private(path)


def test_settings_from_the_old_text_files_are_moved(tmp_path: Path) -> None:
    media = tmp_path / "media"
    media.mkdir()
    (tmp_path / "local.path").write_text(f"{media}\n", encoding="utf-8")
    (tmp_path / "local.password").write_text("old-secret\n", encoding="utf-8")
    config = store(tmp_path)
    config.import_legacy_path(tmp_path)
    assert config.local_root() == media.resolve()
    assert config.plain_password(tmp_path) == "old-secret"
    config.erase_plain_password(tmp_path)
    assert config.plain_password(tmp_path) == ""
    assert not list(tmp_path.glob("local.*"))


def test_a_changed_folder_is_used_without_a_restart(tmp_path: Path) -> None:
    config = store(tmp_path, {"local_path": ""})
    assert config.local_root() is None
    media = tmp_path / "media"
    media.mkdir()
    config.update(lambda raw: {"local": {"local_path": str(media)}}, lambda: None)
    assert config.local_root() == media.resolve()
