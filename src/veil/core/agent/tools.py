# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What a model can do in Veil. Addons offer tools without knowing who uses them, and whoever uses them knows no addon.

A tool is described like one of the Model Context Protocol, so that tools from elsewhere fit in, too. What matters most is
``changes``: such a tool never runs before the person has seen with what, and agreed.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from veil.core.agent.schema import errors
from veil.core.errors import Problem
from veil.core.glances import one_line, shorten
from veil.core.i18n import t
from veil.core.job import Job

log = logging.getLogger("veil")

MAX_ANSWER = 20_000  # Characters that a model gets to read from one tool.
MAX_TOOLS = 40  # Of one addon.
_NAME = re.compile(r"[a-z][a-z0-9_]{0,39}")
_PLACE = re.compile(r"[\w~-][\w~.%-]*(/[\w~%-][\w~.%-]*)*", re.ASCII)


class ToolError(ValueError):
    """An addon describes a tool in a wrong way. This is a programming mistake."""


@dataclass(frozen=True)
class AgentTool:
    """One thing that a model can do. ``title`` is for people, and ``description`` for the model, in English.

    ``changes`` means that it makes, changes or deletes something. ``site`` names the argument with the address of a page, if
    the tool reaches the internet. With ``always_ask``, nobody can allow it once and for all.
    """

    name: str
    title: str
    description: str
    schema: Mapping[str, Any] = field(default_factory=dict)
    changes: bool = False
    deletes: bool = False
    site: str = ""
    always_ask: bool = False

    def check(self) -> None:
        if not _NAME.fullmatch(self.name) or not self.title or not self.description:
            raise ToolError(f"The tool {self.name!r} is not complete.")
        if self.schema and self.schema.get("type") != "object":
            raise ToolError(f"The arguments of {self.name} have to be an object.")

    @property
    def only_reads(self) -> bool:
        return not (self.changes or self.deletes or self.always_ask)


@dataclass(frozen=True)
class ToolAnswer:
    """What a tool found or did. ``path`` is the place in the addon that shows it."""

    text: str
    title: str = ""
    path: str = ""


class ToolMaker(Protocol):
    def use_tool(self, name: str, arguments: Mapping[str, Any]) -> ToolAnswer: ...


@dataclass(frozen=True)
class ToolSource:
    """Somebody who offers tools. ``private`` ones are about health or money, so they are off until somebody wants them."""

    id: str
    name: str
    icon: str
    tools: tuple[AgentTool, ...]
    use: Callable[[Job, str, Mapping[str, Any]], ToolAnswer]
    private: bool = False
    off: bool = False  # Whether somebody has to switch it on first, for another reason.
    note: str = ""
    prefix: str = ""  # How the names of its tools begin, if not with its id.
    look: Callable[[], Sequence[AgentTool]] | None = (
        None  # If its tools are only known after asking somebody.
    )

    def all(self) -> Sequence[AgentTool]:
        tools = self.look() if self.look else self.tools
        check_tools(tools)
        return tools


@dataclass(frozen=True)
class KnownTool:
    """A tool together with who offers it. The model knows it by ``name``, such as ``notes_create``."""

    name: str
    tool: AgentTool
    source: ToolSource

    def contract(self) -> dict[str, Any]:
        """The same words as in the Model Context Protocol."""
        about = self.tool
        return {
            "name": self.name, "title": about.title, "description": about.description, "inputSchema": dict(about.schema) or {"type": "object", "properties": {}},
            "annotations": {"readOnlyHint": about.only_reads, "destructiveHint": about.deletes, "openWorldHint": bool(about.site)},
        }  # fmt: skip

    def for_model(self) -> dict[str, Any]:
        """The same in the words of the services for language models."""
        told = self.contract()
        return {"type": "function", "function": {"name": self.name, "description": told["description"], "parameters": told["inputSchema"]}}  # fmt: skip


class ToolBox:
    """Knows who offers tools. There is one for each person, so a tool never reaches the things of somebody else."""

    def __init__(self) -> None:
        self._sources: dict[str, ToolSource] = {}
        self.own: Callable[[], Sequence[ToolSource]] = lambda: ()  # Those of Veil itself.

    def take(self, source: ToolSource) -> None:
        self._sources[source.id] = source

    def arrange(self, ids: Sequence[str]) -> None:
        """Keep only these addons, in this order."""
        self._sources = {name: self._sources[name] for name in ids if name in self._sources}

    def sources(self) -> list[ToolSource]:
        return [*self.own(), *self._sources.values()]

    def chosen(self, ids: Sequence[str]) -> dict[str, KnownTool]:
        """The tools of these sources. Those of Veil itself come first, and nobody can take their names."""
        found: dict[str, KnownTool] = {}
        for source in self.sources():
            for tool in source.all() if source.id in ids else ():
                name = f"{source.prefix or source.id.replace('-', '_')}_{tool.name}"
                found.setdefault(name, KnownTool(name, tool, source))
        return found

    @staticmethod
    def use(job: Job, known: KnownTool, arguments: Mapping[str, Any]) -> ToolAnswer:
        """Run a tool. Whatever goes wrong in it is a sentence for the model, and never ends the work."""
        if wrong := errors(known.tool.schema, arguments):
            raise Problem(f"The arguments are wrong: {'; '.join(wrong)}.")
        try:
            answer = known.source.use(job, known.tool.name, arguments)
        except Problem:
            raise
        except Exception as exc:
            job.check()
            # The text of the error could contain something private.
            log.warning("The tool %s failed: %s", known.name, type(exc).__name__)
            raise Problem(t("Something went wrong. Please try again.")) from exc
        path = f"{known.source.id}/{answer.path}" if answer.path and _PLACE.fullmatch(answer.path) else ""
        return ToolAnswer(answer.text[:MAX_ANSWER], shorten(one_line(answer.title), 120), path)


def check_tools(tools: Sequence[AgentTool]) -> None:
    if len(tools) > MAX_TOOLS or len({tool.name for tool in tools}) != len(tools):
        raise ToolError("There are too many tools, or two with the same name.")
    for tool in tools:
        tool.check()
