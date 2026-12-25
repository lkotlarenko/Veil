# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Takes over the files of versions up to 0.10.0, once."""

from __future__ import annotations

import json
import logging
import re
import shutil
from pathlib import Path
from typing import TYPE_CHECKING, Any

from veil.core.errors import Problem
from veil.core.folders import Folders
from veil.core.i18n import N
from veil.security.files import write_private

if TYPE_CHECKING:
    from veil.app import Application

log = logging.getLogger("veil")

_MARK = "import/0.10"
_SECRET_FIELDS = ("local_password", "user_id", "api_key")
_PLACEHOLDER = "replace_with_your_"


def _encode(data: dict[str, Any]) -> bytes:
    return (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def _repair_windows_paths(text: str) -> str:
    """Escape single backslashes in the local fields.

    People paste paths such as C:\\Users\\Example without JSON escaping.
    """
    field = re.compile(r'("(?:local_path|local_password)"\s*:\s*")((?:\\.|[^"\\])*)(")', re.IGNORECASE)
    return field.sub(lambda m: m[1] + re.sub(r"\\\\|\\", lambda _: "\\\\", m[2]) + m[3], text)


def read_sources_file(path: Path) -> dict[str, Any]:
    """Read a sources.json. Raises ValueError if it is damaged."""
    text = path.read_text(encoding="utf-8")
    try:
        raw = json.loads(text)
    except json.JSONDecodeError:
        raw = json.loads(_repair_windows_paths(text))
    if not isinstance(raw, dict):
        raise ValueError("not an object")
    return raw


class OldInstallation:
    """Settings of 0.10.0 lie next to the program, the password in the user's settings folder."""

    def __init__(self, folder: Path | None, folders: Folders) -> None:
        self._folder = folder
        self._folders = folders

    def move_password(self) -> None:
        """Move the password hash to the new data folder."""
        old, new = self._folders.before / "auth.json", self._folders.data / "auth.json"
        if old != new and old.is_file() and not old.is_symlink():
            if not new.exists():
                write_private(new, old.read_bytes())
            old.unlink()

    def import_into(self, app: Application) -> list[str]:
        """Import settings and sources, then remove their secrets from the old files.

        Return short messages for the user.
        """
        self._remove_old_downloads()
        if self._folder is None or app.database.read("SELECT 1 FROM settings WHERE name = ?", _MARK):
            return []
        file = self._folder / "sources.json"
        if not file.is_file() and not (self._folder / "local.path").is_file():
            return []
        try:
            raw = read_sources_file(file) if file.is_file() else {}
        except (OSError, ValueError):
            # Do not start without the user's sources as if nothing had happened.
            return [N("Your old sources.json is damaged and could not be imported. It was not changed.")]
        local = raw.get("local")
        local = local if isinstance(local, dict) else {}
        notes = self._import_password(app, local)
        with app.database.transaction():
            notes += self._import_sources(app, raw)
            notes += self._import_folder(app, local)
            app.database.write("INSERT INTO settings VALUES ('veil', ?, '\"done\"')", _MARK)
        self._remove_secrets()
        return [*notes, N("Your settings from the previous version were taken over.")]

    def _import_password(self, app: Application, local: dict[str, Any]) -> list[str]:
        password = local.get("local_password")
        if not isinstance(password, str) or not password:
            password = self._first_line("local.password")
        if not password or app.owner.is_set:
            return []
        app.owner.set(password)
        notes = ["Your Local password is now the owner password of Veil."]
        if len(password) < 8:
            notes.append(N("It is short. Please choose a longer one."))
        return notes

    def _first_line(self, name: str) -> str:
        assert self._folder is not None  # noqa: S101 - checked by the caller
        try:
            lines = (self._folder / name).read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeError):
            return ""
        return next((line.strip() for line in lines if line.strip()), "")

    def _import_folder(self, app: Application, local: dict[str, Any]) -> list[str]:
        gallery = app.addons.stands.get("gallery")
        if gallery is None:
            return []
        settings = gallery.context.settings
        folder = str(local.get("local_path") or "").strip() or self._first_line("local.path")
        if folder:
            try:
                settings.set("folders", [folder])
            except Problem:
                return [N("The folder with your files was not found. Choose it again under Settings.")]
        return []

    @staticmethod
    def _import_sources(app: Application, raw: dict[str, Any]) -> list[str]:
        # Only somebody who comes from such an old version needs these.
        from veil.addons.booru.addon import BooruAddon
        from veil.addons.booru.definition import SourceDefinition

        booru = app.addons.addons.get("booru")
        if not isinstance(booru, BooruAddon):
            return []
        notes: list[str] = []
        for key, entry in raw.items():
            source_id = str(key).strip().lower()
            if source_id == "local":
                continue
            try:
                definition = SourceDefinition.from_dict(source_id, entry)
                booru.sources.add([definition])
                user_id, api_key = (str(entry.get(name) or "").strip() for name in ("user_id", "api_key"))
                if user_id and api_key and not api_key.lower().startswith(_PLACEHOLDER):
                    booru.sources.set_credentials(source_id, user_id, api_key)
            except Problem as exc:
                notes.append(
                    N("The source {name} needs your attention: {problem}", name=source_id[:40], problem=exc)
                )
        return notes

    def _remove_secrets(self) -> None:
        """Keep the old files as a readable copy, but without passwords and keys."""
        assert self._folder is not None  # noqa: S101 - checked by the caller
        for file in [self._folder / "sources.json", *self._folder.glob("sources.json.backup-*")]:
            if not file.is_file():
                continue
            try:
                data = read_sources_file(file)
            except (OSError, ValueError):
                file.unlink(missing_ok=True)  # A damaged backup is useless and may hold a password.
                continue
            for entry in data.values():
                if isinstance(entry, dict):
                    for name in _SECRET_FIELDS:
                        if entry.get(name):
                            entry[name] = ""
                    if "local_password" in entry:
                        del entry["local_password"]
            write_private(file, _encode(data))
        for name in ("local.password", "local.path"):
            (self._folder / name).unlink(missing_ok=True)

    def _remove_old_downloads(self) -> None:
        """Delete unfinished downloads of 0.10.0. They were temporary."""
        for base in {self._folders.before, self._folders.cache}:
            folder = base / "downloads"
            if folder.is_symlink() or not folder.is_dir():
                continue
            for job in folder.glob("job-*"):
                if job.is_dir() and not job.is_symlink():
                    shutil.rmtree(job, ignore_errors=True)
            try:
                folder.rmdir()
            except OSError:
                log.debug("The old downloads folder is not empty.")
