# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The installers must not tell where they were built."""

from __future__ import annotations

import importlib.metadata
import sys
import tomllib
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


@pytest.mark.skipif(sys.platform == "win32", reason="needs links")
def test_python_of_macos_becomes_one_plain_file(tmp_path: Path) -> None:
    """Without its links, a framework is a folder that macOS refuses to sign."""
    inner = tmp_path / "_internal"
    versions = inner / "Python.framework" / "Versions"
    (versions / "3.14").mkdir(parents=True)
    (versions / "3.14" / "Python").write_bytes(b"code")
    (versions / "Current").symlink_to("3.14")
    (inner / "Python.framework" / "Python").symlink_to("Versions/Current/Python")
    (inner / "Python").symlink_to("Python.framework/Versions/3.14/Python")
    build_app.replace_links(tmp_path)
    assert [path.name for path in inner.rglob("*")] == ["Python"]
    assert (inner / "Python").read_bytes() == b"code" and not (inner / "Python").is_symlink()


def test_every_licence_text_of_a_package_is_included(tmp_path: Path) -> None:
    """The texts of cryptography only differ in how their names end."""
    build_app.add_licences(tmp_path / "licences")
    names = {path.name for path in (tmp_path / "licences").glob("cryptography*")}
    assert names == {
        "cryptography-LICENSE.txt",
        "cryptography-LICENSE.APACHE.txt",
        "cryptography-LICENSE.BSD.txt",
    }
    installed = {str(package.name).lower() for package in importlib.metadata.distributions()}
    for package in installed & set(build_app.RUNTIME):
        assert list((tmp_path / "licences").glob(f"{package}-*")), package


def test_a_package_has_every_file_that_is_no_module() -> None:
    """A page or a script that is missing from the list only fails on the computers of other people."""
    settings = tomllib.loads((build_app.ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    source = build_app.ROOT / "src" / "veil"
    packed = {
        path
        for pattern in settings["tool"]["setuptools"]["package-data"]["veil"]
        for path in source.glob(f"{pattern}/*" if pattern.endswith("**") else pattern)
    }
    others = {
        path
        for path in source.rglob("*")
        if path.is_file() and path.suffix not in {".py", ".pyc"} and path.name != "py.typed"
    }
    assert sorted(others - packed) == []


def test_a_build_without_a_library_is_refused(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(build_app, "RUNTIME", ("pillow", "not-installed-here"))
    with pytest.raises(SystemExit, match="Install not-installed-here first"):
        build_app.build(tmp_path / "dist")
    assert not (tmp_path / "dist").exists()
