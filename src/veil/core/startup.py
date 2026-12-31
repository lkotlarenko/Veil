# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Starts Veil with the user account, if the user wants that.

Only the usual place of each system is used, for this user alone: a systemd user
unit, a LaunchAgent or a shortcut in the Startup folder. The registration is one
file, so removing it leaves nothing behind.
"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Protocol

from veil.core import windows
from veil.core.errors import Problem
from veil.core.process import ProcessError, find_binary, run
from veil.core.versions import launcher_command

LABEL = "io.github.lkotlarenko.veil"
UNIT = "veil.service"
TIMEOUT = 15.0


class Startup(Protocol):
    """How one system starts programs of a user."""

    file: Path

    def register(self, command: Sequence[str]) -> None: ...

    def unregister(self) -> None: ...

    def matches(self, command: Sequence[str]) -> bool:
        """Tell whether exactly this command is registered."""


def _write(file: Path, content: bytes) -> None:
    """These files hold no secrets, and the system must be able to read them."""
    file.parent.mkdir(parents=True, exist_ok=True)
    temporary = file.with_name(f".{file.name}.new")
    temporary.write_bytes(content)
    temporary.replace(file)


def _systemctl(*options: str) -> None:
    binary = find_binary("systemctl")
    if binary is None:
        raise Problem("This Linux system has no systemd, so Veil cannot start automatically here.")
    passed = ("DBUS_SESSION_BUS_ADDRESS", "XDG_RUNTIME_DIR", "XDG_CONFIG_HOME")
    environment = {name: os.environ[name] for name in passed if name in os.environ}
    try:
        result = run(binary, ["--user", *options], timeout=TIMEOUT, environment=environment)
    except ProcessError as exc:
        raise Problem("Linux did not answer. Please try again.") from exc
    if result.code:
        raise Problem("Linux did not accept the change. Please try again after your next login.")


class LinuxStartup:
    def __init__(self, folder: Path, systemctl: Callable[..., None] = _systemctl) -> None:
        self.file = folder / UNIT
        self._systemctl = systemctl

    @staticmethod
    def _quote(value: str) -> str:
        if not value.isprintable():
            raise Problem("Veil is in a folder whose name cannot be used here.")
        for char, escaped in (("\\", "\\\\"), ('"', '\\"'), ("%", "%%")):
            value = value.replace(char, escaped)
        return f'"{value}"'

    def _unit(self, command: Sequence[str]) -> bytes:
        # Only arguments can contain variables, so only there a $ must be doubled.
        arguments = [self._quote(value).replace("$", "$$") for value in command[1:]]
        # Only an installed Veil has a program of its own here. After its removal, the unit does nothing.
        path = command[0].replace("%", "%%")
        installed = f"ConditionPathExists={path}\n" if command[1:2] == ["--background"] else ""
        return (
            f"[Unit]\nDescription=Veil\n{installed}\n"
            f"[Service]\nExecStart={' '.join([self._quote(command[0]), *arguments])}\nRestart=on-failure\nRestartSec=5\n\n"
            "[Install]\nWantedBy=default.target\n"
        ).encode()

    def register(self, command: Sequence[str]) -> None:
        _write(self.file, self._unit(command))
        try:
            self._systemctl("daemon-reload")
            self._systemctl("enable", UNIT)
        except Problem:
            self.unregister()
            raise

    def unregister(self) -> None:
        # Not "--now": Veil may be running as this very service.
        for options in (("disable", UNIT), ("daemon-reload",)):
            try:
                self._systemctl(*options)
            except Problem:
                pass  # The files below are what counts.
            (self.file.parent / "default.target.wants" / UNIT).unlink(missing_ok=True)
            self.file.unlink(missing_ok=True)

    def matches(self, command: Sequence[str]) -> bool:
        return self.file.read_bytes() == self._unit(command)


class MacStartup:
    """macOS reads the folder at the next login, so nothing else has to be called."""

    def __init__(self, folder: Path) -> None:
        self.file = folder / f"{LABEL}.plist"

    @staticmethod
    def _plist(command: Sequence[str]) -> bytes:
        import plistlib

        return plistlib.dumps({
            "Label": LABEL, "ProgramArguments": list(command), "RunAtLoad": True,
            "KeepAlive": {"SuccessfulExit": False},
        })  # fmt: skip

    def register(self, command: Sequence[str]) -> None:
        _write(self.file, self._plist(command))

    def unregister(self) -> None:
        self.file.unlink(missing_ok=True)

    def matches(self, command: Sequence[str]) -> bool:
        return self.file.read_bytes() == self._plist(command)


def _create_shortcut(file: Path, target: str, arguments: str, folder: str) -> None:
    if sys.platform == "win32":
        windows.create_shortcut(file, target, arguments, folder, "Starts Veil")


class WindowsStartup:
    """A normal shortcut that the user can also see and delete in the Startup folder."""

    def __init__(
        self, folder: Path, create: Callable[[Path, str, str, str], None] = _create_shortcut
    ) -> None:
        self.file = folder / "Veil.lnk"
        self._create = create

    def register(self, command: Sequence[str]) -> None:
        self.file.parent.mkdir(parents=True, exist_ok=True)
        try:
            self._create(
                self.file, command[0], subprocess.list2cmdline(command[1:]), str(Path(command[0]).parent)
            )
        except OSError as exc:
            raise Problem("Windows did not accept the change. Please try again.") from exc

    def unregister(self) -> None:
        self.file.unlink(missing_ok=True)

    def matches(self, command: Sequence[str]) -> bool:
        return subprocess.list2cmdline(command[1:]).encode("utf-16-le") in self.file.read_bytes()


def for_this_system() -> Startup | None:
    home = Path.home()
    if sys.platform == "win32":
        roaming = Path(os.environ.get("APPDATA") or home / "AppData" / "Roaming")
        return WindowsStartup(roaming / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup")
    if sys.platform == "darwin":
        return MacStartup(home / "Library" / "LaunchAgents")
    if sys.platform == "linux" and find_binary("systemctl"):
        config = Path(os.environ.get("XDG_CONFIG_HOME", ""))
        return LinuxStartup((config if config.is_absolute() else home / ".config") / "systemd" / "user")
    return None


def own_command(options: Sequence[str]) -> list[str]:
    """Return how to start this copy of Veil without a window."""
    if launcher := launcher_command():
        return [*launcher, "--background", *options]
    python = Path(sys.executable)
    quiet = python.with_name("pythonw.exe")
    return [str(quiet if quiet.is_file() else python), "-m", "veil", "--background", *options]


class BackgroundService:
    """The switch in the settings."""

    def __init__(self, startup: Startup | None, command: Sequence[str]) -> None:
        self._startup = startup
        self._command = list(command)

    def state(self) -> str:
        """Return ``on``, ``off``, ``other`` for another copy of Veil, or ``unavailable``."""
        if self._startup is None:
            return "unavailable"
        try:
            return "on" if self._startup.matches(self._command) else "other"
        except FileNotFoundError:
            return "off"
        except OSError:
            return "other"

    def update(self, old: Sequence[str]) -> None:
        """Register the present command if an older version registered ``old``."""
        try:
            if self._startup is not None and self._startup.matches(old):
                self._startup.register(self._command)
        except (OSError, Problem):
            pass  # The switch in the settings shows that this copy is not registered.

    def switch(self, enabled: bool) -> None:
        if self._startup is None:
            raise Problem("Veil cannot start automatically on this system.")
        try:
            if enabled:
                self._startup.register(self._command)
            else:
                self._startup.unregister()
        except OSError as exc:
            raise Problem("The change could not be saved. Please try again.") from exc
