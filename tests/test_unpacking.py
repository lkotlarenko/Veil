# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Archives from the internet that try to write somewhere else, to fill the disk or to fill the memory."""

from __future__ import annotations

import io
import lzma
import os
import stat
import tarfile
import tracemalloc
import zipfile
from collections.abc import Callable
from pathlib import Path

import pytest

from veil.core import unpacking
from veil.core.errors import Problem
from veil.core.unpacking import Unpacked, archive_ending, unpack

Entry = tuple[str, bytes]


def zipped(
    path: Path, *entries: Entry, mode: int = stat.S_IFREG | 0o644, method: int = zipfile.ZIP_DEFLATED
) -> Path:
    with zipfile.ZipFile(path, "w", method) as archive:
        for name, content in entries:
            info = zipfile.ZipInfo(name)
            info.external_attr = mode << 16
            info.compress_type = method
            archive.writestr(info, content)
    return path


def tarred(
    path: Path, *entries: Entry, change: Callable[[tarfile.TarInfo], None] = lambda info: None
) -> Path:
    how = {".gz": "w:gz", ".bz2": "w:bz2", ".xz": "w:xz"}.get(path.suffix, "w")
    with tarfile.open(path, how) as archive:  # type: ignore[call-overload]
        for name, content in entries:
            info = tarfile.TarInfo(name)
            info.size = len(content)
            change(info)
            archive.addfile(info, io.BytesIO(content))
    return path


def go(path: Path, target: Path) -> Unpacked:
    return unpack(path, target, check=lambda: None, tell=lambda part: None)


def refused(path: Path, target: Path, match: str = ".") -> None:
    before = set(target.parent.rglob("*"))
    with pytest.raises(Problem, match=match):
        go(path, target)
    assert set(target.parent.rglob("*")) == before, "nothing stays"


@pytest.mark.parametrize("ending", [".zip", ".tar", ".tar.gz", ".tar.bz2", ".tar.xz"])
def test_files_come_out(tmp_path: Path, ending: str) -> None:
    entries = (
        ("Trip/Day 1/a.txt", b"a" * 300_000),
        ("Trip/b.txt", b""),
        ("./Straße.txt", b"c"),
        ("x" * 140 + ".txt", b"long"),
    )
    path = tmp_path / f"Trip{ending}"
    (zipped if ending == ".zip" else tarred)(path, *entries)
    told: list[float] = []
    result = unpack(path, tmp_path / "out", check=lambda: None, tell=told.append)
    assert result == Unpacked(4, 300_005)
    assert (tmp_path / "out/Trip/Day 1/a.txt").read_bytes() == b"a" * 300_000
    assert (tmp_path / "out/Straße.txt").read_bytes() == b"c"
    assert (tmp_path / ("out/" + "x" * 140 + ".txt")).read_bytes() == b"long"
    assert told and told[-1] == 1.0
    assert archive_ending(path.name) == ending


@pytest.mark.parametrize(
    "name",
    ["../a", "a/../../b", "/etc/a", "C:/a", "C:a", "a\\..\\b", "\\\\server\\share", "/".join("a" * 30)],
)
@pytest.mark.parametrize("ending", [".zip", ".tar"])
def test_no_name_leads_out_of_the_folder(tmp_path: Path, name: str, ending: str) -> None:
    path = tmp_path / f"bad{ending}"
    (zipped if ending == ".zip" else tarred)(path, ("fine.txt", b"x"), (name, b"x"))
    refused(path, tmp_path / "out", "outside")


@pytest.mark.parametrize("name", ["CON.txt", "a/nul", "a?b", ".hidden", "end. "])
def test_difficult_names_are_changed(tmp_path: Path, name: str) -> None:
    go(tarred(tmp_path / "a.tar", (name, b"x")), tmp_path / "out")
    (path,) = [entry for entry in (tmp_path / "out").rglob("*") if entry.is_file()]
    assert path.name not in {"CON.txt", "nul", "a?b", ".hidden", "end. "}


@pytest.mark.parametrize(
    "kind",
    [
        tarfile.SYMTYPE,
        tarfile.LNKTYPE,
        tarfile.CHRTYPE,
        tarfile.BLKTYPE,
        tarfile.FIFOTYPE,
        tarfile.GNUTYPE_SPARSE,
        b"Z",
    ],
)
def test_a_tar_file_with_links_or_devices_is_refused(tmp_path: Path, kind: bytes) -> None:
    def change(info: tarfile.TarInfo) -> None:
        if info.name == "link":
            info.type, info.linkname, info.size = kind, "/etc/passwd", 0

    refused(
        tarred(tmp_path / "a.tar", ("fine", b"x"), ("link", b""), ("link/b", b"x"), change=change),
        tmp_path / "out",
        match="links or devices",
    )


@pytest.mark.parametrize("mode", [stat.S_IFLNK, stat.S_IFIFO, stat.S_IFCHR])
def test_a_zip_file_with_links_or_devices_is_refused(tmp_path: Path, mode: int) -> None:
    refused(
        zipped(tmp_path / "a.zip", ("link", b"/etc/passwd"), mode=mode | 0o777), tmp_path / "out", "links"
    )


@pytest.mark.skipif(os.name == "nt", reason="Windows has other rights")
def test_rights_are_not_taken_over(tmp_path: Path) -> None:
    def change(info: tarfile.TarInfo) -> None:
        info.mode, info.uid = 0o6777, 0

    go(tarred(tmp_path / "a.tar", ("run.sh", b"x"), change=change), tmp_path / "out")
    assert stat.S_IMODE((tmp_path / "out/run.sh").stat().st_mode) & 0o6111 == 0


@pytest.mark.parametrize("ending", [".zip", ".tar.gz", ".tar.bz2", ".tar.xz"])
def test_a_bomb_ends_early(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ending: str) -> None:
    monkeypatch.setattr(unpacking, "FREE", 1_000_000)
    monkeypatch.setattr(unpacking, "RATIO", 1)
    path = tmp_path / f"bomb{ending}"
    (zipped if ending == ".zip" else tarred)(path, ("a", b"\0" * 3_000_000))
    refused(path, tmp_path / "out", "much larger")


def test_the_disk_keeps_its_reserve(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(unpacking, "has_room", lambda folder, needed: False)
    refused(zipped(tmp_path / "a.zip", ("a", b"x")), tmp_path / "out", "disk space")


@pytest.mark.parametrize("ending", [".zip", ".tar"])
def test_the_number_of_files_has_an_end(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ending: str) -> None:
    monkeypatch.setattr(unpacking, "MAX_FILES", 5)
    path = tmp_path / f"many{ending}"
    make = zipped if ending == ".zip" else tarred
    refused(make(path, *((f"{number}", b"") for number in range(6))), tmp_path / "out", "more than 5")
    # Folders count as well, also those that are only named in a path.
    refused(make(path, ("a/b/c/d/e/f", b""), ("g", b"")), tmp_path / "out")


@pytest.mark.parametrize(
    "names", [("a", "A"), ("a", "a/b"), ("a/b", "a"), ("a?", "a*"), ("e\u0301", "\u00e9")]
)
@pytest.mark.parametrize("ending", [".zip", ".tar"])
def test_no_entry_replaces_another(tmp_path: Path, names: tuple[str, str], ending: str) -> None:
    path = tmp_path / f"same{ending}"
    (zipped if ending == ".zip" else tarred)(path, *((name, b"x") for name in names))
    refused(path, tmp_path / "out", "same name")


def test_a_password_is_explained(tmp_path: Path) -> None:
    path = zipped(tmp_path / "a.zip", ("a", b"x"))
    data = bytearray(path.read_bytes())
    for sign, place in ((b"PK\3\4", 6), (b"PK\1\2", 8)):
        data[data.index(sign) + place] |= 1
    path.write_bytes(data)
    refused(path, tmp_path / "out", "password")


def test_a_giant_note_never_gets_into_the_memory(tmp_path: Path) -> None:
    """Python reads the long name of a TAR entry completely, and a packed file can claim any length."""
    info = tarfile.TarInfo("././@LongLink")
    info.type, info.size = tarfile.GNUTYPE_LONGNAME, 400_000_000
    packer = lzma.LZMACompressor()
    data = packer.compress(info.tobuf(tarfile.GNU_FORMAT))
    for _ in range(400):
        data += packer.compress(bytes(1_000_000))
    path = tmp_path / "note.tar.xz"
    path.write_bytes(data + packer.flush())
    tracemalloc.start()
    refused(path, tmp_path / "out")
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert peak < 20_000_000


def test_a_giant_table_of_contents_is_not_loaded(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(unpacking, "MAX_LIST", 100)
    refused(zipped(tmp_path / "a.zip", ("a" * 100, b"x")), tmp_path / "out")


def test_xz_may_not_ask_for_much_memory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tarred(tmp_path / "a.tar.xz", ("a", b"x"))
    monkeypatch.setattr(unpacking, "XZ_MEMORY", 1024 * 1024)
    refused(path, tmp_path / "out")


@pytest.mark.parametrize("ending", [".zip", ".tar", ".tar.gz", ".tar.xz"])
def test_damaged_archives_are_explained(tmp_path: Path, ending: str) -> None:
    good = (zipped if ending == ".zip" else tarred)(
        tmp_path / f"good{ending}", ("a.txt", os.urandom(90_000)), ("b", b"b")
    )
    data = good.read_bytes()
    bent = bytearray(data)
    bent[len(data) // 2] ^= 0xFF
    path = tmp_path / f"bad{ending}"
    for wrong in (b"", b"nothing", data[: len(data) // 2], *([bytes(bent)] if ending != ".tar" else [])):
        path.write_bytes(wrong)
        refused(path, tmp_path / "out")


def test_stopping_leaves_nothing(tmp_path: Path) -> None:
    count = 0

    def check() -> None:
        nonlocal count
        count += 1
        if count > 3:
            raise KeyboardInterrupt

    path = zipped(tmp_path / "a.zip", ("a", b"x"), ("b", b"x"), ("c", b"x"))
    with pytest.raises(KeyboardInterrupt):
        unpack(path, tmp_path / "out", check=check, tell=lambda part: None)
    assert not (tmp_path / "out").exists()


def test_an_existing_folder_is_not_touched(tmp_path: Path) -> None:
    (tmp_path / "out").mkdir()
    (tmp_path / "out/mine.txt").write_text("mine")
    with pytest.raises(FileExistsError):
        go(zipped(tmp_path / "a.zip", ("mine.txt", b"x")), tmp_path / "out")
    assert (tmp_path / "out/mine.txt").read_text() == "mine"


@pytest.mark.parametrize(
    ("name", "ending"),
    [("a.ZIP", ".zip"), ("a.tar.GZ", ".tar.gz"), ("a.gz", ""), ("a.7z", ""), ("zip", ""), ("a.tgz", ".tgz")],
)
def test_archives_are_known_by_their_ending(name: str, ending: str) -> None:
    assert archive_ending(name) == ending
