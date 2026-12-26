# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Archives that try to write somewhere else or to fill the disk."""

from __future__ import annotations

import os
import shutil
import stat
import zipfile
from pathlib import Path

import pytest

from veil.security import unpack
from veil.security.unpack import BadArchive, unpack_zip


def archive(path: Path, entries: dict[str, bytes], mode: int = stat.S_IFREG | 0o644) -> Path:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zipped:
        for name, content in entries.items():
            entry = zipfile.ZipInfo("placeholder")
            entry.filename = entry.orig_filename = name
            entry.external_attr = mode << 16
            entry.create_system = 3
            zipped.writestr(entry, content)
    return path


def test_files_folders_and_the_right_to_run_arrive(tmp_path: Path) -> None:
    file = archive(tmp_path / "a.zip", {"veil-app": b"program"}, stat.S_IFREG | 0o755)
    with zipfile.ZipFile(file, "a") as zipped:
        zipped.writestr("lib/", b"")
        zipped.writestr("lib/deep/data.txt", b"text")
    unpack_zip(file, tmp_path / "new")
    assert (tmp_path / "new" / "lib" / "deep" / "data.txt").read_bytes() == b"text"
    if os.name == "posix":
        assert stat.S_IMODE((tmp_path / "new" / "veil-app").stat().st_mode) == 0o700
        assert stat.S_IMODE((tmp_path / "new" / "lib" / "deep" / "data.txt").stat().st_mode) == 0o600


@pytest.mark.parametrize(
    "name",
    [
        "../evil", "a/../../evil", "/etc/evil", "C:/evil", "C:evil", "\\\\server\\share", "a\\..\\evil", "..", ".", "a//b",
        "file.txt:stream", "nul", "a/CON.txt", "com1.dll", "trailing.", "trailing ", "line\nbreak", "x" * 300, "d/" * 30 + "x",
    ],
)  # fmt: skip
def test_names_that_lead_elsewhere_are_refused_before_anything_is_written(tmp_path: Path, name: str) -> None:
    file = archive(tmp_path / "a.zip", {"good.txt": b"good", name: b"evil"})
    with pytest.raises(BadArchive):
        unpack_zip(file, tmp_path / "new")
    assert [path for path in tmp_path.rglob("*") if path.is_file()] == [file]


@pytest.mark.parametrize("kind", [stat.S_IFLNK, stat.S_IFIFO, stat.S_IFCHR, stat.S_IFSOCK])
def test_links_and_devices_are_refused(tmp_path: Path, kind: int) -> None:
    file = archive(tmp_path / "a.zip", {"link": b"/etc/passwd"}, kind | 0o777)
    with pytest.raises(BadArchive):
        unpack_zip(file, tmp_path / "new")
    assert list((tmp_path / "new").iterdir()) == []


def test_two_names_for_one_file_are_refused(tmp_path: Path) -> None:
    file = archive(tmp_path / "a.zip", {"Veil": b"1", "veil": b"2"})
    with pytest.raises(BadArchive):
        unpack_zip(file, tmp_path / "new")


def test_bombs_are_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(unpack, "MAX_UNPACKED", 1_000_000)
    file = archive(tmp_path / "a.zip", {"bomb": bytes(2_000_000)})
    with pytest.raises(BadArchive):
        unpack_zip(file, tmp_path / "one")
    monkeypatch.setattr(unpack, "MAX_FILES", 10)
    file = archive(tmp_path / "b.zip", {f"file{number}": b"" for number in range(11)})
    with pytest.raises(BadArchive):
        unpack_zip(file, tmp_path / "two")


def test_a_wrong_size_in_the_table_does_not_help(tmp_path: Path) -> None:
    file = archive(tmp_path / "a.zip", {"bomb": bytes(500_000)})
    data = file.read_bytes().replace((500_000).to_bytes(4, "little"), (10).to_bytes(4, "little"))
    file.write_bytes(data)
    with pytest.raises(BadArchive):
        unpack_zip(file, tmp_path / "new")
    assert sum(path.stat().st_size for path in (tmp_path / "new").rglob("*")) <= 10


def test_nonsense_and_existing_folders_are_refused(tmp_path: Path) -> None:
    (tmp_path / "a.zip").write_bytes(b"no archive")
    with pytest.raises(BadArchive):
        unpack_zip(tmp_path / "a.zip", tmp_path / "new")
    with pytest.raises(FileExistsError):
        unpack_zip(archive(tmp_path / "b.zip", {"a": b""}), tmp_path / "new")


def test_a_kind_of_compression_that_needs_much_memory_is_refused(tmp_path: Path) -> None:
    with zipfile.ZipFile(tmp_path / "a.zip", "w", zipfile.ZIP_LZMA) as zipped:
        zipped.writestr("good.txt", b"good")
    with pytest.raises(BadArchive):
        unpack_zip(tmp_path / "a.zip", tmp_path / "new")


def test_a_damaged_archive_is_called_damaged_wherever_the_damage_is(tmp_path: Path) -> None:
    data = archive(tmp_path / "a.zip", {"a.txt": b"tea and milk " * 40, "b.txt": os.urandom(40)}).read_bytes()
    for at in range(len(data)):
        for sign in (0xFF, 0x01, 0x80):
            broken = bytearray(data)
            broken[at] ^= sign
            (tmp_path / "b.zip").write_bytes(broken)
            try:
                unpack_zip(tmp_path / "b.zip", tmp_path / "new")
            except BadArchive:
                pass
            shutil.rmtree(tmp_path / "new")
