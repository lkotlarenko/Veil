# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Lets a helper program step back, so that everybody else gets the processor and the disk first."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

POLITE = 10  # How far helpers step back on Linux and macOS, from 0 to 19.
# Numbers of the system for ``ioprio_set``, which Python does not offer.
_SET_DISK_PRIORITY = {"x86_64": 251, "aarch64": 30}
_ONLY_WHEN_IDLE = 3 << 13


def step_back(process: subprocess.Popen[bytes]) -> None:
    """Let everybody else use the processor and the disk first. Whatever the program starts later does the same."""
    if sys.platform == "win32":
        from veil.core import windows

        windows.read_and_write_later(process)
        return
    ids = [process.pid]
    if sys.platform == "linux":
        # Here, every thread has its own priority, and the program may have started some already.
        try:
            ids = [int(entry.name) for entry in Path(f"/proc/{process.pid}/task").iterdir()]
        except OSError:
            return  # It has ended already.
    for number in ids:
        try:
            os.setpriority(os.PRIO_PROCESS, number, POLITE)
        except OSError:
            continue
    if sys.platform == "linux" and (call := _SET_DISK_PRIORITY.get(os.uname().machine)):
        import ctypes

        for number in ids:
            ctypes.CDLL(None).syscall(call, 1, number, _ONLY_WHEN_IDLE)
