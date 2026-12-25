# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Messages on the screen of this computer, shown by the system itself.

Every system gets a program and a script that never change. The texts travel next to them, as arguments or variables, so
nothing in a text can become a part of a command.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from veil.core.errors import Problem
from veil.core.i18n import N
from veil.core.process import ProcessError, ProcessResult, find_binary, run

TIMEOUT = 15.0
APP = "Veil"
ICON = "io.github.lkotlarenko.veil"  # The installer for Linux puts it into the system.
# An invisible sign. In front of a text it says that no option begins here.
_GUARD = "\u200b"
_NOTHING_HERE = N(
    "This computer has nothing that shows messages for Veil. The list in Veil and the messages of your browser still work."
)
_REFUSED = N(
    "This computer did not show the message. Perhaps nobody is logged in to its screen, or its settings do not allow it."
)

Find = Callable[[str], Path | None]
Run = Callable[..., ProcessResult]


class HostNotes(Protocol):
    """How one system shows messages."""

    def works(self) -> bool:
        """Whether there is a way at all. It does not say that somebody sees them."""

    def show(self, title: str, text: str) -> None:
        """Show a message, or raise a Problem that says why not."""


class NoNotes:
    """For everybody but the owner: what Veil tells them is not meant for whoever sits at this computer."""

    def works(self) -> bool:
        return False

    def show(self, title: str, text: str) -> None:
        raise Problem("Messages on the computer itself are only for the owner of this Veil.")


def plain(text: str) -> str:
    """No program takes this for an option or for the name of a file."""
    return f"{_GUARD}{text}" if text.startswith(("-", "@", "/")) else text


def _show(start: Callable[[], ProcessResult]) -> None:
    try:
        result = start()
    except (ProcessError, ValueError) as exc:
        raise Problem(_REFUSED) from exc
    if result.code:
        raise Problem(_REFUSED)


class LinuxNotes:
    """Asks the desktop over D-Bus, with one of two small programs that desktops bring along."""

    def __init__(self, find: Find = find_binary, start: Run = run) -> None:
        self._find = find
        self._run = start

    def works(self) -> bool:
        return bool(self._find("notify-send") or self._find("gdbus"))

    @staticmethod
    def _marked(text: str) -> str:
        """The text of a message may contain marks such as <b>, so signs that begin one are written out."""
        return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    @staticmethod
    def _quoted(text: str) -> str:
        """A text as ``gdbus`` reads it."""
        return "'" + text.replace("\\", "\\\\").replace("'", "\\'") + "'"

    def show(self, title: str, text: str) -> None:
        passed = ("DBUS_SESSION_BUS_ADDRESS", "XDG_RUNTIME_DIR")
        environment = {name: os.environ[name] for name in passed if name in os.environ}
        body = self._marked(text)
        if tool := self._find("notify-send"):
            options = [f"--app-name={APP}", f"--icon={ICON}", "--"]
            # It turns \n and \074 into other signs, but only in the second text.
            values = [plain(title), plain(body.replace("\\", "\\\\"))]
        elif tool := self._find("gdbus"):
            target = "org.freedesktop.Notifications"
            options = ["call", "--session", "--timeout", "10", "--dest", target, "--object-path", f"/{target.replace('.', '/')}",
                       "--method", f"{target}.Notify"]  # fmt: skip
            values = [self._quoted(APP), "uint32 0", self._quoted(ICON), self._quoted(title), self._quoted(body),
                      "@as []", "@a{sv} {}", "int32 -1"]  # fmt: skip
            options, values = [*options, *values], []  # Each one is quoted, so none begins like an option.
        else:
            raise Problem(_NOTHING_HERE)
        _show(lambda: self._run(tool, options, values, timeout=TIMEOUT, environment=environment))


class MacNotes:
    TOOL = Path("/usr/bin/osascript")
    SCRIPT = ("on run argv", "display notification (item 2 of argv) with title (item 1 of argv)", "end run")

    def __init__(self, start: Run = run, tool: Path = TOOL) -> None:
        self._run = start
        self._tool = tool

    def works(self) -> bool:
        return self._tool.is_file()

    def show(self, title: str, text: str) -> None:
        if not self.works():
            raise Problem(_NOTHING_HERE)
        options = [part for line in self.SCRIPT for part in ("-e", line)]
        _show(lambda: self._run(self._tool, options, [plain(title), plain(text)], timeout=TIMEOUT))


class WindowsNotes:
    """Uses the part of Windows that shows messages, through the PowerShell that belongs to every Windows."""

    # The texts become text nodes of the message, never a part of its XML or of this script.
    SCRIPT = "; ".join((
        "$ErrorActionPreference = 'Stop'",
        "[void][Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]",
        "$form = [Windows.UI.Notifications.ToastTemplateType]::ToastText02",
        "$xml = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent($form)",
        "$places = $xml.GetElementsByTagName('text')",
        "[void]$places.Item(0).AppendChild($xml.CreateTextNode($env:VEIL_NOTE_TITLE))",
        "[void]$places.Item(1).AppendChild($xml.CreateTextNode($env:VEIL_NOTE_TEXT))",
        "$toast = New-Object Windows.UI.Notifications.ToastNotification $xml",
        # Windows only shows messages of programs that it knows. It knows PowerShell.
        "$name = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe'",
        "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($name).Show($toast)",
    ))  # fmt: skip

    def __init__(self, start: Run = run, folder: str = "") -> None:
        self._run = start
        windows = Path(folder or os.environ.get("SYSTEMROOT") or r"C:\Windows")
        self._tool = windows / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"

    def works(self) -> bool:
        return self._tool.is_file()

    def show(self, title: str, text: str) -> None:
        if not self.works():
            raise Problem(_NOTHING_HERE)
        options = ["-NoLogo", "-NoProfile", "-NonInteractive", "-Command", self.SCRIPT]
        # An empty variable does not exist on Windows.
        texts = {"VEIL_NOTE_TITLE": title or " ", "VEIL_NOTE_TEXT": text or " "}
        _show(lambda: self._run(self._tool, options, timeout=TIMEOUT, environment=texts))


def for_this_system() -> HostNotes:
    if sys.platform == "win32":
        return WindowsNotes()
    return MacNotes() if sys.platform == "darwin" else LinuxNotes()
