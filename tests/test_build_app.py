# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The installers must not tell where they were built."""

from __future__ import annotations

from pathlib import Path

import build_app
import pytest

PUBLISHED = b"\x00" + str(Path.home() / ".cargo" / "registry" / "lib.rs").encode() + b"\x00"


@pytest.fixture
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    original = tmp_path / "package" / "_rust.pyd"
    original.parent.mkdir()
    original.write_bytes(b"code" + PUBLISHED + b"more")
    monkeypatch.setattr(build_app, "published_files", lambda: {"_rust.pyd": [original]})
    (tmp_path / "Veil").mkdir()
    return tmp_path / "Veil"


@pytest.mark.parametrize("encoding", ["utf-8", "utf-16-le"])
@pytest.mark.parametrize("place", [build_app.ROOT, Path.home()])
def test_a_path_of_the_builder_is_refused(folder: Path, place: Path, encoding: str) -> None:
    (folder / "program").write_bytes(b"code" + str(place / "secret.py").encode(encoding))
    with pytest.raises(SystemExit, match="program contains a path"):
        build_app.refuse_private_paths(folder)


def test_a_path_that_a_package_was_published_with_is_not_ours(folder: Path) -> None:
    """GitHub also builds the packages that we use, in folders with the same names."""
    (folder / "_rust.pyd").write_bytes(b"signed again" + PUBLISHED)
    build_app.refuse_private_paths(folder)


def test_a_further_path_in_such_a_file_is_still_refused(folder: Path) -> None:
    ours = str(Path.home() / "work" / "main.py").encode()
    (folder / "_rust.pyd").write_bytes(PUBLISHED + ours + b"\x00")
    with pytest.raises(SystemExit, match="contains a path"):
        build_app.refuse_private_paths(folder)
    (folder / "_rust.pyd").unlink()
    (folder / "other.pyd").write_bytes(PUBLISHED)
    with pytest.raises(SystemExit, match="contains a path"):
        build_app.refuse_private_paths(folder)
