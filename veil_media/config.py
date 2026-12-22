# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Reads and writes sources.json."""

from __future__ import annotations

import json
import re
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from veil_media.security.files import make_private, write_private

MAX_BACKUPS = 5
Mutator = Callable[[dict[str, Any]], dict[str, Any]]


def _encode(data: dict[str, Any]) -> bytes:
    return (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def _ordered(data: dict[str, Any]) -> dict[str, Any]:
    """Put the local folder first and sort the rest."""
    return dict(
        sorted(data.items(), key=lambda item: (str(item[0]).lower() != "local", str(item[0]).casefold()))
    )


def _repair_windows_paths(text: str) -> str:
    """Escape single backslashes in the local fields.

    People paste paths such as C:\\Users\\Example without JSON escaping.
    """
    field = re.compile(r'("(?:local_path|local_password)"\s*:\s*")((?:\\.|[^"\\])*)(")', re.IGNORECASE)
    return field.sub(lambda m: m[1] + re.sub(r"\\\\|\\", lambda _: "\\\\", m[2]) + m[3], text)


def load_source_config(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    try:
        raw = json.loads(text)
    except json.JSONDecodeError as problem:
        try:
            raw = json.loads(_repair_windows_paths(text))
        except json.JSONDecodeError:
            raise ValueError(
                f"Invalid sources.json at line {problem.lineno}, column {problem.colno}: {problem.msg}. "
                "Write Windows paths with forward slashes, for example C:/Users/Example."
            ) from None
        if isinstance(raw, dict):
            write_private(path, _encode(raw))
    if not isinstance(raw, dict):
        raise ValueError("sources.json must contain an object of source definitions")
    return raw


class ConfigStore:
    """One sources.json with its backups."""

    def __init__(self, path: Path, example: Path) -> None:
        self.path = path
        self._lock = threading.RLock()
        self._cached: tuple[int, dict[str, Any]] | None = None
        if not path.exists():
            write_private(path, example.read_bytes())
        for file in (path, *self._backups()):
            make_private(file)

    def _backups(self) -> list[Path]:
        """Return backups, oldest first."""
        files = [file for file in self.path.parent.glob(f"{self.path.name}.backup-*") if file.is_file()]
        return sorted(files, key=lambda file: (file.stat().st_mtime_ns, file.name))

    def load(self) -> dict[str, Any]:
        with self._lock:
            return load_source_config(self.path)

    def _local(self) -> dict[str, Any]:
        """Return the local settings, read again only when the file changed."""
        with self._lock:
            try:
                changed = self.path.stat().st_mtime_ns
                if self._cached is None or self._cached[0] != changed:
                    local = self.load().get("local")
                    self._cached = changed, local if isinstance(local, dict) else {}
                return self._cached[1]
            except (OSError, ValueError):
                return {}

    @property
    def local_alias(self) -> str:
        return str(self._local().get("alias") or "").strip()[:80] or "Local Files"

    def local_root(self) -> Path | None:
        """Return the folder with the user's own files, if it is usable."""
        value = str(self._local().get("local_path") or "").strip()
        if not value or "\0" in value:
            return None
        folder = Path(value).expanduser()
        try:
            return folder.resolve(strict=True) if folder.is_absolute() and folder.is_dir() else None
        except (OSError, RuntimeError):
            return None

    def update(self, mutate: Mutator, apply: Callable[[], object]) -> None:
        """Change sources.json, keep a backup and restore it if ``apply`` fails."""
        with self._lock:
            before = self.path.read_bytes()
            updated = _encode(_ordered(mutate(self.load())))
            stamp = time.strftime("%Y%m%d-%H%M%S")
            backup, number = self.path.with_name(f"{self.path.name}.backup-{stamp}"), 2
            while backup.exists():
                backup = self.path.with_name(f"{self.path.name}.backup-{stamp}-{number}")
                number += 1
            write_private(backup, before)
            for old in self._backups()[:-MAX_BACKUPS]:
                old.unlink(missing_ok=True)
            try:
                write_private(self.path, updated)
                apply()
            except Exception:
                write_private(self.path, before)
                apply()
                raise

    def plain_password(self, legacy_folder: Path) -> str:
        """Return a password stored as plain text by an older version."""
        password = self._local().get("local_password")
        if isinstance(password, str) and password:
            return password
        try:
            lines = (legacy_folder / "local.password").read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeError):
            return ""
        return lines[0].strip() if lines else ""

    def erase_plain_password(self, legacy_folder: Path) -> None:
        """Remove plain-text passwords from the settings, backups and old text files."""
        with self._lock:
            for file in (self.path, *self._backups()):
                try:
                    data = load_source_config(file)
                except (OSError, ValueError):
                    if file == self.path:
                        raise
                    file.unlink(missing_ok=True)  # A damaged backup is useless and may hold the password.
                    continue
                local = data.get("local")
                if isinstance(local, dict) and "local_password" in local:
                    del local["local_password"]
                    write_private(file, _encode(data))
            (legacy_folder / "local.password").unlink(missing_ok=True)

    def import_legacy_path(self, legacy_folder: Path) -> None:
        """Move the folder from the old local.path file into sources.json."""
        file = legacy_folder / "local.path"
        if not file.is_file() or file.is_symlink():
            return
        value = next(
            (line.strip() for line in file.read_text(encoding="utf-8").splitlines() if line.strip()), ""
        )
        with self._lock:
            data = self.load()
            local = data.get("local")
            local = dict(local) if isinstance(local, dict) else {"alias": "Local Files"}
            if value and not str(local.get("local_path") or "").strip():
                local["local_path"] = value
                write_private(self.path, _encode(_ordered({**data, "local": local})))
        file.unlink()
