# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Lets the model of a chat work with tools. What it may do is read from the database, never from what somebody sends along."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from datetime import datetime
from typing import Any

from veil.addons.chat.steps import Steps
from veil.addons.chat.store import WAITING, ChatStore
from veil.core.agent.adapter import ASKED, NATIVE, WRITTEN, Action, Way
from veil.core.agent.graph import USUAL_STEPS, Graph, Journey, Rules, decide, site_of
from veil.core.agent.graph import WAITING as NEEDS_ANSWER
from veil.core.agent.tools import KnownTool, ToolBox, ToolSource
from veil.core.errors import Problem
from veil.core.i18n import t
from veil.core.job import Job
from veil.core.language.center import CLOUD, Language
from veil.core.language.speaking import Answer, Hear, Turn

Ask = Callable[[Sequence[Turn], Way, Hear], Answer]


def is_on(source: ToolSource, chosen: Mapping[str, Any]) -> bool:
    """What is about health or money, or reaches somebody else, is off until somebody switches it on."""
    return bool(chosen.get("tools", {}).get(source.id, not (source.private or source.off)))


class _Kept:
    """Writes the journey of one answer down, and tells the page."""

    def __init__(self, steps: Steps, message: int, model: str, tools: Mapping[str, KnownTool], tell: Callable[[], None]) -> None:  # fmt: skip
        self._steps, self._message, self._model, self._tools, self._tell = steps, message, model, tools, tell

    def round(self, journey: Journey) -> None:
        self._steps.add(self._message, journey, self._tools)
        self._tell()

    def action(self, action: Action) -> None:
        self._steps.write(action)
        self._tell()

    def way(self, name: str) -> None:
        self._steps.set_way(self._model, name)


class Agent:
    def __init__(
        self, chats: ChatStore, tools: Callable[[], ToolBox], language: Callable[[], Language]
    ) -> None:
        self._chats = chats
        self._steps = chats.steps
        self._tools = tools
        self._language = language

    # --- For the page ---

    def sources(self) -> list[dict[str, Any]]:
        """Who offers tools. Those of a server are only asked for when somebody wants to see them."""
        return [
            {"id": source.id, "name": t(source.name), "icon": source.icon, "private": source.private, "on": is_on(source, {}), "note": t(source.note) if source.note else "",
             "outside": _outside(source), "tools": [] if _outside(source) else self.tools_of(source.id)}
            for source in self._tools().sources()
        ]  # fmt: skip

    def tools_of(self, source: str) -> list[dict[str, Any]]:
        """The tools of one source. If it is a server, this asks it."""
        return [{"name": name, "title": t(known.tool.title), "changes": not known.tool.only_reads} for name, known in self._tools().chosen([source]).items()]  # fmt: skip

    # --- Working ---

    def _rules(self, chat: Mapping[str, Any]) -> Rules:
        chosen = chat["agent"]
        ids = [source.id for source in self._tools().sources() if is_on(source, chosen)]
        # What a tool reads goes to the model. So a cloud only gets it without a question if somebody wants that.
        alone = not chosen.get("ask_reads", self._language().where(chat["model"]).where == CLOUD)
        return Rules(self._tools().chosen(ids), chosen.get("steps", USUAL_STEPS), alone, self._steps.sites(chat["id"]))  # fmt: skip

    def _way(self, model: str, chosen: Mapping[str, Any]) -> str:
        return (
            chosen.get("way")
            or self._steps.way(model)
            or (NATIVE if self._language().knows_tools(model) else WRITTEN)
        )

    def run(self, job: Job, chat: Mapping[str, Any], message: int, ask: Ask, hear: Hear, tell: Callable[[], None]) -> tuple[bool, Answer | None, str]:  # fmt: skip
        """Work until there is an answer, or a question for the person. Return whether it waits, and how the model was asked."""
        journey = self._steps.journey(message, self._way(chat["model"], chat["agent"]))
        rules = self._rules(chat)
        graph = Graph(journey, rules, _Kept(self._steps, message, chat["model"], rules.tools, tell), ask, hear, f"{datetime.now():%A, %Y-%m-%d, %H:%M}")  # fmt: skip
        end, answer = graph.run(job)
        return end == NEEDS_ANSWER, answer, journey.way

    # --- Deciding ---

    def decide(self, message_id: object, given: object) -> tuple[int, bool]:
        """A person answers what an agent asked. Return the chat, and whether the work can go on.

        ``given`` has one entry for each step: its ``id``, ``yes``, changed arguments in ``given`` if there are some, and ``site``
        to allow a whole website in this chat. Only what really waits can be decided, and only once."""
        row = self._chats.message(message_id)
        if row["state"] != WAITING:
            raise Problem("This was decided already.", status=409, code="decided")
        if not isinstance(given, list) or not given or any(not isinstance(one, dict) or type(one.get("yes")) is not bool for one in given):  # fmt: skip
            raise Problem("Veil could not read this choice.")
        chat = self._chats.get(row["chat"])
        journey, rules = self._steps.journey(row["id"], NATIVE), self._rules(chat)
        waiting = {action.number: action for action in journey.open if action.state == ASKED}
        if {type(one.get("id")) for one in given} != {int} or len({one["id"] for one in given}) != len(given) or any(one["id"] not in waiting for one in given):  # fmt: skip
            raise Problem("This was decided already.", status=409, code="decided")
        for one in given:  # All of them are checked before the first one counts.
            decide(waiting[one["id"]], rules, one["yes"], one.get("given"))
        for one in given:
            action = waiting[one["id"]]
            self._steps.write(action)
            known = rules.tools.get(action.tool)
            if one["yes"] and one.get("site") is True and known and known.tool.site and known.tool.only_reads and action.arguments:  # fmt: skip
                self._steps.allow_site(chat["id"], site_of(action.arguments.get(known.tool.site)))
        return chat["id"], not any(action.state == ASKED for action in waiting.values())


def _outside(source: ToolSource) -> bool:
    return source.id.startswith("~mcp:")


def needs_tools(problem: Problem) -> str:
    """A better sentence if a model cannot work like this at all."""
    return t("This model cannot work as an agent. Choose another one, or switch the agent off.") if problem.code == "no_tools" else str(problem)  # fmt: skip
