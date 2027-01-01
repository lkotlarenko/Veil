# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tools of the servers that the owner set up. Somebody has to agree each time before one of them is used."""

from __future__ import annotations

import logging
import re
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from functools import partial
from typing import TYPE_CHECKING, Any, TypeVar

from veil.core.agent.tools import AgentTool, ToolAnswer, ToolSource
from veil.core.errors import Problem
from veil.core.i18n import N
from veil.core.job import Job
from veil.core.services.registry import Services

if TYPE_CHECKING:
    from veil.core.services.mcp import ServerTool

T = TypeVar("T")
log = logging.getLogger("veil")
FRESH = 600.0  # Seconds for which a list of tools is not asked for again.


def unless_stopped(job: Job, work: Callable[[], T]) -> T:
    """Wait for something from a network, but not any longer once somebody stops the job."""
    found: list[T] = []
    wrong: list[BaseException] = []
    ready = threading.Event()

    def do() -> None:
        try:
            found.append(work())
        except BaseException as exc:  # Whoever waits gets it.
            wrong.append(exc)
        ready.set()

    withdraw = job.on_stop(ready.set)
    try:
        threading.Thread(target=do, name="tool", daemon=True).start()
        ready.wait()
    finally:
        withdraw()
    job.check()
    if wrong:
        raise wrong[0]
    return found[0]


@dataclass
class _Known:
    at: float
    tools: dict[str, tuple[AgentTool, ServerTool]] = field(default_factory=dict)


class ServerTools:
    """There is nobody to ask for anybody but the owner, because services belong to the owner."""

    def __init__(self, services: Services) -> None:
        self._services = services
        self._known: dict[str, _Known] = {}

    def sources(self) -> list[ToolSource]:
        return [
            ToolSource(
                f"~mcp:{service_id}", name, "plug", (), partial(self._use, service_id), off=True,
                note=N("A server of yours. You are asked each time before a tool is used, and what it gets goes to that server."),
                prefix=f"mcp_{_plain(name)[:16] or 'server'}", look=partial(self._tools, service_id),
            )
            for service_id, name in self._services.tool_servers()
        ]  # fmt: skip

    def _look(self, service_id: str) -> _Known:
        known = self._known.get(service_id)
        if known is None or time.monotonic() - known.at > FRESH:
            found: dict[str, tuple[AgentTool, ServerTool]] = {}
            for tool in self._services.tool_server(service_id).tools():
                plain = _plain(tool.name) or "tool"
                name, number = plain, 2
                while name in found:
                    name, number = f"{plain}_{number}", number + 1
                found[name] = AgentTool(name, tool.title, tool.description or tool.title, tool.schema, always_ask=True), tool  # fmt: skip
            known = self._known[service_id] = _Known(time.monotonic(), found)
        return known

    def _tools(self, service_id: str) -> Sequence[AgentTool]:
        try:
            return [tool for tool, _ in self._look(service_id).tools.values()]
        except Problem as problem:
            # One server that is away does not stop the whole work.
            log.warning("A server with tools did not answer: %s", type(problem).__name__)
            return ()

    def _use(self, service_id: str, job: Job, name: str, given: Mapping[str, Any]) -> ToolAnswer:
        known = self._look(service_id).tools.get(name)
        if known is None:
            raise Problem("This server does not have this tool any more.")
        server = self._services.tool_server(service_id)
        return ToolAnswer(unless_stopped(job, lambda: server.use(known[1], given, job.on_stop)))


def _plain(name: str) -> str:
    """A name that every service for language models accepts."""
    return re.sub(r"[^a-z0-9]+", "_", re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name).lower()).strip("_")[:36]
