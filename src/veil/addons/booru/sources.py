# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The sources the user added, stored in the database."""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterable, Mapping
from functools import partial
from typing import Any

from veil.addons.booru.client import SourceClient
from veil.addons.booru.definition import SourceDefinition
from veil.core.contract import AddonContext
from veil.core.database import Migration
from veil.core.errors import Problem

MIGRATIONS: tuple[Migration, ...] = (
    ("CREATE TABLE booru_sources (id TEXT PRIMARY KEY, alias TEXT NOT NULL, source_url TEXT NOT NULL,"
     " source_img_path TEXT NOT NULL, api TEXT NOT NULL DEFAULT '', api_host TEXT NOT NULL DEFAULT '',"
     " api_requires_key INTEGER NOT NULL DEFAULT 0, enabled INTEGER NOT NULL DEFAULT 1) WITHOUT ROWID",),
)  # fmt: skip
MAX_SOURCES = 500
MAX_CREDENTIAL = 512


def check_unique(definitions: Iterable[SourceDefinition]) -> None:
    """Every id, name and host may belong to one source only."""
    owners: dict[str, str] = {}
    for definition in definitions:
        for token in definition.aliases:
            if owners.setdefault(token, definition.id) != definition.id:
                raise Problem(f"There already is a source with the name or address {token}.")


class SourceStore:
    """All sources and one client for each enabled source."""

    def __init__(self, context: AddonContext, min_interval: float) -> None:
        self._context = context
        self._min_interval = min_interval
        self._lock = threading.RLock()
        self.clients: dict[str, SourceClient] = {}
        self._reload()

    # --- Reading ---

    def definitions(self) -> list[SourceDefinition]:
        rows = self._context.database.read("SELECT * FROM booru_sources ORDER BY alias COLLATE NOCASE")
        return [self._definition(row) for row in rows]

    @staticmethod
    def _definition(row: sqlite3.Row) -> SourceDefinition:
        return SourceDefinition(
            id=row["id"], alias=row["alias"], source_url=row["source_url"],
            source_img_path=row["source_img_path"], api=row["api"], api_host=row["api_host"],
            api_requires_key=bool(row["api_requires_key"]), enabled=bool(row["enabled"]),
        )  # fmt: skip

    def public(self) -> list[dict[str, Any]]:
        with self._lock:
            return [
                {
                    **client.definition.public_dict(),
                    "needs_key": client.definition.api_requires_key,
                    "has_key": self._context.has_secret(f"{source_id}/api_key"),
                }
                for source_id, client in self.clients.items()
            ]

    def client(self, source_id: str) -> SourceClient:
        with self._lock:
            client = self.clients.get(source_id.strip().lower())
        if client is None:
            raise Problem("This source does not exist. Choose another one.")
        return client

    def _reload(self) -> None:
        """Bring the clients up to date. Unchanged sources keep their client and its cache."""
        with self._lock:
            wanted = {definition.id: definition for definition in self.definitions() if definition.enabled}
            for source_id, client in list(self.clients.items()):
                if wanted.get(source_id) != client.definition:
                    self.clients.pop(source_id).close()
            for source_id, definition in wanted.items():
                if source_id not in self.clients:
                    self.clients[source_id] = SourceClient(
                        definition, self._min_interval, self._context.outbound,
                        partial(self._credentials, source_id), environment=self._context.seat.is_owner,
                    )  # fmt: skip
            ordered = {source_id: self.clients[source_id] for source_id in wanted}
            # Others hold on to this dictionary, so change it in place.
            self.clients.clear()
            self.clients.update(ordered)

    # --- Changing ---

    def add(self, definitions: Iterable[SourceDefinition]) -> None:
        """Add checked sources, all or none."""
        with self._lock:
            new = list(definitions)
            existing = self.definitions()
            check_unique([*existing, *new])
            if len(existing) + len(new) > MAX_SOURCES:
                raise Problem(f"Veil supports up to {MAX_SOURCES} sources.")
            with self._context.database.transaction():
                for item in new:
                    self._context.database.write(
                        "INSERT INTO booru_sources VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                        item.id, item.alias, item.source_url, item.source_img_path, item.api, item.api_host,
                        int(item.api_requires_key), int(item.enabled),
                    )  # fmt: skip
            self._reload()

    def add_found(self, found: Mapping[str, Any]) -> SourceDefinition:
        """Add a site that was just checked, under a free id and name."""
        with self._lock:
            existing = self.definitions()
            ids = {definition.id for definition in existing} | {"local"}
            names = {token for definition in existing for token in definition.aliases}
            source_id, number = str(found["key"])[:32], 2
            while source_id in ids:
                source_id = f"{str(found['key'])[: 31 - len(str(number))]}-{number}"
                number += 1
            alias, number = str(found["alias"])[:80], 2
            while alias.casefold() in names:
                alias = f"{str(found['alias'])[: 79 - len(str(number))]} {number}"
                number += 1
            definition = SourceDefinition(
                source_id, alias, str(found["source_url"]), str(found["source_img_path"])
            )
            self.add([definition])
            return definition

    def remove(self, source_id: str) -> None:
        with self._lock:
            if not self._context.database.write("DELETE FROM booru_sources WHERE id = ?", source_id):
                raise Problem("This source does not exist any more.")
            self._save_credentials(source_id, "", "")
            self._reload()

    # --- API keys ---

    def _credentials(self, source_id: str) -> tuple[str, str]:
        get = self._context.get_secret
        return get(f"{source_id}/user_id"), get(f"{source_id}/api_key")

    def _save_credentials(self, source_id: str, user_id: str, api_key: str) -> None:
        self._context.set_secret(f"{source_id}/user_id", user_id)
        self._context.set_secret(f"{source_id}/api_key", api_key)

    def set_credentials(self, source_id: str, user_id: str, api_key: str) -> None:
        """Save the access data of a source, or delete it with two empty values."""
        user_id, api_key = user_id.strip(), api_key.strip()
        client = self.client(source_id)
        if not client.definition.api_requires_key:
            raise Problem("This source needs no API key.")
        if bool(user_id) != bool(api_key) or (user_id and not user_id.isdigit()):
            raise Problem("Enter both the user ID, which is a number, and the API key.")
        if len(user_id) + len(api_key) > MAX_CREDENTIAL or not api_key.isprintable():
            raise Problem("This does not look like an API key.")
        self._save_credentials(client.source_id, user_id, api_key)

    def close(self) -> None:
        with self._lock:
            for client in self.clients.values():
                client.close()
