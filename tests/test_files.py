# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Files that another program holds open for a moment, such as a virus scanner on Windows."""

from __future__ import annotations

import os
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from veil.core import filing, snapshot
from veil.core.errors import Problem
from veil.core.versions import State, Versions
from veil.security import files
from veil.security.files import write_private


@pytest.fixture
def busy(monkeypatch: pytest.MonkeyPatch) -> Callable[[str, int], None]:
    """Let Windows refuse something with a path for the next times."""

    def refuse(action: str, times: int) -> None:
        real, left = getattr(Path, action), [times]

        def refused(path: Path, *more: Any, **options: Any) -> Any:
            if left[0]:
                left[0] -= 1
                raise PermissionError(13, "Access is denied")
            return real(path, *more, **options)

        monkeypatch.setattr(Path, action, refused)

    monkeypatch.setattr(files, "WINDOWS", True, raising=False)
    monkeypatch.setattr(files, "PATIENCE", 0.5, raising=False)
    return refuse


def test_a_file_that_somebody_reads_is_replaced_a_moment_later(tmp_path: Path) -> None:
    """Without anything pretended: on Windows, the open file really is in the way."""
    file = tmp_path / "state.json"
    file.write_bytes(b"old")
    reader = file.open("rb")
    threading.Timer(0.3, reader.close).start()
    write_private(file, b"new")
    assert file.read_bytes() == b"new"


def test_replacing_a_busy_file_is_tried_again(tmp_path: Path, busy: Callable[[str, int], None]) -> None:
    busy("replace", 3)
    write_private(tmp_path / "state.json", b"new")
    assert [path.name for path in tmp_path.iterdir()] == ["state.json"]


def test_a_file_that_stays_busy_is_reported(tmp_path: Path, busy: Callable[[str, int], None]) -> None:
    busy("replace", 1_000_000)
    with pytest.raises(PermissionError):
        write_private(tmp_path / "state.json", b"new")
    assert list(tmp_path.iterdir()) == []


def test_a_busy_state_is_not_taken_for_a_lost_one(tmp_path: Path, busy: Callable[[str, int], None]) -> None:
    """An empty state would forget which versions failed and which old updates to refuse."""
    versions = Versions(tmp_path / "app", tmp_path / "installed")
    versions.save(State(current="0.16.0", sequence=7, failed_versions={"0.17.0": 1.0}))
    busy("open", 3)
    state = versions.load()
    assert (state.current, state.sequence, list(state.failed_versions)) == ("0.16.0", 7, ["0.17.0"])


def test_the_data_comes_back_although_a_file_is_busy(
    tmp_path: Path, busy: Callable[[str, int], None]
) -> None:
    data, copy = tmp_path / "data", tmp_path / "copy"
    data.mkdir()
    (data / "veil.db").write_text("before")
    busy("replace", 2)
    snapshot.take(data, copy)
    (data / "veil.db").write_text("after")
    busy("replace", 2)
    snapshot.put_back(copy, data)
    assert (data / "veil.db").read_text() == "before"


# --- A new place for a file ---


def test_a_file_never_takes_the_place_of_another(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    source, taken = tmp_path / "a.txt", tmp_path / "b.txt"
    source.write_text("a")
    taken.write_text("b")
    assert not filing.move_new(source, taken)
    # Another program makes the same file at that very moment.
    monkeypatch.setattr(os.path, "lexists", lambda path: False)
    assert not filing.move_new(source, taken)
    assert (source.read_text(), taken.read_text()) == ("a", "b")
    assert filing.move_new(source, tmp_path / "c.txt") and (tmp_path / "c.txt").read_text() == "a"


@pytest.mark.parametrize("name", [".hidden.txt", "a\0b.txt", ".."])
def test_a_file_never_gets_a_strange_name(tmp_path: Path, name: str) -> None:
    source = tmp_path / "a.txt"
    source.write_text("a")
    with pytest.raises(Problem):
        filing.move_new(source, tmp_path / name)
    assert [path.name for path in tmp_path.iterdir()] == ["a.txt"]


def test_a_move_that_fails_leaves_nothing_behind(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    source = tmp_path / "a.txt"
    source.write_text("a")

    def refuse(self: Path, target: Path) -> Path:
        raise OSError("another drive")

    monkeypatch.setattr(Path, "replace", refuse)
    with pytest.raises(OSError, match="another drive"):
        filing.move_new(source, tmp_path / "b.txt")
    assert [path.name for path in tmp_path.iterdir()] == ["a.txt"]
