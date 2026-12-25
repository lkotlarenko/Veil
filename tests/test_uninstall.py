# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Deleting what Veil made. tests/installed.py removes a whole installation."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from veil.core.folders import Folders
from veil.desktop import uninstall

pytestmark = pytest.mark.skipif(
    os.environ.get("CI") != "true",
    reason="deletes folders, so it only runs on computers that are thrown away",
)


@pytest.fixture
def folders(tmp_path: Path) -> Folders:
    made = Folders.for_user(str(tmp_path / "data")).create()
    for name in ("veil.db", "auth.json", "vault.key", "holiday.jpg"):
        (made.data / name).write_text("x")
    (made.data / "programs").mkdir()
    for folder in (made.files / "folio" / "books", made.files / "folio" / "extensions", made.cache / "folio",
                   made.household / "profiles" / "a", made.household / "shared" / "drop"):  # fmt: skip
        folder.mkdir(parents=True)
        (folder / "one").write_text("x")
    return made


def test_a_file_in_use_does_not_stop_the_removal(folders: Folders, monkeypatch: pytest.MonkeyPatch) -> None:
    """Windows refuses to delete a file that is open, such as the lock of the Veil that is ending."""
    delete = Path.unlink

    def unlink(path: Path, missing_ok: bool = False) -> None:
        if path.name == "veil.db":
            raise PermissionError("in use")
        delete(path, missing_ok)

    monkeypatch.setattr(Path, "unlink", unlink)
    uninstall.remove_data(folders)
    assert sorted(path.name for path in folders.data.iterdir()) == ["holiday.jpg", "veil.db"]
    assert not folders.files.exists() and not folders.household.exists() and not folders.cache.exists()


def test_settings_stay_if_somebody_keeps_them(folders: Folders) -> None:
    uninstall.remove_program_files(folders)
    assert (folders.data / "veil.db").exists() and not (folders.data / "programs").exists()
    assert (folders.files / "folio" / "books" / "one").exists()
    assert (folders.household / "profiles" / "a" / "one").exists()
