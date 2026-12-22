# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A copy of Veil's own data before an update, to go back to if the update does not work.

It holds the database, settings, password and certificates. The folders of the user, helper programs
and everything that can be made again are not part of it. Nobody may use the data meanwhile.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

from veil.security.files import private_folder, replace

RESERVE = 50 * 1024**2
# Folders and files in the data folder that have nothing to do with a version.
LEFT_OUT = {"app", "backups", "cache", "logs", "programs", "veil.lock", "instance.json"}
_DATABASE_HELPERS = ("-wal", "-shm")


class NoRoom(OSError):
    """The copy does not fit on the disk."""


def _files(root: Path) -> list[Path]:
    found = []
    for entry in sorted(root.iterdir()):
        if entry.name in LEFT_OUT or entry.is_symlink():
            continue
        paths = [entry] if entry.is_file() else sorted(entry.rglob("*"))
        found += [path.relative_to(root) for path in paths if path.is_file() and not path.is_symlink()]
    return found


def _copy(source: Path, target: Path) -> None:
    private_folder(target.parent)
    temporary = target.with_name(f".{target.name}.new")
    temporary.unlink(missing_ok=True)
    with source.open("rb") as old, os.fdopen(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL
                                                    | getattr(os, "O_BINARY", 0), 0o600), "wb") as new:  # fmt: skip
        shutil.copyfileobj(old, new, 1024 * 1024)
        new.flush()
        os.fsync(new.fileno())
    replace(temporary, target)


def take(data: Path, folder: Path) -> None:
    """Copy the data to ``folder``, completely or not at all."""
    new = folder.with_name(f"{folder.name}.new")
    shutil.rmtree(new, ignore_errors=True)
    private_folder(new)
    files = _files(data) if data.is_dir() else []
    needed = sum((data / file).stat().st_size for file in files)
    if shutil.disk_usage(new).free < needed + RESERVE:
        shutil.rmtree(new, ignore_errors=True)
        raise NoRoom("There is not enough free disk space.")
    for file in files:
        _copy(data / file, new / file)
    shutil.rmtree(folder, ignore_errors=True)
    replace(new, folder)


def put_back(folder: Path, data: Path) -> None:
    """Bring the data back to the moment of the copy. Files that the copy does not have stay."""
    files = _files(folder)
    for file in files:
        # A log of later changes must never be applied to the older database.
        for ending in _DATABASE_HELPERS:
            (data / f"{file}{ending}").unlink(missing_ok=True)
    for file in files:
        _copy(folder / file, data / file)
