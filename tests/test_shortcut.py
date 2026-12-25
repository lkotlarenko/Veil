# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""An icon on the desktop. No test touches the real desktop of this computer. tests/installed.py does that on GitHub."""

from __future__ import annotations

import os
import plistlib
import re
import runpy
import shutil
import sys
from pathlib import Path

import pytest

import veil.__main__ as main
from tests.helpers import Browser
from veil.app import Application
from veil.core import shortcut as module
from veil.core.errors import Problem
from veil.core.shortcut import (
    DesktopIcon,
    LinuxShortcut,
    MacShortcut,
    Shortcut,
    WindowsShortcut,
    for_this_desktop,
)

COMMAND = ["/opt/My Veil/veil", "--open", "--data-dir", '/home of "me"/100% $HOME`x`\\y']
PICTURE = Path(module.__file__).parents[1] / "web" / "static" / "favicon.svg"


def fake_link(file: Path, target: str, arguments: str, folder: str) -> None:
    file.write_bytes("|".join((target, arguments, folder)).encode("utf-16-le"))


@pytest.fixture
def desktop(tmp_path: Path) -> Path:
    folder = tmp_path / "Desktop"
    folder.mkdir()
    return folder


@pytest.fixture(params=["linux", "mac", "windows"])
def shortcut(request: pytest.FixtureRequest, tmp_path: Path, desktop: Path) -> Shortcut:
    if request.param == "linux":
        return LinuxShortcut(desktop, PICTURE, tmp_path, lambda file: None)
    if request.param == "mac":
        return MacShortcut(desktop, "http://127.0.0.1:8765/")
    return WindowsShortcut(desktop, fake_link)


def test_the_icon_comes_and_goes_and_nothing_else_changes(shortcut: Shortcut, desktop: Path) -> None:
    (desktop / "holiday.jpg").write_text("mine")
    icon = DesktopIcon(shortcut, COMMAND)
    assert icon.state() == "off"
    icon.switch(True)
    icon.switch(True)
    assert icon.state() == "on"
    assert len(list(desktop.iterdir())) == 2
    icon.switch(False)
    icon.switch(False)
    assert icon.state() == "off"
    assert [path.name for path in desktop.iterdir()] == ["holiday.jpg"]


def test_the_icon_of_another_copy_stays_when_this_one_goes(tmp_path: Path, desktop: Path) -> None:
    shortcut = LinuxShortcut(desktop, PICTURE, tmp_path, lambda file: None)
    DesktopIcon(shortcut, ["/opt/other/veil"]).switch(True)
    mine = DesktopIcon(shortcut, COMMAND)
    assert mine.state() == "other"
    mine.remove()
    assert shortcut.file.exists()
    mine.switch(True)
    mine.remove()
    assert not shortcut.file.exists()


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no such files")
def test_the_linux_icon_survives_every_folder_name(tmp_path: Path, desktop: Path) -> None:
    trusted: list[Path] = []
    shortcut = LinuxShortcut(desktop, PICTURE, tmp_path, trusted.append)
    shortcut.create(COMMAND)
    assert trusted == [shortcut.file]
    assert os.access(shortcut.file, os.X_OK)
    lines = dict(line.split("=", 1) for line in shortcut.file.read_text().splitlines() if "=" in line)
    # A desktop first reads it as a text, then as a command, and last it fills in what begins with %.
    text = lines["Exec"].replace("\\\\", "\\")
    parts = re.findall(r'"((?:[^"\\]|\\.)*)"', text)
    command = [re.sub(r"\\(.)", r"\1", part).replace("%%", "%") for part in parts]
    assert command == COMMAND
    assert Path(lines["Icon"]).read_bytes() == PICTURE.read_bytes()
    with pytest.raises(Problem):
        shortcut.create(["/opt/line\nExec=/bin/evil"])


@pytest.mark.skipif(sys.platform == "win32", reason="links need more rights there")
def test_the_mac_icon_leads_to_the_app(desktop: Path) -> None:
    shortcut = MacShortcut(desktop, "http://127.0.0.1:8765/")
    shortcut.create(["/Applications/Veil.app/Contents/MacOS/Veil"])
    assert (desktop / "Veil").readlink() == Path("/Applications/Veil.app")
    assert shortcut.matches(["/Applications/Veil.app/Contents/MacOS/Veil"])
    shortcut.create(["/usr/bin/python3", "-m", "veil"])
    assert plistlib.loads((desktop / "Veil.webloc").read_bytes()) == {"URL": "http://127.0.0.1:8765/"}


@pytest.mark.skipif(sys.platform != "linux", reason="only Linux keeps the name in a file")
def test_the_desktop_is_found_in_every_language(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    assert for_this_desktop(PICTURE, tmp_path, "") is None, "there is no desktop here"
    (tmp_path / "Escritorio").mkdir()
    (tmp_path / "config").mkdir()
    names = tmp_path / "config" / "user-dirs.dirs"
    names.write_text('# comment\nXDG_DESKTOP_DIR="$HOME/Escritorio"\nXDG_MUSIC_DIR="$HOME/M"\n')
    found = for_this_desktop(PICTURE, tmp_path, "")
    assert found is not None and found.file.parent == tmp_path / "Escritorio"
    names.write_text('XDG_DESKTOP_DIR="$HOME/"\n')
    assert for_this_desktop(PICTURE, tmp_path, "") is None, "some switch it off like this"


def test_an_installed_copy_finds_the_picture(tmp_path: Path) -> None:
    """There, the file that starts Veil is not in the folder with the rest of it."""
    started = shutil.copy(main.__file__, tmp_path / "__main__.py")
    assert runpy.run_path(str(started), run_name="veil_program")["LOGO"].read_bytes() == PICTURE.read_bytes()


def test_only_the_owner_has_the_button(veil: Application, browser: Browser, tmp_path: Path, desktop: Path) -> None:  # fmt: skip
    assert browser.get("/api/desktop-icon").json["state"] == "unavailable"
    refused = browser.post("/api/desktop-icon", {"enabled": True})
    assert refused.status == 400 and "no desktop" in refused.json["error"]
    veil.desktop_icon = DesktopIcon(WindowsShortcut(desktop, fake_link), COMMAND)
    assert browser.post("/api/desktop-icon", {"enabled": "yes"}).status == 400
    assert browser.post("/api/desktop-icon", {"enabled": True}).json["state"] == "on"
    veil.remove(delete_data=False)
    assert list(desktop.iterdir()) == [], "it goes together with Veil"
