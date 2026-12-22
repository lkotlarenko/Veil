# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The first start of a source folder. No test downloads anything."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import pytest
import start


@pytest.fixture
def commands(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    """Use an empty folder and record commands instead of running them."""
    environment = tmp_path / ".venv"
    requirements = tmp_path / "requirements.txt"
    requirements.write_text("one==1")
    for name, value in (("ROOT", tmp_path), ("ENVIRONMENT", environment), ("REQUIREMENTS", requirements),
                        ("STAMP", environment / "veil-setup"), ("PYTHON", environment / "python")):  # fmt: skip
        monkeypatch.setattr(start, name, value)
    seen: list[list[str]] = []

    def run(command: list[str], **options: Any) -> subprocess.CompletedProcess[str]:
        seen.append(command)
        environment.mkdir(exist_ok=True)
        (environment / "pyvenv.cfg").touch()
        (environment / "python").touch()
        site = ascii(str(environment)) if "-c" in command else ""
        return subprocess.CompletedProcess(command, 1 if "broken" in requirements.read_text() else 0, site)

    monkeypatch.setattr(subprocess, "run", run)
    return seen


def test_setup_runs_once_and_again_after_an_update(commands: list[list[str]], tmp_path: Path) -> None:
    assert not start.is_ready()
    start.set_up()
    assert start.is_ready()
    assert "--require-hashes" in commands[1] and "--only-binary" in commands[1]
    assert (tmp_path / ".venv" / "veil.pth").read_text(encoding="utf-8") == f"{tmp_path / 'src'}\n"
    (tmp_path / "requirements.txt").write_text("one==2")
    assert not start.is_ready()


def test_a_failed_setup_is_explained_and_repeated(
    commands: list[list[str]], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "requirements.txt").write_text("broken")
    with pytest.raises(SystemExit):
        start.set_up()
    assert "could not be set up" in capsys.readouterr().err
    assert not start.is_ready()


def test_a_folder_of_the_user_is_not_deleted(
    commands: list[list[str]], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / ".venv").mkdir()
    (tmp_path / ".venv" / "mine.txt").touch()
    with pytest.raises(SystemExit):
        start.set_up()
    assert "not made by Veil" in capsys.readouterr().err
    assert (tmp_path / ".venv" / "mine.txt").exists()
    assert commands == []
