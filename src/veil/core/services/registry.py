# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The services that the owner set up. Their passwords and keys are only in ``security/secrets.py``."""

from __future__ import annotations

import json
import re
import secrets
import time
from collections.abc import Callable, Collection
from functools import cached_property
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from veil.core.database import Database, Migration
from veil.core.errors import Problem
from veil.core.i18n import t, together
from veil.core.services.base import (
    CHAT,
    SEARCH,
    SPEECH,
    STORAGE,
    TOOLS,
    VISION,
    Field,
    Service,
    StorageService,
)
from veil.core.services.folder import ScopedFolder
from veil.security.secrets import SecretStore
from veil.security.service_client import ServiceClient

if TYPE_CHECKING:
    from veil.core.language.speaking import Speaker
    from veil.core.services.mcp import ToolService
    from veil.core.services.search import SearchService
    from veil.core.services.speech import SpeechService
    from veil.core.services.vision import VisionService

MIGRATIONS: tuple[Migration, ...] = (
    (
        "CREATE TABLE services (id TEXT PRIMARY KEY, type TEXT NOT NULL, name TEXT NOT NULL, config TEXT NOT NULL,"
        " created REAL NOT NULL) WITHOUT ROWID",
        "CREATE TABLE installation (only INTEGER PRIMARY KEY CHECK (only = 1), id TEXT NOT NULL)",
    ),
)
MAX_SERVICES = 20
MAX_NAME = 60
MAX_VALUE = 1000
# Whoever changes one of these decides who gets the password. So it has to be entered again.
WHERE = ("url", "home", "plain", "here")
_FOLDER = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,99}")


class Services:
    """All methods may be called by any thread. Without ``active``, there is never a service, whatever the database says:
    services belong to the owner of Veil, and members of the household have none."""

    def __init__(
        self, database: Database, store: SecretStore, client: ServiceClient, *, active: bool = True
    ) -> None:
        self._active = active
        self._database = database
        self._secrets = store
        self.client = client
        # Who uses services: a name for people, and a question for the ids of those in use.
        self._users: dict[str, tuple[str, Callable[[], Collection[str]]]] = {}
        self._open: dict[str, Service] = {}

    @cached_property
    def _types(self) -> dict[str, type[Service]]:
        """To add a kind of service, write its class and name it here. Nothing else changes."""
        from veil.core.services.chat import ChatService
        from veil.core.services.mcp import ToolService
        from veil.core.services.s3 import S3Storage
        from veil.core.services.search import SearchService
        from veil.core.services.speech import SpeechService
        from veil.core.services.vision import VisionService
        from veil.core.services.webdav import WebDavStorage

        return {
            service.type: service
            for service in (
                S3Storage,
                WebDavStorage,
                VisionService,
                ChatService,
                SpeechService,
                SearchService,
                ToolService,
            )
        }

    # --- What there is ---

    def types(self) -> list[dict[str, Any]]:
        """Describe the forms for a new service."""
        return [
            {
                "type": kind.type, "name": kind.name, "note": kind.note, "purpose": kind.purpose, "fields": [item.public() for item in kind.config_schema],
                "presets": [preset.public() for preset in kind.presets],
            }
            for kind in self._types.values()
        ]  # fmt: skip

    def _rows(self) -> list[Any]:
        return self._database.read("SELECT * FROM services ORDER BY created, id") if self._active else []

    def _row(self, service_id: str) -> Any:
        rows = self._database.read("SELECT * FROM services WHERE id = ?", service_id) if self._active else []
        if not rows or rows[0]["type"] not in self._types:
            raise Problem("This service no longer exists.", status=404, code="no_service")
        return rows[0]

    def public(self) -> list[dict[str, Any]]:
        """Describe all services without their secrets."""
        found = []
        for row in self._rows():
            kind = self._types.get(row["type"])
            if kind is None:
                continue
            values = json.loads(row["config"])
            found.append(
                {
                    "id": row["id"], "type": kind.type, "type_name": kind.name, "purpose": kind.purpose, "name": row["name"], "values": values,
                    "ready": all(self._secrets.has(_secret(row["id"], item.name)) for item in kind.config_schema if item.kind == "secret" and item.required),
                    "used_by": self.used_by(row["id"]),
                }
            )  # fmt: skip
        return found

    def name_of(self, service_id: str) -> str:
        rows = self._database.read("SELECT name FROM services WHERE id = ?", service_id)
        return str(rows[0]["name"]) if rows else ""

    def check(self, service_id: str) -> None:
        """Raise a Problem if somebody chose a place for files that does not exist."""
        if service_id and self._types[self._row(service_id)["type"]].purpose != STORAGE:
            raise Problem("This service cannot keep files.")

    def used_by(self, service_id: str) -> list[str]:
        return [name for name, asked in self._users.values() if service_id in asked()]

    def tell_use(self, user_id: str, name: str, asked: Callable[[], Collection[str]]) -> None:
        """Remember who may use a service, so that nobody deletes one that is needed."""
        self._users[user_id] = (name, asked)

    def forget_use(self, user_id: str) -> None:
        self._users.pop(user_id, None)

    # --- Changing ---

    @staticmethod
    def _clean(item: Field, value: Any) -> Any:
        if item.kind == "switch":
            if not isinstance(value, bool):
                raise Problem(t("Choose on or off for “{label}”.", label=item.label))
            return value
        if not isinstance(value, str) or len(value) > MAX_VALUE or not value.isprintable():
            raise Problem(t("Enter a shorter text without line breaks for “{label}”.", label=item.label))
        value = value.strip()
        if item.required and not value and item.kind != "secret":
            raise Problem(t("“{label}” is still empty.", label=item.label))
        if item.name == "folder":
            return clean_folder(value)
        return value.rstrip("/") if item.kind == "address" else value

    def _complete(self, kind: type[Service], given: Any, service_id: str) -> dict[str, Any]:
        """Check the values of a form, and add the secrets that are saved already."""
        if not isinstance(given, dict) or set(given) - {item.name for item in kind.config_schema}:
            raise Problem("Veil could not read this request.")
        values = {
            item.name: self._clean(item, given.get(item.name, item.default)) for item in kind.config_schema
        }
        before = json.loads(self._row(service_id)["config"]) if service_id else {}
        moved = any((values.get(name) or "") != (before.get(name) or "") for name in WHERE)
        for item in kind.config_schema:
            if item.kind == "secret" and not values[item.name]:
                saved = self._secrets.get(_secret(service_id, item.name)) if service_id and not moved else ""
                if not saved and not item.required:
                    if service_id and moved and self._secrets.has(_secret(service_id, item.name)):
                        raise Problem(
                            t("Enter “{label}” again, because the address has changed.", label=item.label)
                        )
                    continue
                if not saved:
                    raise Problem(
                        t("Enter “{label}” again, because the address has changed.", label=item.label)
                        if service_id and moved
                        else t("“{label}” is still empty.", label=item.label)
                    )
                values[item.name] = saved
        return values

    def _kind(self, name: str) -> type[Service]:
        if name not in self._types:
            raise Problem("Choose what kind of service it is.")
        return self._types[name]

    def test(self, kind: str, given: Any, service_id: str = "") -> None:
        """Try the values of a form without saving them."""
        chosen = self._kind(self._row(service_id)["type"] if service_id else kind)
        chosen(self.client, self._complete(chosen, given, service_id), patient=False).test_connection()

    def save(self, kind: str, name: str, given: Any, service_id: str = "") -> str:
        """Add a service, or change one. The connection must work, so that nobody finds out later."""
        if not self._active:
            raise Problem("Only the owner of this Veil can use services.", status=403)
        name = name.strip()
        if not name or len(name) > MAX_NAME or not name.isprintable():
            raise Problem(t("Give the service a name with up to {most} characters.", most=MAX_NAME))
        chosen = self._kind(self._row(service_id)["type"] if service_id else kind)
        values = self._complete(chosen, given, service_id)
        chosen(self.client, values, patient=False).test_connection()
        hidden = {item.name for item in chosen.config_schema if item.kind == "secret"}
        config = json.dumps({key: value for key, value in values.items() if key not in hidden})
        with self._database.transaction():
            if not service_id:
                if len(self._rows()) >= MAX_SERVICES:
                    raise Problem(t("Veil keeps up to {most} services. Remove one first.", most=MAX_SERVICES))
                service_id = secrets.token_hex(8)
                self._database.write(
                    "INSERT INTO services VALUES (?, ?, ?, ?, ?)", service_id, chosen.type, name, config, time.time()
                )  # fmt: skip
            else:
                self._database.write("UPDATE services SET name = ?, config = ? WHERE id = ?", name, config, service_id)  # fmt: skip
            for key in hidden:
                self._secrets.set(_secret(service_id, key), values[key])
        self._open.pop(service_id, None)
        return service_id

    def remove(self, service_id: str) -> None:
        """Forget a service. What Veil stored there stays."""
        self._row(service_id)
        if used := self.used_by(service_id):
            raise Problem(t("{join} still uses this service. Choose something else there first.", join=together(used)), status=409)  # fmt: skip
        self._database.write("DELETE FROM services WHERE id = ?", service_id)
        self._secrets.forget(_secret(service_id, ""))
        self._open.pop(service_id, None)

    # --- Using ---

    def _service(self, service_id: str) -> Service:
        known = self._open.get(service_id)
        if known is None:
            row = self._row(service_id)
            kind = self._types[row["type"]]
            values = json.loads(row["config"])
            for item in kind.config_schema:
                if item.kind == "secret":
                    values[item.name] = self._secrets.get(_secret(service_id, item.name)) or ""
                    if not values[item.name] and item.required:
                        raise Problem(
                            t("Enter the password or key of “{name}” again. You find it in the settings, under “Services”.", name=row['name']),
                            status=409, code="no_secret",
                        )  # fmt: skip
            known = self._open[service_id] = kind(self.client, values)
        return known

    def folder(self, service_id: str, path: str, *, shared: bool = False) -> ScopedFolder:
        """Open the folder of one part of Veil. Unless it is ``shared``, only this installation may use it."""
        service = self._service(service_id)
        if not isinstance(service, StorageService):
            raise Problem("This service cannot keep files.")
        return ScopedFolder(
            service, str(service.values.get("folder") or ""), path, "" if shared else self.installation
        )

    def eyes(self) -> list[tuple[str, str]]:
        """The services that can describe pictures: their ids and names."""
        found = ((row, self._types.get(row["type"])) for row in self._rows())
        return [
            (row["id"], row["name"]) for row, kind in found if kind is not None and kind.purpose == VISION
        ]

    def eye(self, service_id: str) -> VisionService:
        """Open a service that can describe pictures."""
        from veil.core.services.vision import VisionService

        service = self._service(service_id)
        if not isinstance(service, VisionService):
            raise Problem("This service cannot describe pictures.")
        return service

    def speakers(self) -> list[dict[str, str]]:
        """The services that can answer questions: how each is called, its usual model, and how far a question travels."""
        found = []
        for row in self._rows():
            kind = self._types.get(row["type"])
            if kind is not None and kind.purpose == CHAT:
                values = json.loads(row["config"])
                where = "here" if values.get("here") else "home" if values.get("home") else "cloud"
                host = urlsplit(str(values.get("url") or "")).hostname or ""
                found.append({"id": row["id"], "name": row["name"], "model": values.get("model") or "", "where": where, "host": host})  # fmt: skip
        return found

    def speaker(self, service_id: str, model: str) -> Speaker:
        """Open a service that can answer questions. Without ``model``, it is the usual one."""
        from veil.core.services.chat import ChatService

        service = self._service(service_id)
        if not isinstance(service, ChatService):
            raise Problem("This service cannot answer questions.")
        return service.speaker(model or str(service.values.get("model") or ""))

    def readers(self) -> list[dict[str, Any]]:
        """The services that read aloud: how each is called, its voices, and how far a text travels."""
        from veil.core.services.speech import voices_in

        found = []
        for row in self._rows():
            kind = self._types.get(row["type"])
            if kind is not None and kind.purpose == SPEECH:
                values = json.loads(row["config"])
                where = "here" if values.get("here") else "home" if values.get("home") else "cloud"
                found.append({"id": row["id"], "name": row["name"], "where": where, "voices": voices_in(str(values.get("voices") or ""))})  # fmt: skip
        return found

    def reader(self, service_id: str) -> SpeechService:
        from veil.core.services.speech import SpeechService

        service = self._service(service_id)
        if not isinstance(service, SpeechService):
            raise Problem("This service cannot read aloud.")
        return service

    def searchers(self) -> list[dict[str, Any]]:
        """The services that search the web: how each is called, what it can look for, and how far a question travels."""
        from veil.core.services.search import kinds_of

        found = []
        for row in self._rows():
            kind = self._types.get(row["type"])
            if kind is not None and kind.purpose == SEARCH:
                values = json.loads(row["config"])
                where = "here" if values.get("here") else "home" if values.get("home") else "cloud"
                found.append({"id": row["id"], "name": row["name"], "where": where, "kinds": kinds_of(str(values.get("url") or ""))})  # fmt: skip
        return found

    def searcher(self, service_id: str) -> SearchService:
        from veil.core.services.search import SearchService

        service = self._service(service_id)
        if not isinstance(service, SearchService):
            raise Problem("This service cannot search the web.")
        return service

    def tool_servers(self) -> list[tuple[str, str]]:
        """The servers with more tools for a model: their ids and names."""
        return [(row["id"], row["name"]) for row in self._rows() if (kind := self._types.get(row["type"])) and kind.purpose == TOOLS]  # fmt: skip

    def tool_server(self, service_id: str) -> ToolService:
        from veil.core.services.mcp import ToolService

        service = self._service(service_id)
        if not isinstance(service, ToolService):
            raise Problem("This service has no tools.")
        return service

    @property
    def installation(self) -> str:
        """A random name for this installation. It says nothing about the computer or its owner."""
        with self._database.transaction():
            rows = self._database.read("SELECT id FROM installation")
            if not rows:
                self._database.write("INSERT INTO installation VALUES (1, ?)", secrets.token_hex(8))
                rows = self._database.read("SELECT id FROM installation")
        return str(rows[0]["id"])


def clean_folder(value: str) -> str:
    """Return a folder such as ``home/veil``. Nothing in it can lead somewhere else."""
    parts = [part.strip() for part in value.strip("/").split("/")] if value.strip("/ ") else []
    if len(parts) > 8 or any(not _FOLDER.fullmatch(part) or ".." in part for part in parts):
        raise Problem("Folder: use letters, numbers, spaces, dots and dashes, and “/” between folders.")
    return "/".join(parts)


def _secret(service_id: str, name: str) -> str:
    return f"service/{service_id}/{name}"
