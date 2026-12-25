# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Removes Veil from this computer. Only files that Veil made itself are ever deleted."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

from veil.core.errors import Problem
from veil.core.folders import Folders
from veil.core.i18n import t
from veil.core.process import OwnProgram, ProcessError, find_binary, run
from veil.core.versions import Versions

# Everything that Veil keeps in its data folder. Somebody may have put other things there.
OWN_FILES = (
    "veil.db",
    "veil.db-wal",
    "veil.db-shm",
    "auth.json",
    "vault.key",
    "veil.lock",
    "instance.json",
    "veil-icon.svg",
)
OWN_FOLDERS = ("app", "backups", "cache", "logs", "programs")
WINDOWS_UNINSTALLER = "unins000.exe"
DELETE_DATA = "/DELETEDATA"


def remove_program_files(folders: Folders) -> None:
    """Remove updates and helper programs. Settings and saved items stay."""
    for name in ("app", "programs"):
        shutil.rmtree(folders.data / name, ignore_errors=True)
    shutil.rmtree(folders.cache, ignore_errors=True)


def remove_data(folders: Folders) -> None:
    """Remove the database, settings, password and certificates. Folders of the user are not touched."""
    for name in OWN_FILES:
        try:
            (folders.data / name).unlink(missing_ok=True)
        except OSError:
            pass  # Windows keeps files that are in use, such as the lock. The uninstaller comes back for them.
    for name in OWN_FOLDERS:
        shutil.rmtree(folders.data / name, ignore_errors=True)
    for folder in (folders.cache, folders.logs):
        shutil.rmtree(folder, ignore_errors=True)
    for folder in (folders.data, folders.data.parent if sys.platform == "win32" else folders.data):
        try:
            folder.rmdir()  # Only if nothing else is in it.
        except OSError:
            pass


def _app_bundle(launcher: Path) -> Path | None:
    return next((parent for parent in launcher.parents if parent.suffix == ".app"), None)


def remove_program(launcher: Path, versions: Versions, *, delete_data: bool) -> None:
    """Remove what the installer put on this computer. Raises Problem with the next step if it cannot."""
    if sys.platform == "win32":
        tool = versions.home / WINDOWS_UNINSTALLER
        if not tool.is_file():
            raise Problem("Remove Veil in the Windows settings under Apps.")
        try:
            OwnProgram([str(tool), "/SILENT", *([DELETE_DATA] if delete_data else [])], os.environ)
        except ProcessError as exc:
            raise Problem("Remove Veil in the Windows settings under Apps.") from exc
        return
    if sys.platform == "darwin":
        bundle = _app_bundle(launcher)
        if bundle is None or not bundle.exists():
            raise Problem("Move Veil from your Applications folder to the Trash.")
        target, number = Path.home() / ".Trash" / bundle.name, 1
        while target.exists():
            number += 1
            target = target.with_name(f"{bundle.stem} {number}.app")
        try:
            shutil.move(bundle, target)
        except OSError as exc:
            raise Problem("Move Veil from your Applications folder to the Trash.") from exc
        return
    if launcher.suffix.lower() == ".appimage":
        try:
            launcher.unlink()
        except OSError as exc:
            raise Problem(
                t("Delete the file {name}, with which you start Veil.", name=launcher.name)
            ) from exc
        return
    # The package belongs to the system, which asks for the password in its own window.
    asking, manager = find_binary("pkexec"), find_binary("apt-get")
    advice = t("Remove the package Veil in the software manager of your system.")
    if asking is None or manager is None:
        raise Problem(advice)
    try:
        result = run(asking, [str(manager), "remove", "--yes", "veil"], timeout=600)
    except ProcessError as exc:
        raise Problem(advice) from exc
    if result.code:
        raise Problem(advice)
