# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
from __future__ import annotations

import shutil
import subprocess
import tarfile
from pathlib import Path

import pytest
import release_pack

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = [
    "sources.json",
    "sources.json.backup-20260101-000000",
    "auth.json",
    "local.path",
    "local.password",
    ".env",
    ".env.production",
    "server.key",
    "server.pem",
    "debug.log",
    "notes.txt",
    ".git/config",
    ".claude/settings.local.json",
    "docs/sources.json",
    "src/veil/web/static/.env.js",
    "src/veil/__pycache__/app.cpython-311.pyc",
    "veil.db",
    "src/veil/veil.db",
    "vault.key",
]


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """A copy of the releasable files."""
    copy = tmp_path / "project"
    for relative in release_pack.release_files(ROOT):
        (copy / relative).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / relative, copy / relative)
    return copy


def names(archive: Path) -> set[str]:
    with tarfile.open(archive) as tar:
        return {member.name.split("/", 1)[1] for member in tar.getmembers()}


@pytest.mark.parametrize("private", PRIVATE)
def test_private_files_never_enter_the_archive(project: Path, tmp_path: Path, private: str) -> None:
    target = project / private
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("MARKER", encoding="utf-8")
    try:
        archive = release_pack.build(project, tmp_path / "out")
    except SystemExit as refused:
        assert "private file" in str(refused)
        return
    assert private not in names(archive)


def test_listing_a_private_file_by_mistake_is_refused(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (project / "sources.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(release_pack, "ALLOWED_FILES", (*release_pack.ALLOWED_FILES, "sources.json"))
    with pytest.raises(SystemExit, match="private file"):
        release_pack.release_files(project)


def test_archive_is_complete_and_repeatable(project: Path, tmp_path: Path) -> None:
    first = release_pack.build(project, tmp_path / "one")
    second = release_pack.build(project, tmp_path / "two")
    assert first.read_bytes() == second.read_bytes()
    assert {
        "scripts/start.py",
        "LICENSE",
        "THIRD_PARTY_NOTICES.md",
        "src/veil/web/static/shell/main.js",
        "src/veil/addons/booru/ui/index.js",
    } <= names(first)


def test_every_file_of_the_project_is_in_the_archive() -> None:
    """A release runs all tests from its own archive. A file that only Git has would stop it at the very end."""
    git = shutil.which("git")
    if not git or not (ROOT / ".git").exists():
        pytest.skip("This is not a copy with Git, such as an unpacked release.")
    found = subprocess.run([git, "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True, timeout=60)
    packed = {path.as_posix() for path in release_pack.release_files(ROOT)}
    assert {name for name in found.stdout.decode().split("\0") if name} - packed == set()


def test_a_missing_file_stops_the_release(project: Path) -> None:
    (project / "LICENSE").unlink()
    with pytest.raises(SystemExit, match="LICENSE"):
        release_pack.release_files(project)
