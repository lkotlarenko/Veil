# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Unpacks archives, such as an update. Every name is checked before anything is written."""

from __future__ import annotations

import os
import re
import stat
from collections.abc import Callable
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING

from veil.core.errors import Problem
from veil.core.i18n import N
from veil.security.paths import new_file_flags

if TYPE_CHECKING:
    import zipfile

MAX_FILES = 6000
MAX_UNPACKED = 1024**3
MAX_DEPTH = 24
CHUNK = 1024 * 1024
# Windows gives these names a special meaning in every folder, with any ending.
_RESERVED = re.compile(r"(con|prn|aux|nul|com\d|lpt\d)(\..*)?", re.IGNORECASE)
_FORBIDDEN = re.compile(r'[\x00-\x1f\x7f<>:"\\|?*]')


class BadArchive(Problem):
    """The archive holds something that an honest one never contains."""

    def __init__(self) -> None:
        super().__init__(N("The update is damaged, so Veil did not install it. Please try again later."))


def _checked(name: str) -> PurePosixPath:
    parts = name.removesuffix("/").split("/")
    for part in parts:
        if (
            part in {"", ".", ".."} or _FORBIDDEN.search(part) or _RESERVED.fullmatch(part)
            or part.endswith((".", " ")) or len(part) > 200
        ):  # fmt: skip
            raise BadArchive
    if len(parts) > MAX_DEPTH or len(name) > 400:
        raise BadArchive
    return PurePosixPath(*parts)


def _plan(archive: zipfile.ZipFile, most: int, room: int) -> list[tuple[zipfile.ZipInfo, PurePosixPath]]:
    """Check the whole table of contents. Return the files."""
    import zipfile

    entries = archive.infolist()
    if not entries or len(entries) > most or sum(entry.file_size for entry in entries) > room:
        raise BadArchive
    files, seen = [], set()
    for entry in entries:
        path = _checked(entry.orig_filename)
        kind = stat.S_IFMT(entry.external_attr >> 16)
        # No links, devices or passwords. "Veil" and "veil" are the same file on Windows and macOS.
        if kind not in {0, stat.S_IFREG, stat.S_IFDIR} or entry.flag_bits & 0x1 or entry.header_offset < 0:
            raise BadArchive
        if entry.compress_type not in {
            zipfile.ZIP_STORED,
            zipfile.ZIP_DEFLATED,
        }:  # Others may need much memory.
            raise BadArchive
        if entry.is_dir():
            continue
        if kind == stat.S_IFDIR or str(path).casefold() in seen:
            raise BadArchive
        seen.add(str(path).casefold())
        files.append((entry, path))
    return files


def unpack_zip(file: Path, folder: Path, check: Callable[[], None] = lambda: None, *,
               most: int = 0, room: int = 0) -> None:  # fmt: skip
    """Write all files of the archive into ``folder``, which must be new. ``check`` may stop it.

    There may be ``most`` files with ``room`` bytes, or as many as an update has. Raises BadArchive, whose text is about updates.
    """
    import zipfile
    import zlib

    folder.mkdir(mode=0o700)
    try:
        with zipfile.ZipFile(file) as archive:
            for entry, path in _plan(archive, most or MAX_FILES, room or MAX_UNPACKED):
                target = folder.joinpath(*path.parts)
                target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                mode = 0o700 if (entry.external_attr >> 16) & 0o100 else 0o600
                written = 0
                with (
                    archive.open(entry) as packed,
                    os.fdopen(os.open(target, new_file_flags(), mode), "wb") as out,
                ):
                    while chunk := packed.read(CHUNK):
                        check()
                        written += len(chunk)
                        if written > entry.file_size:
                            raise BadArchive
                        out.write(chunk)
    except (zipfile.BadZipFile, zlib.error, NotImplementedError, EOFError, UnicodeError, RuntimeError) as exc:
        raise BadArchive from exc
