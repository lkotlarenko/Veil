# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What a tool is, and what Veil gives it. See "How to add a tool" in ARCHITECTURE.md."""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, ClassVar, Literal

from veil.core.database import Database, Migration
from veil.core.jobs import Job, JobEngine, JobHandler
from veil.core.process import ProcessResult, find_binary, run
from veil.core.settings import Setting, Settings
from veil.security.outbound import OutboundClient
from veil.security.secrets import SecretStore

_ID = re.compile(r"[a-z][a-z0-9-]{1,30}")
_ROUTE = re.compile(r"[a-z0-9-]+(/[a-z0-9-]+)*(/\{[a-z]+\})?")
MAX_BODY = 64 * 1024
MAX_LIST_BODY = 4 * 1024 * 1024  # 1000 saved items with their tags.


class ContractError(TypeError):
    """A tool does not follow the contract. This is a programming mistake."""


@dataclass(frozen=True)
class FileReply:
    """A file of this computer. The path must already be checked."""

    path: Path
    media_type: str
    download_name: str = ""


@dataclass(frozen=True)
class StreamReply:
    """Data that is passed on while it arrives."""

    status: int
    media_type: str
    read: Callable[[int], bytes]
    close: Callable[[], None]
    abort: Callable[[], None]  # Called by another thread when the browser has gone.
    length: int | None = None
    content_range: str = ""
    ranges: bool = False
    download_name: str = ""


Reply = dict[str, Any] | FileReply | StreamReply


@dataclass(frozen=True)
class Call:
    """A checked request from a logged-in browser.

    ``data`` is the JSON body of a POST or the query of a GET. ``state`` is what
    the tool remembers for this browser until it logs out.
    """

    data: dict[str, Any]
    params: dict[str, str] = field(default_factory=dict)
    byte_range: str = ""
    state: Any = None

    def text(self, name: str, limit: int = 500) -> str:
        value = self.data.get(name, "")
        return value[:limit] if isinstance(value, str) else ""

    def number(self, name: str, default: int) -> int:
        try:
            return max(-1, min(int(self.data.get(name, default)), 10**9))
        except (TypeError, ValueError):
            return default


@dataclass(frozen=True)
class Route:
    """An address below ``/api/tools/<tool id>/``. The last part may be ``{name}``.

    Handlers run in a thread, so they may wait for files and networks.
    """

    method: Literal["GET", "POST"]
    path: str
    handler: Callable[[Call], Reply]
    max_body: int = MAX_BODY


@dataclass(frozen=True)
class Capabilities:
    """Everything a tool may touch. Whatever is missing here is refused.

    ``folders`` names settings of kind "folder". ``network`` allows public
    addresses through ``context.outbound``. ``binaries`` are program names.
    """

    folders: tuple[str, ...] = ()
    network: bool = False
    binaries: tuple[str, ...] = ()


class ToolContext:
    """The services of one tool. It only offers what the tool declared."""

    def __init__(self, tool: type[Tool], database: Database, secrets: SecretStore, jobs: JobEngine,
                 outbound: OutboundClient) -> None:  # fmt: skip
        self._tool = tool
        self._jobs = jobs
        self._outbound = outbound
        self._secrets = secrets
        self.database = database
        self.settings = Settings(database, secrets, tool.id, tool.settings_schema)

    @property
    def outbound(self) -> OutboundClient:
        if not self._tool.capabilities.network:
            raise ContractError(f"{self._tool.id} did not declare network access.")
        return self._outbound

    def folder(self, name: str) -> Path | None:
        """Return the folder the user chose, if it can be used now."""
        if name not in self._tool.capabilities.folders:
            raise ContractError(f"{self._tool.id} did not declare the folder {name}.")
        value = self.settings.get(name)
        try:
            folder = Path(value) if value else None
            return (
                folder.resolve(strict=True) if folder and folder.is_absolute() and folder.is_dir() else None
            )
        except (OSError, RuntimeError):
            return None

    def find_binary(self, name: str) -> Path | None:
        if name not in self._tool.capabilities.binaries:
            raise ContractError(f"{self._tool.id} did not declare the program {name}.")
        return find_binary(name)

    def run(self, job: Job, binary: Path, options: Sequence[str], values: Sequence[str] = (), *,
            timeout: float) -> ProcessResult:  # fmt: skip
        """Run a declared program inside the job's folder. Cancelling the job ends it."""
        if binary.stem not in self._tool.capabilities.binaries:
            raise ContractError(f"{self._tool.id} did not declare the program {binary.stem}.")
        withdraw: list[Callable[[], None]] = []
        try:
            result = run(
                binary, options, values, timeout=timeout, folder=job.folder,
                on_start=lambda process: withdraw.append(job.on_stop(process.stop)),
            )  # fmt: skip
        finally:
            for action in withdraw:
                action()
        job.check()
        return result

    def submit(self, kind: str, params: dict[str, Any], *, title: str, total: int = 0) -> Job:
        return self._jobs.submit(self._tool.id, kind, params, title=title, total=total)

    def get_secret(self, name: str) -> str:
        return self._secrets.get(f"tool/{self._tool.id}/{name}") or ""

    def has_secret(self, name: str) -> bool:
        return self._secrets.has(f"tool/{self._tool.id}/{name}")

    def set_secret(self, name: str, value: str) -> None:
        self._secrets.set(f"tool/{self._tool.id}/{name}", value)


class Tool:
    """Base class of all tools. ``icon`` is the name of a Lucide icon."""

    id: ClassVar[str]
    name: ClassVar[str]
    icon: ClassVar[str]
    settings_schema: ClassVar[tuple[Setting, ...]] = ()
    capabilities: ClassVar[Capabilities] = Capabilities()
    migrations: ClassVar[tuple[Migration, ...]] = ()

    def __init__(self, context: ToolContext) -> None:
        self.context = context

    @property
    def routes(self) -> Sequence[Route]:
        return ()

    @property
    def job_handlers(self) -> Mapping[str, JobHandler]:
        return {}

    def new_state(self) -> Any:
        """Return an empty memory for one browser."""
        return None

    def close(self) -> None:
        """Stop everything. Called once when Veil ends."""

    @classmethod
    def check(cls) -> None:
        """Refuse a tool that does not follow the contract."""
        for name in ("id", "name", "icon"):
            if not isinstance(getattr(cls, name, None), str) or not getattr(cls, name):
                raise ContractError(f"{cls.__name__} has no {name}.")
        if not _ID.fullmatch(cls.id):
            raise ContractError(f"{cls.id!r} is not a valid tool id.")
        settings = {setting.name: setting.kind for setting in cls.settings_schema}
        if len(settings) != len(cls.settings_schema):
            raise ContractError(f"{cls.id} has two settings with the same name.")
        if any(settings.get(name) != "folder" for name in cls.capabilities.folders):
            raise ContractError(f"{cls.id} declares a folder without a folder setting.")


class ToolRegistry:
    """All tools of this Veil. Nothing else in the core or web layer knows them."""

    def __init__(self, tools: Sequence[type[Tool]], database: Database, secrets: SecretStore, jobs: JobEngine,
                 outbound: OutboundClient) -> None:  # fmt: skip
        self.tools: dict[str, Tool] = {}
        for tool in tools:
            context = ToolContext(tool, database, secrets, jobs, outbound)
            self.tools[tool.id] = instance = tool(context)
            seen = set()
            for route in instance.routes:
                if not _ROUTE.fullmatch(route.path) or (route.method, route.path) in seen:
                    raise ContractError(f"{tool.id} has an invalid route: {route.path}")
                seen.add((route.method, route.path))
            jobs.register(tool.id, instance.job_handlers)

    @staticmethod
    def migrations(tools: Sequence[type[Tool]]) -> dict[str, Sequence[Migration]]:
        """Check all tools and return their database changes."""
        for tool in tools:
            tool.check()
        if len({tool.id for tool in tools}) != len(tools):
            raise ContractError("Two tools have the same id.")
        return {f"tool/{tool.id}": tool.migrations for tool in tools}

    def new_state(self) -> dict[str, Any]:
        return {tool.id: tool.new_state() for tool in self.tools.values()}

    def public(self) -> list[dict[str, Any]]:
        return [
            {
                "id": tool.id, "name": tool.name, "icon": tool.icon,
                "settings": [setting.public() for setting in tool.settings_schema],
                "values": tool.context.settings.public(),
            }
            for tool in self.tools.values()
        ]  # fmt: skip

    def close(self) -> None:
        for tool in self.tools.values():
            tool.close()
