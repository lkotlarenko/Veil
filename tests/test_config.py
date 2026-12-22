# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
from __future__ import annotations

import json
import os
import stat
from pathlib import Path

import pytest

import app
from tests.helpers import SOURCES
from veil_media.source import ensure_source_config, load_source_config, write_source_config


def test_first_run_creates_a_private_empty_configuration(tmp_path: Path) -> None:
    path = tmp_path / "sources.json"
    app.configure(path)
    assert app.SOURCE_REGISTRY.public_sources() == []
    assert set(json.loads(path.read_text(encoding="utf-8"))) == {"local"}
    if os.name == "posix":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_an_existing_configuration_is_never_replaced(config_file: Path) -> None:
    before = config_file.read_bytes()
    assert not ensure_source_config(config_file, app.SOURCE_CONFIG_EXAMPLE)
    assert config_file.read_bytes() == before


def test_configuration_from_0_9_24_still_loads(configured: Path) -> None:
    assert {source["id"] for source in app.SOURCE_REGISTRY.public_sources()} == {
        "gallery",
        "openapi",
        "keyed",
    }


def test_sources_are_saved_with_local_first(tmp_path: Path) -> None:
    path = tmp_path / "sources.json"
    write_source_config(path, {"zeta": {}, "Alpha": {}, "local": {}})
    assert list(json.loads(path.read_text(encoding="utf-8"))) == ["local", "Alpha", "zeta"]


def test_a_failed_change_restores_the_previous_sources(configured: Path) -> None:
    with pytest.raises(ValueError, match="HTTPS"):
        app.apply_source_config_change(lambda raw: {**raw, "bad": {"alias": "Bad", "source_url": "http://x"}})
    assert set(load_source_config(configured)) == set(SOURCES)
    assert "gallery" in app.SOURCE_CLIENTS


def test_unescaped_windows_paths_are_repaired(tmp_path: Path) -> None:
    path = tmp_path / "sources.json"
    path.write_text(
        '{"local": {"local_path": "C:\\Media\\Pictures", "local_password": "x"}}', encoding="utf-8"
    )
    assert load_source_config(path)["local"]["local_path"] == "C:\\Media\\Pictures"
    assert json.loads(path.read_text(encoding="utf-8"))["local"]["local_path"] == "C:\\Media\\Pictures"


def test_settings_from_the_old_text_files_are_moved(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    media = tmp_path / "media"
    media.mkdir()
    (tmp_path / "local.path").write_text(f"{media}\n", encoding="utf-8")
    (tmp_path / "local.password").write_text("old-secret\n", encoding="utf-8")
    monkeypatch.setattr(app, "ROOT", tmp_path)
    app.configure(tmp_path / "sources.json")
    assert app.local_enabled()
    assert app.read_local_root() == media.resolve()
    assert app.read_local_password() == "old-secret"
    assert not (tmp_path / "local.path").exists()
    assert not (tmp_path / "local.password").exists()
