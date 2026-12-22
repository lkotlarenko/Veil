# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Chooses the icon for this system, if it has a place for one."""

from __future__ import annotations

import os
import sys

from veil.core.browser import has_screen
from veil.desktop.menu import Make


def tray_for_this_system() -> Make | None:
    """Return how to make the icon. None on a computer without a desktop."""
    if sys.platform == "win32":
        from veil.desktop.tray_windows import WindowsTray

        return WindowsTray
    if sys.platform == "darwin":
        if os.environ.get("SSH_CONNECTION"):
            return None
        from veil.desktop.tray_mac import MacTray

        return MacTray
    from veil.desktop.tray_linux import LinuxTray, bus_address

    # systemd starts Veil before the desktop is there. The icon then appears together with it.
    if bus_address() and (has_screen() or "INVOCATION_ID" in os.environ):
        return LinuxTray
    return None
