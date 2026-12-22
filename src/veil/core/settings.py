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
from veil.security.secrets import SecretStore

MIGRATIONS: tuple[Migration, ...] = (
    ("CREATE TABLE settings (owner TEXT NOT NULL, name TEXT NOT NULL, value TEXT NOT NULL,"
     " PRIMARY KEY (owner, name)) WITHOUT ROWID",),
)  # fmt: skip
MAX_TEXT = 4096


@dataclass(frozen=True)
class Setting:
    """One setting. The page builds its form from this, so addons need no own form."""

    name: str
    kind: Literal["switch", "number", "text", "choice", "folder", "secret"]
    label: str
    default: Any = None
    choices: tuple[str, ...] = ()
    minimum: int = 0
    maximum: int = 2**31
    help: str = ""

    def check(self, value: Any) -> Any:
        """Return a clean value or raise a Problem with a message for the user."""
        if self.kind == "switch":
            if isinstance(value, bool):
                return value
            raise Problem(f"{self.label}: choose on or off.")
        if self.kind == "number":
            if (
                isinstance(value, int)
                and not isinstance(value, bool)
                and self.minimum <= value <= self.maximum
            ):
                return value
            raise Problem(f"{self.label}: enter a number from {self.minimum} to {self.maximum}.")
        if not isinstance(value, str) or len(value) > MAX_TEXT or "\0" in value:
            raise Problem(f"{self.label}: enter a shorter text.")
        value = value.strip()
        if self.kind == "choice" and value not in self.choices:
            raise Problem(f"{self.label}: choose one of the options.")
        if self.kind == "folder" and value:
            return str(usable_folder(value))
        return value

    def public(self) -> dict[str, Any]:
        return {
            "name": self.name, "kind": self.kind, "label": self.label, "help": self.help,
            "default": None if self.kind == "secret" else self.default, "choices": list(self.choices),
            "minimum": self.minimum, "maximum": self.maximum,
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
        self, database: Database, secrets: SecretStore, owner: str, schema: Sequence[Setting]
    ) -> None:
        self._database = database
        self._secrets = secrets
        self.owner = owner
        self.schema = {setting.name: setting for setting in schema}
        self.on_change: list[Callable[[str], None]] = []

    def _secret_name(self, name: str) -> str:
        return f"setting/{self.owner}/{name}"

    def get(self, name: str) -> Any:
        setting = self.schema[name]
        if setting.kind == "secret":
            return self._secrets.get(self._secret_name(name)) or ""
        rows = self._database.read(
            "SELECT value FROM settings WHERE owner = ? AND name = ?", self.owner, name
        )
        if not rows:
            return setting.default
        value = json.loads(rows[0]["value"])
        if setting.kind == "folder":
            return value  # A folder on a drive that is not connected stays chosen.
        try:
            return setting.check(value)
        except ValueError:
            return setting.default

    def set(self, name: str, value: Any) -> None:
        setting = self.schema.get(name)
        if setting is None:
            raise Problem("Unknown setting.")
        clean = setting.check(value)
        if setting.kind == "secret":
            self._secrets.set(self._secret_name(name), clean)
        else:
            self._database.write(
                "INSERT INTO settings VALUES (?, ?, ?) ON CONFLICT DO UPDATE SET value = excluded.value",
                self.owner, name, json.dumps(clean),
            )  # fmt: skip
        for changed in self.on_change:
            changed(name)

    def public(self) -> dict[str, Any]:
        """Return all values for the page. Secrets only say whether they are set."""
        return {
            name: bool(self.get(name)) if setting.kind == "secret" else self.get(name)
            for name, setting in self.schema.items()
        }
