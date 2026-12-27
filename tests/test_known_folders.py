# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Where the browser looks for files first: with the downloads of this person, never in the folder of Veil."""

from __future__ import annotations

import os
import sys
import webbrowser
from pathlib import Path
from typing import Any

import pytest

from veil.core import browser, known_folders
from veil.core.picker import places


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    (tmp_path / "config").mkdir()
    return tmp_path


def test_the_names_are_in_the_language_of_the_person(home: Path) -> None:
    assert known_folders.downloads_folder() == home, "there is none"
    (home / "Downloads").mkdir()
    assert known_folders.downloads_folder() == home / "Downloads"
    text = 'XDG_DESKTOP_DIR="$HOME/Área de trabalho"\nXDG_DOWNLOAD_DIR="$HOME/Transferências"\n'
    (home / "config" / "user-dirs.dirs").write_text(text, "utf-8")
    assert known_folders.downloads_folder() == home, "it was deleted"
    (home / "Transferências").mkdir()
    assert known_folders.downloads_folder() == home / "Transferências" == places()[1]
    assert known_folders.desktop_folder() == home / "Área de trabalho"


def test_a_browser_begins_with_the_downloads(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (home / "Downloads").mkdir()
    started: list[Any] = []

    class Opener:
        def __init__(self, command: list[str], environment: dict[str, str], folder: Path) -> None:
            started.append((command[-1], folder))

        def wait(self) -> int:
            return 0

    monkeypatch.setattr(browser, "find_binary", lambda name: Path("/usr/bin") / name)
    monkeypatch.setattr(browser, "OwnProgram", Opener)
    monkeypatch.setattr(browser, "screen_environment", dict)  # It asks a program of Linux.
    browser.open_page("http://127.0.0.1:1/")
    assert started == [("http://127.0.0.1:1/", home / "Downloads")]


@pytest.mark.parametrize("chosen", [True, False])
def test_the_same_on_windows(home: Path, monkeypatch: pytest.MonkeyPatch, chosen: bool) -> None:
    (home / "Downloads").mkdir()
    started: list[Any] = []

    def startfile(address: str, *, cwd: Path) -> None:
        if not chosen:
            raise OSError("no browser")
        started.append((address, cwd))

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(browser, "downloads_folder", lambda: home / "Downloads")
    monkeypatch.setattr(os, "startfile", startfile, raising=False)
    monkeypatch.setattr(webbrowser, "open", lambda address: started.append((address, None)))
    browser.open_page("http://127.0.0.1:1/")
    assert started == [("http://127.0.0.1:1/", home / "Downloads" if chosen else None)]


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows knows where its folders are")
def test_windows_says_where_they_are() -> None:
    found = known_folders.downloads_folder()
    assert found.is_dir() and Path(sys.executable).parent not in (found, *found.parents)
