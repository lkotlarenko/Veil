# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Puts an icon of Veil on the desktop of this computer, and takes it away again.

It is one normal file that people can also delete themselves: a ``.desktop`` file on Linux, a shortcut on Windows and a
link to the app on macOS. Opening it starts Veil if necessary, and shows its page.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Protocol

from veil.core import windows
from veil.core.errors import Problem
from veil.core.process import ProcessError, find_binary, run
from veil.core.versions import launcher_command

PICTURE = "veil-icon.svg"  # In the data folder. The files of a version go away with its successor.
_DESKTOP = re.compile(r'^XDG_DESKTOP_DIR="(\$HOME)?(/[^"\n]*)"\s*$', re.MULTILINE)
_RESERVED = re.compile(r'(["`$\\])')


class Shortcut(Protocol):
    """How one system puts something on the desktop."""

    file: Path

    def create(self, command: Sequence[str]) -> None: ...

    def matches(self, command: Sequence[str]) -> bool:
        """Tell whether the icon opens exactly this."""


def _trust(file: Path) -> None:
    """GNOME asks before it opens an icon that no person has allowed. The owner has just done that."""
    if binary := find_binary("gio"):
        passed = ("DBUS_SESSION_BUS_ADDRESS", "XDG_RUNTIME_DIR", "HOME")
        environment = {name: os.environ[name] for name in passed if name in os.environ}
        try:
            run(binary, ["set", str(file), "metadata::trusted", "true"], timeout=10, environment=environment)
        except ProcessError:
            pass  # Other desktops know nothing about it.


class LinuxShortcut:
    def __init__(
        self, desktop: Path, picture: Path, data: Path, trust: Callable[[Path], None] = _trust
    ) -> None:
        self.file = desktop / "veil.desktop"
        self._picture, self._copy, self._trust = picture, data / PICTURE, trust

    @staticmethod
    def _quote(value: str) -> str:
        """Follow both rules of the format: those for a command, and then those for a text."""
        if not value.isprintable():
            raise Problem("Veil is in a folder whose name cannot be used here.")
        quoted = _RESERVED.sub(r"\\\1", value).replace("%", "%%")
        return '"' + quoted.replace("\\", "\\\\") + '"'

    def _entry(self, command: Sequence[str]) -> bytes:
        return (
            "[Desktop Entry]\nType=Application\nVersion=1.0\nName=Veil\n"
            f"Exec={' '.join(self._quote(part) for part in command)}\n"
            f"Icon={str(self._copy).replace(chr(92), chr(92) * 2)}\nTerminal=false\nStartupNotify=false\n"
        ).encode()

    def create(self, command: Sequence[str]) -> None:
        entry = self._entry(command)
        self._copy.write_bytes(self._picture.read_bytes())
        temporary = self.file.with_name(f".{self.file.name}.new")
        temporary.write_bytes(entry)
        temporary.chmod(0o755)  # Desktops only open what may be run.
        temporary.replace(self.file)
        self._trust(self.file)

    def matches(self, command: Sequence[str]) -> bool:
        return self.file.read_bytes() == self._entry(command)


class MacShortcut:
    """A link to the app. Without an app, such as for developers, the address of the page."""

    def __init__(self, desktop: Path, address: str) -> None:
        self._desktop, self._address = desktop, address
        self.file = desktop / "Veil"

    @staticmethod
    def _bundle(command: Sequence[str]) -> Path | None:
        return next((parent for parent in Path(command[0]).parents if parent.suffix == ".app"), None)

    def _page(self) -> bytes:
        import plistlib  # Only this needs it, and it is large.

        return plistlib.dumps({"URL": self._address})

    def _use(self, command: Sequence[str]) -> Path | None:
        bundle = self._bundle(command)
        self.file = self._desktop / ("Veil" if bundle else "Veil.webloc")
        return bundle

    def create(self, command: Sequence[str]) -> None:
        bundle = self._use(command)
        self.file.unlink(missing_ok=True)
        if bundle:
            self.file.symlink_to(bundle)
        else:
            self.file.write_bytes(self._page())

    def matches(self, command: Sequence[str]) -> bool:
        bundle = self._use(command)
        if bundle:
            return self.file.readlink() == bundle
        return self.file.read_bytes() == self._page()


def _create_link(file: Path, target: str, arguments: str, folder: str) -> None:
    if sys.platform == "win32":
        windows.create_shortcut(file, target, arguments, folder, "Opens Veil")


class WindowsShortcut:
    """The same file that the installer makes, if somebody wants that there."""

    def __init__(self, desktop: Path, create: Callable[[Path, str, str, str], None] = _create_link) -> None:
        self.file = desktop / "Veil.lnk"
        self._create = create

    def create(self, command: Sequence[str]) -> None:
        self._create(
            self.file, command[0], subprocess.list2cmdline(command[1:]), str(Path(command[0]).parent)
        )

    def matches(self, command: Sequence[str]) -> bool:
        return Path(command[0]).name.encode("utf-16-le") in self.file.read_bytes()


def _linux_desktop(home: Path) -> Path:
    """Ask the file in which Linux keeps the names of such folders, because they are in the language of the person."""
    config = Path(os.environ.get("XDG_CONFIG_HOME", ""))
    try:
        text = ((config if config.is_absolute() else home / ".config") / "user-dirs.dirs").read_text("utf-8")
    except (OSError, ValueError):
        text = ""
    if found := _DESKTOP.search(text):
        return Path(f"{home}{found[2]}" if found[1] else found[2])
    return home / "Desktop"


def for_this_desktop(picture: Path, data: Path, address: str) -> Shortcut | None:
    """``picture`` is the logo, ``data`` the folder of Veil, and ``address`` that of its page on this computer."""
    home = Path.home()
    if sys.platform == "win32":
        desktop = windows.desktop_folder() or home / "Desktop"
        return WindowsShortcut(desktop) if desktop.is_dir() else None
    desktop = home / "Desktop" if sys.platform == "darwin" else _linux_desktop(home)
    if not desktop.is_dir() or desktop == home:
        return None
    return (
        MacShortcut(desktop, address) if sys.platform == "darwin" else LinuxShortcut(desktop, picture, data)
    )


def opening_command(options: Sequence[str]) -> list[str]:
    """Return how to open this copy of Veil with its page."""
    if launcher := launcher_command():
        return [*launcher, *(["--open", *options] if options else [])]
    python = Path(sys.executable)
    quiet = python.with_name("pythonw.exe")
    return [str(quiet if quiet.is_file() else python), "-m", "veil", "--open", *options]


class DesktopIcon:
    """The button in the settings."""

    def __init__(self, shortcut: Shortcut | None, command: Sequence[str]) -> None:
        self._shortcut = shortcut
        self._command = list(command)

    def state(self) -> str:
        """Return ``on``, ``off``, ``other`` if it opens another copy of Veil, or ``unavailable``."""
        if self._shortcut is None:
            return "unavailable"
        try:
            return "on" if self._shortcut.matches(self._command) else "other"
        except FileNotFoundError:
            return "off"
        except (OSError, Problem):
            return "other"

    def switch(self, shown: bool) -> None:
        if self._shortcut is None:
            raise Problem("There is no desktop on this computer that Veil could put an icon on.")
        try:
            if shown:
                self._shortcut.create(self._command)
            else:
                self.state()  # On a Mac, this finds out which file it is.
                self._shortcut.file.unlink(missing_ok=True)
        except OSError as exc:
            raise Problem(
                "This computer did not allow Veil to change the desktop. Please try again."
            ) from exc

    def remove(self) -> None:
        """Leave nothing behind when Veil goes. An icon of another copy stays."""
        if self.state() == "on":
            try:
                self.switch(False)
            except Problem:
                pass
