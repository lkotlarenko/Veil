# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Puts new files into folders of the user. Existing files are never changed."""

from __future__ import annotations

import os
import secrets
import shutil
import time
from collections.abc import Callable
from pathlib import Path
from typing import IO

from veil.core.errors import Problem
from veil.core.i18n import N
from veil.core.job import DISK_RESERVE
from veil.security.paths import usable_name

HEAD = 64
_PREFIX, _SUFFIX = ".veil-", ".part"
OLD = 24 * 3600.0
MAX_NUMBER = 999


def _take(path: Path) -> None:
    """Take a name with an empty file. This fails if anything has it already, even a link that leads nowhere."""
    path.open("xb").close()


def new_part(folder: Path) -> Path:
    """Return a hidden name for a file that is not finished yet. ``clean_up`` finds it if it is ever left behind."""
    return folder / f"{_PREFIX}{secrets.token_hex(8)}{_SUFFIX}"


def save_new(
    folder: Path,
    name: str,
    fill: Callable[[IO[bytes]], object],
    check: Callable[[bytes], bool] = lambda head: True,
    refusal: str = N("The site did not send a picture or video."),
) -> bool:
    """Write a new file, or return False if there is one with this name already.

    The file is written under a temporary name in the same folder and checked:
    ``check`` receives its first bytes. Only then it gets its name, in one step.
    """
    if not usable_name(name):
        raise Problem("This file name cannot be used.")
    final = folder / name
    if os.path.lexists(final):
        return False
    temporary = new_part(folder)
    try:
        with temporary.open("x+b") as file:
            fill(file)
            file.flush()
            os.fsync(file.fileno())
            size = file.tell()
            file.seek(0)
            if not size or not check(file.read(HEAD)):
                raise Problem(refusal)
        if temporary.stat().st_size != size:
            raise Problem("The file could not be written completely.")
        # Take the name first: this fails if somebody else took it in the meantime.
        try:
            _take(final)
        except FileExistsError:
            return False
        try:
            temporary.replace(final)
        except BaseException:
            final.unlink(missing_ok=True)  # Only the empty file from above.
            raise
        return True
    finally:
        temporary.unlink(missing_ok=True)


def save_free(folder: Path, name: str, fill: Callable[[IO[bytes]], object]) -> str:
    """Write a new file and return its name, which gets a number if there is one with this name already."""
    stem, ending = Path(name).stem, Path(name).suffix
    for number in range(1, MAX_NUMBER + 1):
        candidate = name if number == 1 else f"{stem} ({number}){ending}"
        if save_new(folder, candidate, fill):
            return candidate
    raise Problem("There are too many files with this name in the folder.")


def move_new(source: Path, final: Path) -> bool:
    """Give a file another place on the same drive, or return False if there is one with this name already."""
    if not usable_name(final.name):
        raise Problem("This file name cannot be used.")
    if os.path.lexists(final):
        # "a.jpg" and "A.jpg" can be the same file. A link that leads nowhere is not.
        same = source.parent == final.parent and final.exists() and final.samefile(source)
        if source.name == final.name or not same:
            return False
        source.rename(final)
        return True
    try:
        _take(final)
    except FileExistsError:
        return False
    try:
        source.replace(final)
    except BaseException:
        final.unlink(missing_ok=True)  # Only the empty file from above.
        raise
    return True


def has_room(folder: Path, needed: int = 0) -> bool:
    """Tell whether the disk of this folder keeps its reserve after ``needed`` more bytes."""
    return shutil.disk_usage(folder).free >= DISK_RESERVE + needed


def clean_up(folder: Path) -> None:
    """Remove unfinished files that a crash or a power cut left behind."""
    for path in folder.glob(f"{_PREFIX}*{_SUFFIX}"):
        try:
            if time.time() - path.lstat().st_mtime > OLD:
                path.unlink()
        except OSError:
            continue
