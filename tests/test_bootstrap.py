# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The first start. No test downloads anything."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import pytest

import bootstrap


@pytest.fixture
def commands(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    """Use an empty folder and record commands instead of running them."""
    environment = tmp_path / ".venv"
    requirements = tmp_path / "requirements.txt"
    requirements.write_text("one==1")
    for name, value in (("ROOT", tmp_path), ("ENVIRONMENT", environment), ("REQUIREMENTS", requirements),
                        ("STAMP", environment / "veil-setup"), ("PYTHON", environment / "python")):  # fmt: skip
        monkeypatch.setattr(bootstrap, name, value)
    seen: list[list[str]] = []

    def run(command: list[str], **options: Any) -> subprocess.CompletedProcess[bytes]:
        seen.append(command)
        environment.mkdir(exist_ok=True)
        (environment / "pyvenv.cfg").touch()
        (environment / "python").touch()
        return subprocess.CompletedProcess(command, 1 if "broken" in requirements.read_text() else 0)

    monkeypatch.setattr(subprocess, "run", run)
    return seen


def test_setup_runs_once_and_again_after_an_update(commands: list[list[str]], tmp_path: Path) -> None:
    assert not bootstrap.is_ready()
    bootstrap.set_up()
    assert bootstrap.is_ready()
    assert "--require-hashes" in commands[1] and "--only-binary" in commands[1]
    (tmp_path / "requirements.txt").write_text("one==2")
    assert not bootstrap.is_ready()


def test_a_failed_setup_is_explained_and_repeated(commands: list[list[str]], tmp_path: Path) -> None:
    (tmp_path / "requirements.txt").write_text("broken")
    with pytest.raises(SystemExit, match="could not be set up"):
        bootstrap.set_up()
    assert not bootstrap.is_ready()


def test_a_folder_of_the_user_is_not_deleted(commands: list[list[str]], tmp_path: Path) -> None:
    (tmp_path / ".venv").mkdir()
    (tmp_path / ".venv" / "mine.txt").touch()
    with pytest.raises(SystemExit, match="not made by Veil"):
        bootstrap.set_up()
    assert (tmp_path / ".venv" / "mine.txt").exists()
    assert commands == []
