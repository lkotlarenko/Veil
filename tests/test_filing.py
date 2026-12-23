# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""New files in folders of the user: nothing is ever replaced, and other programs can read the result as usual."""

from __future__ import annotations

import os
import stat
import sys
from pathlib import Path

import pytest

from veil.core import filing

unix = pytest.mark.skipif(sys.platform == "win32", reason="Windows has other rights for files")


@pytest.fixture
def taken_late(monkeypatch: pytest.MonkeyPatch) -> None:
    """Another program takes the name after Veil looked, and before it writes."""
    monkeypatch.setattr(os.path, "lexists", lambda path: False)


@pytest.mark.usefixtures("taken_late")
def test_a_name_that_is_taken_in_the_last_moment_stays(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("theirs")
    source = tmp_path / "new.txt"
    source.write_text("mine")
    assert not filing.save_new(tmp_path, "a.txt", lambda file: file.write(b"mine"))
    assert not filing.move_new(source, tmp_path / "a.txt")
    assert (tmp_path / "a.txt").read_text() == "theirs" and source.read_text() == "mine"
    assert sorted(path.name for path in tmp_path.iterdir()) == ["a.txt", "new.txt"]


@unix
@pytest.mark.usefixtures("taken_late")
def test_a_link_never_leads_a_new_file_elsewhere(tmp_path: Path) -> None:
    folder, target = tmp_path / "folder", tmp_path / "elsewhere"
    folder.mkdir()
    (folder / "a.txt").symlink_to(target)
    source = folder / "new.txt"
    source.write_text("mine")
    assert not filing.save_new(folder, "a.txt", lambda file: file.write(b"mine"))
    assert not filing.move_new(source, folder / "a.txt")
    assert not target.exists() and (folder / "a.txt").is_symlink()


@unix
@pytest.mark.parametrize(("mask", "mode"), [(0o022, 0o644), (0o002, 0o664), (0o077, 0o600)])
def test_the_rights_are_the_ones_that_the_user_chose(tmp_path: Path, mask: int, mode: int) -> None:
    before = os.umask(mask)
    try:
        assert filing.save_new(tmp_path, "a.txt", lambda file: file.write(b"text"))
    finally:
        os.umask(before)
    assert stat.S_IMODE((tmp_path / "a.txt").stat().st_mode) == mode


@pytest.mark.skipif(os.name == "nt", reason="links need special rights on Windows")
def test_a_link_that_leads_nowhere_keeps_its_name(tmp_path: Path) -> None:
    (tmp_path / "new.txt").write_text("mine")
    (tmp_path / "a.txt").symlink_to(tmp_path / "gone")
    assert not filing.move_new(tmp_path / "new.txt", tmp_path / "a.txt")
    assert (tmp_path / "new.txt").read_text() == "mine" and (tmp_path / "a.txt").is_symlink()
