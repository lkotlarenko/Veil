# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What an agent did for an answer, and what a person allowed it. All of it is written down after every step."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from veil.core.agent.adapter import (
    ALLOWED,
    ASKED,
    DENIED,
    ENDED,
    FAILED,
    NATIVE,
    RUNNING,
    WRITTEN,
    Action,
    Round,
)
from veil.core.agent.graph import MOST_STEPS, Journey
from veil.core.agent.tools import KnownTool
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.i18n import t

MAX_SHOWN = 4000  # Characters of an answer that a page gets at once.
MAX_KEPT = 200_000
MAX_SOURCES = 200
MAX_SITES = 200
_SWITCHES = ("on", "ask_reads")


def checked_agent(given: object) -> dict[str, Any]:
    """What somebody chose for an agent: whether it is on, its ``tools``, how many ``steps``, whether it always asks,
    and the ``way`` to talk about tools if Veil should not find out by itself.

    ``tools`` says yes or no to a source of tools. What is not in it is as usual."""
    if not isinstance(given, dict) or set(given) - {*_SWITCHES, "tools", "steps", "way"}:
        raise Problem("Veil could not read this choice.")
    found: dict[str, Any] = {}
    for name in _SWITCHES:
        if name in given:
            if type(given[name]) is not bool:
                raise Problem("Veil could not read this choice.")
            found[name] = given[name]
    if given.get("steps") is not None:
        if type(given["steps"]) is not int or not 1 <= given["steps"] <= MOST_STEPS:
            raise Problem("Choose between 1 and 50 steps.")
        found["steps"] = given["steps"]
    if given.get("way") is not None:
        if given["way"] not in {NATIVE, WRITTEN}:
            raise Problem("Veil could not read this choice.")
        found["way"] = given["way"]
    tools = given.get("tools", {})
    if not isinstance(tools, dict) or len(tools) > MAX_SOURCES or any(type(on) is not bool or not 0 < len(name) <= 100 for name, on in tools.items()):  # fmt: skip
        raise Problem("Veil could not read this choice.")
    if tools:
        found["tools"] = tools
    return found


def agent_of(kept: str) -> dict[str, Any]:
    return dict(json.loads(kept))


class Steps:
    """All methods may be called by any thread."""

    def __init__(self, database: Database) -> None:
        self._database = database

    # --- For the page ---

    def shown(self, chat: int) -> dict[int, list[dict[str, Any]]]:
        """The steps of all answers in a chat."""
        found: dict[int, list[dict[str, Any]]] = {}
        for row in self._database.read(
            "SELECT s.* FROM chat_steps s JOIN chat_messages m ON m.id = s.message WHERE m.chat = ? ORDER BY s.message, s.round, s.place", chat
        ):  # fmt: skip
            found.setdefault(row["message"], []).append(public(row))
        return found

    def of(self, message: int) -> list[dict[str, Any]]:
        return [public(row) for row in self._rows(message)]

    def _rows(self, message: int) -> list[Any]:
        return list(self._database.read("SELECT * FROM chat_steps WHERE message = ? ORDER BY round, place", message))  # fmt: skip

    def whole_answer(self, step: object) -> str:
        rows = self._database.read("SELECT answer FROM chat_steps WHERE id = ?", step) if type(step) is int and 0 < step < 2**53 else []  # fmt: skip
        if not rows:
            raise Problem("This step is not there any more.", status=404)
        return str(rows[0]["answer"])

    # --- For the agent ---

    def journey(self, message: int, way: str) -> Journey:
        """Everything that happened so far for an answer."""
        rounds: list[Round] = []
        last = -1
        for row in self._rows(message):
            if row["round"] != last:
                last = row["round"]
                rounds.append(Round(row["text"], row["thought"], []))
            given = json.loads(row["given"])
            rounds[-1].actions.append(Action(
                row["call"], row["tool"], row["given"], given if row["readable"] else None, row["state"], row["answer"], row["title"], row["path"],
                row["took"], json.loads(row["extra"]), by_person=bool(row["by_person"]), number=row["id"],
            ))  # fmt: skip
        return Journey(rounds, way)

    def finished(self, message: int) -> list[Round]:
        """What was done for an earlier answer. What only its own model understands is left out."""
        rounds = self.journey(message, NATIVE).rounds
        for one in rounds:
            one.thought = ""
            for action in one.actions:
                action.extra = {}
        return [one for one in rounds if all(action.state in ENDED for action in one.actions)]

    def add(self, message: int, journey: Journey, tools: Mapping[str, KnownTool]) -> None:
        """Write down the newest round, and what a person should know about its tools."""
        one, number = journey.rounds[-1], len(journey.rounds) - 1
        with self._database.transaction():
            for place, action in enumerate(one.actions):
                action.number = int(self._database.read(
                    "INSERT INTO chat_steps (message, round, place, call, tool, about, given, readable, state, text, thought, extra) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING id",
                    message, number, place, action.id, action.tool[:200], json.dumps(about(tools.get(action.tool))), action.written, int(action.arguments is not None), action.state,
                    "" if place else one.text, "" if place else one.thought, json.dumps(dict(action.extra)),
                )[0]["id"])  # fmt: skip

    def write(self, action: Action) -> None:
        self._database.write(
            "UPDATE chat_steps SET given = ?, readable = ?, state = ?, by_person = ?, answer = ?, title = ?, path = ?, took = ? WHERE id = ?",
            action.written, int(action.arguments is not None), action.state, int(action.by_person), action.answer[:MAX_KEPT], action.title, action.path,
            round(action.took, 2), action.number,
        )  # fmt: skip

    def end_all(self, message: int) -> None:
        """Nobody waits for these any more."""
        self._database.write(
            "UPDATE chat_steps SET state = ?, by_person = 0 WHERE message = ? AND state IN (?, ?, '')", DENIED, message, ASKED, ALLOWED,
        )  # fmt: skip
        self._database.write("UPDATE chat_steps SET state = ? WHERE message = ? AND state = ?", FAILED, message, RUNNING)  # fmt: skip

    # --- What is remembered ---

    def sites(self, chat: int) -> frozenset[str]:
        return frozenset(row["site"] for row in self._database.read("SELECT site FROM chat_sites WHERE chat = ?", chat))  # fmt: skip

    def allow_site(self, chat: int, site: str) -> None:
        if site and len(self.sites(chat)) < MAX_SITES:
            self._database.write("INSERT OR IGNORE INTO chat_sites VALUES (?, ?)", chat, site[:255])

    def forget_sites(self, chat: int) -> None:
        self._database.write("DELETE FROM chat_sites WHERE chat = ?", chat)

    def way(self, model: str) -> str:
        """How to talk with a model about tools, if somebody found out already."""
        rows = self._database.read("SELECT way FROM chat_ways WHERE model = ?", model)
        return WRITTEN if rows and rows[0]["way"] == WRITTEN else NATIVE if rows else ""

    def set_way(self, model: str, way: str) -> None:
        self._database.write("INSERT OR REPLACE INTO chat_ways VALUES (?, ?)", model, way)


def about(known: KnownTool | None) -> dict[str, Any]:
    """What a person should know about a tool. It stays with the step, also when the tool is gone."""
    if known is None:
        return {}
    schema = known.contract()["inputSchema"]
    return {
        "title": known.tool.title, "source": known.source.name, "icon": known.source.icon, "changes": not known.tool.only_reads, "site": known.tool.site,
        "private": known.source.private, "fields": {"properties": schema.get("properties") or {}, "required": schema.get("required") or []},
    }  # fmt: skip


def public(row: Any) -> dict[str, Any]:
    """A step for the page. ``given`` is what the tool gets, which somebody may change before they agree."""
    known = json.loads(row["about"])
    if known:
        known |= {"title": t(known["title"]), "source": t(known["source"])}
    if row["state"] != ASKED:
        known.pop("fields", None)  # Only needed to change something.
    return {
        "about": known,
        "id": row["id"], "round": row["round"], "tool": row["tool"], "given": json.loads(row["given"]), "readable": bool(row["readable"]), "state": row["state"] or "allowed",
        "answer": row["answer"][:MAX_SHOWN], "cut": len(row["answer"]) > MAX_SHOWN, "title": row["title"], "path": row["path"], "took": row["took"],
        "text": row["text"], "thought": row["thought"],
    }  # fmt: skip
