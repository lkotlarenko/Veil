# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Opens a page of Veil in the browser of the user."""

from __future__ import annotations

import os
import sys
import threading

from veil.core.known_folders import downloads_folder
from veil.core.process import OwnProgram, ProcessError, find_binary, passed_environment, run

# What a browser needs to appear on the screen of the user.
_SCREEN = (
    "DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "XDG_RUNTIME_DIR", "XDG_CURRENT_DESKTOP", "XDG_SESSION_TYPE",
    "XDG_DATA_DIRS", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "DESKTOP_SESSION", "KDE_FULL_SESSION", "KDE_SESSION_VERSION",
    "DBUS_SESSION_BUS_ADDRESS", "BROWSER", "LANG", "PATH",
)  # fmt: skip


def has_screen() -> bool:
    return sys.platform in {"win32", "darwin"} or bool(
        os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")
    )


def screen_environment() -> dict[str, str]:
    """Return the variables of the desktop, also if Veil was started before the desktop was there."""
    found = {name: os.environ[name] for name in _SCREEN if name in os.environ}
    if not has_screen() and (tool := find_binary("systemctl")):
        try:
            answer = run(tool, ["--user", "show-environment"], timeout=5, environment=found)
        except ProcessError:
            return found
        for line in answer.output.decode("utf-8", "replace").splitlines():
            name, _, value = line.partition("=")
            if name in _SCREEN and name != "PATH" and "$'" not in value:
                found.setdefault(name, value)
    return found


def open_page(url: str) -> None:
    """Show an address that Veil made itself. It never comes from a website.

    A browser that starts now inherits the folder of the program that opened it, and on Windows its window for choosing
    files begins there. So it gets the folder for downloads, and never the one in which Veil is installed.
    """
    folder = downloads_folder()
    if sys.platform == "linux" and (tool := find_binary("xdg-open")):
        # The browser must not get the libraries of an installed Veil, and it stays open after Veil.
        try:
            opener = OwnProgram([str(tool), url], passed_environment() | screen_environment(), folder)
        except ProcessError:
            return
        threading.Thread(target=opener.wait, daemon=True).start()
        return
    if sys.platform == "win32":
        try:
            os.startfile(url, cwd=folder)  # noqa: S606 - the page of this Veil
            return
        except OSError:
            pass  # No browser is chosen. Python knows other ways to find one.
    import webbrowser

    webbrowser.open(url)
