# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What this computer and Veil do right now, for the page of the owner. Everything here is one short question to the system."""

from __future__ import annotations

import os
import sys
from pathlib import Path

if sys.platform == "darwin":
    import ctypes

    _TASK_INFO, _LOAD_INFO = 20, 3

    class _Task(ctypes.Structure):
        _fields_ = (
            ("virtual", ctypes.c_uint64),
            ("resident", ctypes.c_uint64),
            ("most", ctypes.c_uint64),
            ("times", ctypes.c_int32 * 4),
            ("rest", ctypes.c_int32 * 2),
        )

    def _ask(function: str, thing: str, number: int, answer: ctypes.Structure | ctypes.Array[ctypes.c_uint]) -> bool:  # fmt: skip
        """Ask the kernel of macOS. The size of an answer is counted in steps of four bytes."""
        system = ctypes.CDLL(None)
        who = getattr(system, thing)
        who.restype = ctypes.c_uint
        call = getattr(system, function)
        call.argtypes = (ctypes.c_uint, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)
        size = ctypes.c_uint(ctypes.sizeof(answer) // 4)
        return bool(call(who(), number, ctypes.byref(answer), ctypes.byref(size)) == 0)


def own_memory() -> int | None:
    """Return the memory that Veil itself holds, in bytes. Its helpers are not part of that."""
    if sys.platform == "win32":
        from veil.core import windows

        return windows.own_memory()
    if sys.platform == "darwin":
        task = _Task()
        return int(task.resident) if _ask("task_info", "mach_task_self", _TASK_INFO, task) else None
    try:
        return int(Path("/proc/self/statm").read_text("ascii").split()[1]) * os.sysconf("SC_PAGE_SIZE")
    except (OSError, ValueError):
        return None


def processor_times() -> tuple[int, int] | None:
    """Return how long all processors have worked, and all time, in steps that only this computer knows. Both only grow."""
    if sys.platform == "win32":
        from veil.core import windows

        return windows.processor_times()
    if sys.platform == "darwin":
        ticks = (ctypes.c_uint * 4)()
        if not _ask("host_statistics", "mach_host_self", _LOAD_INFO, ticks):
            return None
        user, system, idle, nice = ticks
        return user + system + nice, user + system + nice + idle
    try:
        with Path("/proc/stat").open("rb") as file:
            user, nice, system, idle, waiting, *more = map(int, file.readline().split()[1:9])
    except (OSError, ValueError):
        return None
    used = user + nice + system + sum(more)
    return used, used + idle + waiting
