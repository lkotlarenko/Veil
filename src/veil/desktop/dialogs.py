# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""One short message in a window of the system, for when there is no page to show it."""

from __future__ import annotations

import os
import sys

from veil.core.i18n import N
from veil.core.process import ProcessError, find_binary, run

_MAC = (
    "on run argv",
    N(
        'display dialog (item 2 of argv) with title (item 1 of argv) buttons {"OK"} default button 1 with icon caution'
    ),
    "end run",
)
_SCREEN = ("DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS")
_READING_TIME = 600.0


def tell(title: str, text: str) -> None:
    """Show a message and wait until it is read. Without a screen, print it."""
    if sys.platform == "win32":
        import ctypes

        information, in_front = 0x40, 0x10000
        ctypes.windll.user32.MessageBoxW(None, text, title, information | in_front)
        return
    print(f"{title}. {text}", file=sys.stderr, flush=True)
    try:
        if sys.platform == "darwin":
            script = [part for line in _MAC for part in ("-e", line)]
            if tool := find_binary("osascript"):
                run(tool, script, [title, text], timeout=_READING_TIME)
        elif os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"):
            screen = {name: os.environ[name] for name in _SCREEN if name in os.environ}
            for name, options in (
                ("kdialog", ["--title", title, "--msgbox", text]),
                ("zenity", ["--info", "--no-markup", f"--title={title}", f"--text={text}"]),
                ("notify-send", [title, text]),
            ):
                if tool := find_binary(name):
                    run(tool, options, timeout=_READING_TIME, environment=screen)
                    return
    except (ProcessError, ValueError):
        pass  # It is already printed.
