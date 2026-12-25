# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Typed settings of Veil and its addons, stored in the database."""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from veil.core.database import Database, Migration
from veil.core.errors import Problem
from veil.core.i18n import t
from veil.core.picker import FolderPicker
from veil.security.paths import FolderRights
from veil.security.secrets import SecretStore

MIGRATIONS: tuple[Migration, ...] = (
    ("CREATE TABLE settings (owner TEXT NOT NULL, name TEXT NOT NULL, value TEXT NOT NULL,"
     " PRIMARY KEY (owner, name)) WITHOUT ROWID",),
)  # fmt: skip
MAX_TEXT = 4096
MAX_FOLDERS = 32


@dataclass(frozen=True)
class Setting:
    """One setting. The page builds its form from this, so addons need no own form.

    ``folders`` is a list of folders on this computer, at most ``maximum``. The
    page chooses them by clicking and only knows their names. A number may have
    ``presets``, which are shown as buttons, and a ``unit`` such as "GB". A ``service`` is the id of a place
    where files may be kept, or an empty text for this computer. A setting that ``needs`` another one is
    only shown with it.
    """

    name: str
    kind: Literal["switch", "number", "text", "choice", "folders", "secret", "service"]
    label: str
    default: Any = None
    choices: tuple[str, ...] = ()
    minimum: int = 0
    maximum: int = 2**31
    help: str = ""
    shared: bool = False  # Folders in which other addons may put files.
    presets: tuple[int, ...] = ()
    unit: str = ""
    needs: str = ""

    def check(self, value: Any) -> Any:
        """Return a clean value or raise a Problem with a message for the user."""
        if self.kind == "switch":
            if isinstance(value, bool):
                return value
            raise Problem(t("{label}: choose on or off.", label=self.label))
        if self.kind == "number":
            if (
                isinstance(value, int)
                and not isinstance(value, bool)
                and self.minimum <= value <= self.maximum
            ):
                return value
            raise Problem(
                t(
                    "{label}: enter a number from {minimum} to {maximum}.",
                    label=self.label,
                    minimum=self.minimum,
                    maximum=self.maximum,
                )
            )
        if self.kind == "folders":
            return self._check_folders(value)
        if not isinstance(value, str) or len(value) > MAX_TEXT or "\0" in value:
            raise Problem(t("{label}: enter a shorter text.", label=self.label))
        value = value.strip()
        if self.kind == "choice" and value not in self.choices:
            raise Problem(t("{label}: choose one of the options.", label=self.label))
        return value

    def _check_folders(self, value: Any, keep: Sequence[str] = ()) -> list[str]:
        """``keep`` are folders chosen earlier. Their drive may not be connected now."""
        if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
            raise Problem(t("{label}: choose a folder.", label=self.label))
        if len(value) > min(self.maximum, MAX_FOLDERS):
            raise Problem(
                t(
                    "{label}: choose at most {maximum}.",
                    label=self.label,
                    maximum=min(self.maximum, MAX_FOLDERS),
                )
            )
        paths = list(dict.fromkeys(Path(item) if item in keep else usable_folder(item) for item in value))
        for path in paths:
            for other in paths:
                if path != other and path.is_relative_to(other):
                    raise Problem(
                        t(
                            "“{name}” is already part of “{name2}”. Choose only one of them.",
                            name=path.name,
                            name2=other.name or other,
                        )
                    )
        return [str(path) for path in paths]

    def public(self) -> dict[str, Any]:
        return {
            "name": self.name, "kind": self.kind, "label": self.label, "help": self.help,
            "default": None if self.kind == "secret" else self.default, "choices": [str(choice) for choice in self.choices],
            "labels": [t(choice) for choice in self.choices],
            "minimum": self.minimum, "maximum": self.maximum, "presets": list(self.presets), "unit": self.unit,
            "needs": self.needs,
        }  # fmt: skip


def usable_folder(value: str) -> Path:
    """Return an existing folder as an absolute path without links."""
    if value.startswith(("\\\\", "//")):
        # Merely looking at such a path sends the user's Windows login to that server.
        raise Problem("Folders on other computers are not supported yet.")
    try:
        folder = Path(value).expanduser()
        if folder.is_absolute() and folder.is_dir():
            return folder.resolve(strict=True)
    except (OSError, RuntimeError):
        pass
    raise Problem("This folder does not exist or cannot be opened.")


class Settings:
    """The settings of one owner, which is Veil itself or an addon."""

    def __init__(
        self, database: Database, secrets: SecretStore, owner: str, schema: Sequence[Setting],
        picker: FolderPicker | None = None, rights: FolderRights | None = None,
    ) -> None:  # fmt: skip
        self._rights = rights or FolderRights()
        self._picker = picker or FolderPicker()
        self._database = database
        self._secrets = secrets
        self.owner = owner
        self.schema = {setting.name: setting for setting in schema}
        self.on_change: list[Callable[[str], None]] = []
        # More checks for new values, by the name of the setting. They raise a Problem.
        self.checks: dict[str, Callable[[Any], None]] = {}

    def _secret_name(self, name: str) -> str:
        return f"setting/{self.owner}/{name}"

    def get(self, name: str) -> Any:
        setting = self.schema[name]
        if setting.kind == "secret":
            return self._secrets.get(self._secret_name(name)) or ""
        if setting.kind == "folders" and not self._rights.chooses:
            return [str(folder) for folder in self._rights.folders(self.owner)] if setting.shared else []
        rows = self._database.read(
            "SELECT value FROM settings WHERE owner = ? AND name = ?", self.owner, name
        )
        if not rows:
            return setting.default
        value = json.loads(rows[0]["value"])
        if setting.kind == "folders":
            return value  # A folder on a drive that is not connected stays chosen.
        try:
            return setting.check(value)
        except ValueError:
            return setting.default

    def set(self, name: str, value: Any) -> None:
        setting = self.schema.get(name)
        if setting is None:
            raise Problem("Unknown setting.")
        if setting.kind == "folders" and not self._rights.chooses:
            raise Problem("Only the owner of this Veil can choose folders of this computer.", status=403)
        clean: Any
        if setting.kind == "folders":
            clean = setting._check_folders(value, keep=self.get(name) or ())
        else:
            clean = setting.check(value)
        if check := self.checks.get(name):
            check(clean)
        if setting.kind == "secret":
            self._secrets.set(self._secret_name(name), clean)
        else:
            self._database.write(
                "INSERT INTO settings VALUES (?, ?, ?) ON CONFLICT DO UPDATE SET value = excluded.value",
                self.owner, name, json.dumps(clean),
            )  # fmt: skip
        for changed in self.on_change:
            changed(name)

    def forget(self) -> None:
        """Delete all values, also the secret ones."""
        self._database.write("DELETE FROM settings WHERE owner = ?", self.owner)
        self._secrets.forget(self._secret_name(""))

    def set_from_page(self, name: str, value: Any) -> None:
        """Change a setting for the page, which names folders by their ids."""
        setting = self.schema.get(name)
        if setting is not None and setting.kind == "folders" and isinstance(value, list):
            value = [str(self._picker.find(item)) for item in value]
        self.set(name, value)

    def _public_value(self, name: str, setting: Setting) -> Any:
        value = self.get(name)
        if setting.kind == "secret":
            return bool(value)
        if setting.kind == "folders":
            return [
                {**self._picker.describe(Path(item)), "missing": not Path(item).is_dir()}
                for item in value or ()
            ]
        return value

    def public(self) -> dict[str, Any]:
        """Return all values for the page: secrets only as set or not, folders without their path."""
        return {name: self._public_value(name, setting) for name, setting in self.schema.items()}
