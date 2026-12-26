# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Which system and processor this is, in the words of the helper programs."""

from __future__ import annotations

import platform
import re
import sys

_SYSTEMS = {"linux": "linux", "darwin": "macos", "win32": "windows"}
_MACHINES = {"x86_64": "x64", "amd64": "x64", "aarch64": "arm64", "arm64": "arm64"}


def numbers_in(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r"\d+", version)[:4])


def this_computer() -> str:
    """Return the kind of this computer as used in the catalogue."""
    system = _SYSTEMS.get(sys.platform, sys.platform)
    return f"{system}-{_MACHINES.get(platform.machine().lower(), 'other')}"


def this_process() -> str:
    """Return the kind of computer that this Python was made for. Only its libraries can be loaded.

    A computer with ARM can run programs for x64, and Windows then still says that it has ARM.
    """
    import sysconfig

    if sys.platform == "win32":
        return {"win-amd64": "windows-x64", "win-arm64": "windows-arm64"}.get(
            sysconfig.get_platform(), "windows-other"
        )
    return this_computer()


def system_version() -> tuple[int, ...]:
    """Return the version of macOS, or of glibc on Linux. Empty if it is unknown or does not matter."""
    if sys.platform == "darwin":
        return numbers_in(platform.mac_ver()[0])
    if sys.platform == "linux":
        name, version = platform.libc_ver()
        return numbers_in(version) if name == "glibc" else ()
    return ()
