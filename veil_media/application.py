# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Everything one running Veil needs, in one object instead of global variables."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from veil_media.batch_download import BatchManager
from veil_media.config import ConfigStore
from veil_media.discovery import discover_booru_source
from veil_media.search import SearchState
from veil_media.security.auth import LoginLimiter, OwnerPassword, SessionStore, SetupCode
from veil_media.security.outbound import OutboundClient
from veil_media.source import SourceRegistry
from veil_media.source_jobs import SourceAddJobs


class Application:
    def __init__(
        self,
        config: ConfigStore,
        owner: OwnerPassword,
        scratch: Path,
        *,
        outbound: OutboundClient | None = None,
        announce: Callable[[str], None] = print,
        min_interval: float = 0.65,
    ) -> None:
        self.config = config
        self.owner = owner
        self.outbound = outbound or OutboundClient()
        self.registry = SourceRegistry(min_interval=min_interval, outbound=self.outbound)
        self.registry.reload_from_config(config.path)
        self.limiter = LoginLimiter()
        self.setup_code = SetupCode(announce)
        self.sessions = SessionStore(lambda: SearchState(self.registry.clients, config.local_root))
        self.source_jobs = SourceAddJobs(config, self.registry, self._discover)
        self.batches = BatchManager(self.registry.clients, scratch)

    def _discover(self, raw: str, progress: Callable[[str], None]) -> dict[str, Any]:
        return discover_booru_source(self.outbound, raw, progress)

    def remove_source(self, source_id: str) -> None:
        def remove(raw: dict[str, Any]) -> dict[str, Any]:
            key = next((key for key in raw if key.strip().lower() == source_id), None)
            if key is None or source_id == "local":
                raise ValueError("Source does not exist")
            return {name: value for name, value in raw.items() if name != key}

        self.config.update(remove, lambda: self.registry.reload_from_config(self.config.path))
        for session in self.sessions.all():
            if session.data.remote_source == source_id:
                session.data.reset("")

    def close(self) -> None:
        self.batches.close()
        self.registry.close()
