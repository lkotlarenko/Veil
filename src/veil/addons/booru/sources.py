# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The sources the user added, stored in the database."""

from __future__ import annotations

import re
import sqlite3
import threading
from collections.abc import Callable, Iterable, Mapping
from dataclasses import replace
from functools import partial
from typing import Any

from veil.addons.booru.client import SourceClient
from veil.addons.booru.definition import SourceDefinition, SourceError
from veil.addons.booru.keyed import discover_with_key, working
from veil.addons.booru.polite import PoliteClient
from veil.addons.booru.thumbs import Thumbs
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.i18n import N, t

MAX_SOURCES = 500
MAX_CREDENTIAL = 512
_USER = re.compile(r"[\w.@+-]{1,100}")  # A number on most sites, and a login name on some.


def check_unique(definitions: Iterable[SourceDefinition]) -> None:
    """Every id, name and host may belong to one source only."""
    owners: dict[str, str] = {}
    for definition in definitions:
        for token in definition.aliases:
            if owners.setdefault(token, definition.id) != definition.id:
                raise Problem(t("There already is a source with the name or address {token}.", token=token))


class SourceStore:
    """All sources and one client for each enabled source."""

    def __init__(self, context: AddonContext, min_interval: float) -> None:
        self._context = context
        self._min_interval = min_interval
        self.outbound = PoliteClient(context.outbound, min_interval)
        self.thumbs = Thumbs()
        self._lock = threading.RLock()
        self.clients: dict[str, SourceClient] = {}
        self._reload()

    # --- Reading ---

    def definitions(self) -> list[SourceDefinition]:
        rows = self._context.database.read("SELECT * FROM booru_sources ORDER BY alias COLLATE NOCASE")
        return [self._definition(row) for row in rows]

    def _definition(self, row: sqlite3.Row) -> SourceDefinition:
        plain = SourceDefinition(
            id=row["id"], alias=row["alias"], source_url=row["source_url"],
            source_img_path=row["source_img_path"], api=row["api"], api_host=row["api_host"],
            api_requires_key=bool(row["api_requires_key"]), enabled=bool(row["enabled"]), key_way=row["key_way"],
        )  # fmt: skip
        if row["key_host"] and self._context.has_secret(f"{plain.id}/api_key"):
            return _keyed(plain, row["key_host"])
        return plain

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
                        definition, self._min_interval, self.outbound,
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
                raise Problem(t("Veil supports up to {most} sources.", most=MAX_SOURCES))
            with self._context.database.transaction():
                for item in new:
                    self._context.database.write(
                        "INSERT INTO booru_sources (id, alias, source_url, source_img_path, api, api_host, api_requires_key, enabled, key_way)"
                        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        item.id, item.alias, item.source_url, item.source_img_path, item.api, item.api_host,
                        int(item.api_requires_key), int(item.enabled), item.key_way,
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
                source_id, alias, str(found["source_url"]), str(found["source_img_path"]),
                api=str(found.get("api", "")), api_host=str(found.get("api_host", "")),
                api_requires_key=bool(found.get("api_requires_key")), key_way=str(found.get("key_way", "")),
            )  # fmt: skip
            self.add([definition])
            return definition

    def remove(self, source_id: str) -> None:
        with self._lock:
            if not self._context.database.write("DELETE FROM booru_sources WHERE id = ?", source_id):
                raise Problem("This source no longer exists.")
            self._save_credentials(source_id, "", "")
            self._reload()

    # --- API keys ---

    def _credentials(self, source_id: str) -> tuple[str, str]:
        get = self._context.get_secret
        return get(f"{source_id}/user_id"), get(f"{source_id}/api_key")

    def _save_credentials(self, source_id: str, user_id: str, api_key: str) -> None:
        self._context.set_secret(f"{source_id}/user_id", user_id)
        self._context.set_secret(f"{source_id}/api_key", api_key)

    def access(self, source_id: str) -> dict[str, Any]:
        """What a form may show. The key itself never leaves this class."""
        client = self.client(source_id)
        user_id, key = self._credentials(client.source_id)
        return {"user_id": user_id, "has_key": bool(key)}

    def forget_key(self, source_id: str) -> None:
        with self._lock:
            self._save_credentials(self.client(source_id).source_id, "", "")
            self._reload()

    def check_access(self, user_id: str, api_key: str) -> tuple[str, str]:
        """Return access data as it is stored, or say what is wrong with it."""
        user_id, api_key = user_id.strip(), api_key.strip()
        if not _USER.fullmatch(user_id) or not api_key:
            raise Problem("Enter both the user ID and the API key.")
        if len(user_id) + len(api_key) > MAX_CREDENTIAL or not api_key.isprintable() or " " in api_key:
            raise Problem("This does not look like an API key.")
        return user_id, api_key

    def set_credentials(self, source_id: str, user_id: str, api_key: str) -> bool:
        """Save the access data of a source. Without a key, the saved one stays.

        Return False if nobody knows yet whether the site takes a key. ``try_key`` finds that out.
        """
        client = self.client(source_id)
        access = self.check_access(user_id, api_key or self._credentials(client.source_id)[1])
        if not client.definition.api_requires_key:
            return False
        self._save_credentials(client.source_id, *access)
        return True

    def try_key(self, source_id: str, user_id: str, api_key: str) -> None:
        """Ask the site for its newest posts with this key, and keep the key if that works."""
        plain = self.client(source_id).definition
        user_id, api_key = self.check_access(user_id, api_key)
        found, _posts = working(
            plain, self.outbound, user_id, api_key, lambda trial: trial.fetch_listing([], 0).posts
        )
        with self._lock:
            self._save_credentials(self.client(source_id).source_id, user_id, api_key)
            self._context.database.write("UPDATE booru_sources SET key_host = ?, key_way = ? WHERE id = ?", found.api_host, found.key_way, plain.id)  # fmt: skip
            self._reload()

    def add_with_key(self, url: str, user_id: str, api_key: str, progress: Callable[[str], None]) -> SourceDefinition:  # fmt: skip
        """Add a site that shows nothing without a key."""
        user_id, api_key = self.check_access(user_id, api_key)
        found = discover_with_key(self.outbound, url, user_id, api_key, progress)
        with self._lock:
            facts = {name: getattr(found, name) for name in ("alias", "source_url", "source_img_path", "api", "api_host", "api_requires_key", "key_way")}  # fmt: skip
            source = self.add_found({"key": found.id, **facts})
            self._save_credentials(source.id, user_id, api_key)
        return source

    # --- Looking after a source ---

    def rename(self, source_id: str, name: str) -> None:
        name = " ".join(name.split())
        if not 1 <= len(name) <= 80 or not name.isprintable():
            raise Problem("Enter a name with up to 80 characters.")
        with self._lock:
            now = self.client(source_id).definition
            check_unique(
                [replace(one, alias=name) if one.id == now.id else one for one in self.definitions()]
            )
            self._context.database.write("UPDATE booru_sources SET alias = ? WHERE id = ?", name, now.id)
            self._reload()

    def test(self, source_id: str, progress: Callable[[str], None]) -> str:
        """Ask the site for posts and open a picture, without anything from the cache."""
        definition = self.client(source_id).definition
        trial = SourceClient(definition, 0.0, self.outbound, partial(self._credentials, definition.id), environment=self._context.seat.is_owner)  # fmt: skip
        try:
            progress(N("Checking the list of posts…"))
            posts = trial.fetch_listing([], 0).posts
            if not posts:
                raise SourceError("The site answers, but shows no posts at the moment.")
            progress(N("Checking a picture…"))
            try:
                trial.open_file(posts[0]["url"])[0].close()
            except SourceError as exc:
                raise SourceError(t("The list of posts works, but a picture does not open. {why}", why=str(exc))) from exc  # fmt: skip
        finally:
            trial.close()
        return t("Everything works. The newest page has {count} posts, and its first file opens.", count=len(posts))  # fmt: skip

    def close(self) -> None:
        self.thumbs.close()
        with self._lock:
            for client in self.clients.values():
                client.close()


def _keyed(plain: SourceDefinition, host: str) -> SourceDefinition:
    return replace(plain, api="dapi", api_host=host, api_requires_key=True)
