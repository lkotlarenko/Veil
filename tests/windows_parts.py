# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Which libraries a program for Windows needs, and which of them every Windows has.

The computers of GitHub have the runtime of Visual C++, but a new computer does not. So a program can work in every test
and still not start for real people. This only reads the files, so it works everywhere.
"""

from __future__ import annotations

import struct
from collections.abc import Mapping

# Part of every Windows 10 and 11. Whatever is not in this list has to be beside the program.
WINDOWS = frozenset(
    ["advapi32", "avicap32", "avrt", "bcrypt", "bcryptprimitives", "cfgmgr32", "combase", "crypt32", "d2d1", "dbghelp", "dnsapi", "dwrite", "dxgi", "gdi32", "iphlpapi", "kernel32", "msimg32", "ncrypt", "normaliz", "ntdll", "ole32", "oleaut32", "opengl32", "psapi", "rpcrt4", "rstrtmgr", "secur32", "setupapi", "shcore", "shell32", "shlwapi", "user32", "userenv", "usp10", "winmm", "wldap32", "ws2_32"]
)  # fmt: skip


def needed(program: bytes) -> set[str]:
    """The names of all libraries that this file asks for, in small letters."""
    start = struct.unpack_from("<I", program, 0x3C)[0]
    sections, optional = struct.unpack_from("<H", program, start + 6)[0], struct.unpack_from("<H", program, start + 20)[0]  # fmt: skip
    directories = start + 24 + (112 if struct.unpack_from("<H", program, start + 24)[0] == 0x20B else 96)
    table = [struct.unpack_from("<8sIIII", program, start + 24 + optional + 40 * number) for number in range(sections)]  # fmt: skip

    def place(address: int) -> int:
        return next(int(raw + address - at) for _, size, at, length, raw in table if at <= address < at + max(size, length))  # fmt: skip

    found = set()
    for directory, step, name in (
        (1, 20, 12),
        (13, 32, 4),
    ):  # What it needs at once, and what it needs later.
        address = struct.unpack_from("<I", program, directories + 8 * directory)[0]
        at = place(address) if address else 0
        while address and (text := struct.unpack_from("<I", program, at + name)[0]):
            begin = place(text)
            found.add(program[begin : program.index(b"\0", begin)].decode("ascii").lower())
            at += step
    return found


def missing(files: Mapping[str, bytes]) -> dict[str, set[str]]:
    """What the programs and libraries of one folder need although it is neither there nor in every Windows."""
    here = {name.lower() for name in files}
    lacks = {
        name: {
            other for other in needed(data) - here
            if not other.startswith(("api-ms-win-", "ext-ms-")) and other.removesuffix(".dll") not in WINDOWS
        }
        for name, data in files.items() if data[:2] == b"MZ"
    }  # fmt: skip
    return {name: found for name, found in lacks.items() if found}
