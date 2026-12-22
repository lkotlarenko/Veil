# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Private files and folders, readable only by the current user."""

from __future__ import annotations

import os
import secrets
import sys
from pathlib import Path


def _base(variable: str, posix: str, mac: str) -> Path:
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "Veil"
    if sys.platform == "darwin":
        return Path.home() / "Library" / mac / "Veil"
    configured = os.environ.get(variable, "")
    return (Path(configured) if Path(configured).is_absolute() else Path.home() / posix) / "veil"


def data_dir() -> Path:
    """Folder for the owner's password hash. VEIL_DATA_DIR replaces it."""
    override = os.environ.get("VEIL_DATA_DIR")
    return (
        Path(override).expanduser().resolve()
        if override
        else _base("XDG_CONFIG_HOME", ".config", "Application Support")
    )


def scratch_dir() -> Path:
    """Folder for temporary downloads. It is on disk, unlike /tmp on many systems."""
    override = os.environ.get("VEIL_DATA_DIR")
    base = Path(override).expanduser().resolve() if override else _base("XDG_CACHE_HOME", ".cache", "Caches")
    return base / "downloads"


def make_private(path: Path) -> None:
    """Remove access for other users. Windows folders keep their inherited rules."""
    if os.name == "posix":
        path.chmod(0o700 if path.is_dir() else 0o600)


def private_folder(path: Path) -> Path:
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    make_private(path)
    return path


def write_private(path: Path, data: bytes) -> None:
    """Replace ``path`` in one step. The content is never readable by other users."""
    temporary = path.with_name(f"{path.name}.{secrets.token_hex(8)}.tmp")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        temporary.replace(path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
