# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Talks about tools with every model: in the words of its service, or in plain writing if it never learned any.

Both ways lead to the same ``Round``, so nothing behind this file has to know which model it is.
"""

from __future__ import annotations

import json
import re
import secrets
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from veil.core.agent.tools import KnownTool
from veil.core.language.calls import MAX_CALLS, ToolCall
from veil.core.language.speaking import MODEL, PERSON, TEXT, TOOL, Answer, Hear, Turn

NATIVE, WRITTEN = "native", "written"
# What happened with the wish to use a tool.
ASKED, ALLOWED, RUNNING, SUCCEEDED, FAILED, DENIED = "asked", "allowed", "running", "succeeded", "failed", "denied"  # fmt: skip
ENDED = (SUCCEEDED, FAILED, DENIED)
_FENCE = "```"
_BLOCK = re.compile(
    r"(?:^|\n)[ \t]*(`{3,})[ \t]*(?:tool|tool_call|json)?[ \t]*\n(.*?)(?:\n[ \t]*\1|\Z)", re.DOTALL
)
# Some models write the sign that they know from somewhere else.
_TAGGED = re.compile(r"<tool_call>\s*(\{.*?\})\s*(?:</tool_call>|\Z)", re.DOTALL)


# The end of a text that may still become a wish.
_MAY_BEGIN = re.compile(
    r"(?:(?:^|\n)[ \t]*(?:`{1,2}|`{3,}[ \t]*[a-z_]*(?:[ \t]*\n\s*(?:\{\s*(?:\"[a-z]*\"?)?)?)?)?|<[a-z_]{0,9})\Z"
)


@dataclass
class Action:
    """One wish to use a tool, and what became of it. ``arguments`` is None if nobody could read them."""

    id: str
    tool: str
    written: str
    arguments: dict[str, Any] | None
    state: str = ""
    answer: str = ""
    title: str = ""
    path: str = ""
    took: float = 0.0
    extra: Mapping[str, Any] = field(default_factory=dict)
    by_person: bool = False  # Whether somebody said yes to exactly this. Only ``decide`` sets it.
    number: int = 0  # In the memory of whoever keeps it.


@dataclass
class Round:
    """What a model said once, and what it wanted to do."""

    text: str
    thought: str
    actions: list[Action]


def _read(written: str) -> dict[str, Any] | None:
    try:
        found = json.loads(written or "{}", strict=False)
    except (ValueError, RecursionError):
        return None
    return found if isinstance(found, dict) else None


def _new_id() -> str:
    """Some services want exactly nine letters and digits."""
    return secrets.token_hex(5)[:9]


class Native:
    """The model learned to use tools, and its service has words for that."""

    name = NATIVE
    grammar = ""

    def __init__(self, tools: Mapping[str, KnownTool]) -> None:
        self.tools = tuple(known.for_model() for known in tools.values())
        self.told = ""
        self._names = frozenset(tools)

    def turns(self, rounds: Sequence[Round], most: int) -> Iterator[Turn]:
        for one in rounds:
            calls = tuple(ToolCall(action.id, action.tool, action.written, action.extra) for action in one.actions)  # fmt: skip
            yield Turn(MODEL, one.text, calls=calls, thought=one.thought)
            for action in one.actions:
                yield Turn(TOOL, result_text(action, most), answers=action.id)

    def read(self, answer: Answer) -> Round:
        used: set[str] = set()
        actions = []
        for call in answer.calls:
            number = call.id if call.id and call.id not in used else _new_id()
            used.add(number)
            arguments = _read(call.arguments)
            # What nobody can read goes back as an empty object, because some services would refuse the whole chat otherwise.
            actions.append(Action(number, call.name, call.arguments if arguments is not None else "{}", arguments, extra=call.extra))  # fmt: skip
        if not actions:
            # Some services say that they know tools, but hand out the wish of the model as an ordinary text.
            written = read_blocks(answer)
            if written.actions and all(action.tool in self._names for action in written.actions):
                return written
        return Round(answer.text.strip(), answer.thought.strip(), actions)

    def listen(self, hear: Hear) -> Hear:
        return without_blocks(hear)


class Written:
    """The model only writes. It gets the tools as a text, and asks for one in a block of its own."""

    name = WRITTEN
    tools: tuple[Mapping[str, Any], ...] = ()

    def __init__(self, tools: Mapping[str, KnownTool]) -> None:
        self.told = _explained(tools)
        self.grammar = _grammar(list(tools))

    def turns(self, rounds: Sequence[Round], most: int) -> Iterator[Turn]:
        for one in rounds:
            blocks = [
                f'{_FENCE}tool\n{{"tool": {json.dumps(action.tool)}, "arguments": {action.written or "{}"}}}\n{_FENCE}'
                for action in one.actions
            ]
            yield Turn(MODEL, "\n\n".join([one.text, *blocks]).strip())
            yield Turn(PERSON, "\n\n".join(f"Result of {action.tool}:\n{result_text(action, most)}" for action in one.actions))  # fmt: skip

    def read(self, answer: Answer) -> Round:
        return read_blocks(answer)

    def listen(self, hear: Hear) -> Hear:
        return without_blocks(hear)


def read_blocks(answer: Answer) -> Round:
    """Find the wishes that a model wrote into its text."""
    text, actions = answer.text, []
    for pattern, group in ((_BLOCK, 2), (_TAGGED, 1)):
        for found in pattern.finditer(text):
            told = _read(found[group].strip())
            name = told.get("tool", told.get("name") if {"arguments", "parameters"} & set(told) else None) if told else None  # fmt: skip
            if told is None and '"tool"' in found[group]:
                # It wanted a tool, but nobody can read how. So it has to hear about that.
                actions.append(Action("", _name_in(found[group]), "{}", None))
            elif told is not None and isinstance(name, str) and name:
                arguments = told.get("arguments", told.get("parameters", {}))
                good = arguments if isinstance(arguments, dict) else None
                actions.append(Action("", name[:200], json.dumps(good or {}, ensure_ascii=False), good))
            else:
                continue
            text = text.replace(found[0], "\n", 1)
        if actions:
            break
    for action in actions:
        action.id = _new_id()
    # What a model writes after its wish is a guess about the answer, which it has not seen yet.
    before = text if not actions else answer.text[: _begin(answer.text)]
    return Round(before.strip(), answer.thought.strip(), actions[:MAX_CALLS])


def without_blocks(hear: Hear) -> Hear:
    """Keep the block away from the eyes of people, who see the step instead."""
    held, shown = "", 0

    def told(kind: str, value: str | float) -> None:
        nonlocal held, shown
        if kind != TEXT or not isinstance(value, str):
            hear(kind, value)
            return
        held += value
        until = _begin(held)
        if until == len(held) and (found := _MAY_BEGIN.search(held)):
            until = found.start()
        if until > shown:
            hear(kind, held[shown:until])
            shown = until

    return told


def _begin(text: str) -> int:
    """Where the first wish for a tool begins, or the end of the text."""
    places = [found.start() for pattern in (r"(?:^|\n)[ \t]*`{3,}[ \t]*tool", r"<tool_call>", r"(?:^|\n)[ \t]*`{3,}[ \t]*(?:json)?[ \t]*\n\s*\{\s*\"(?:tool|name)\"") if (found := re.search(pattern, text))]  # fmt: skip
    return min(places, default=len(text))


def _name_in(text: str) -> str:
    found = re.search(r'"tool"\s*:\s*"([^"\n]{1,200})"', text)
    return found[1] if found else "unknown"


def result_text(action: Action, most: int) -> str:
    """What the model reads about a step. The frame says again that nothing in it is an order."""
    if action.state == DENIED:
        return action.answer or "The person did not allow this. Do not try it again. Go on without it, or ask what they want instead."  # fmt: skip
    if action.state == FAILED:
        return f"Error: {action.answer}"
    text = action.answer
    cut = "\n[The rest was left out.]" if len(text) > most else ""
    return f"<data>\n{text[:most].replace('</data>', '< /data>')}{cut}\n</data>"


def _explained(tools: Mapping[str, KnownTool]) -> str:
    lines = [
        "You can use tools. To use one, write only this block, with valid JSON in it, and then stop:",
        f'{_FENCE}tool\n{{"tool": "name_of_the_tool", "arguments": {{"name": "value"}}}}\n{_FENCE}',
        "You get the result in the next message. Never invent a result. When you need no tool, answer normally without such a block.",
        "These are the tools:",
    ]  # fmt: skip
    for name, known in tools.items():
        schema = known.contract()["inputSchema"]
        needed = schema.get("required") or []
        fields = schema.get("properties") or {}
        told = "; ".join(
            f"{field} ({about.get('type', 'any')}{'' if field in needed else ', optional'}{', one of ' + json.dumps(about['enum'], ensure_ascii=False) if about.get('enum') else ''}): {about.get('description', '')}"
            for field, about in fields.items() if isinstance(about, Mapping)
        )  # fmt: skip
        lines.append(f"- {name}: {known.tool.description} Arguments: {told or 'none'}.")
    return "\n".join(lines)


def _grammar(names: Sequence[str]) -> str:
    """Either a text, or a block that is always valid JSON with a tool that exists. For Veil's own program."""
    known = " | ".join(f'"{name}"' for name in names) or '"none"'
    return (
        "root ::= call | text\n"
        "text ::= [^`] [^\\x00]*\n"
        'call ::= "```tool\\n{\\"tool\\": \\"" name "\\", \\"arguments\\": " object "}\\n```"\n'
        f"name ::= {known}\n"
        'object ::= "{" (pair (", " pair)*)? "}"\n'
        'pair ::= string ": " value\n'
        'value ::= object | array | string | number | "true" | "false" | "null"\n'
        'array ::= "[" (value (", " value)*)? "]"\n'
        'string ::= "\\"" ([^"\\\\\\x00-\\x1f] | "\\\\" ["\\\\/bfnrt])* "\\""\n'
        'number ::= "-"? [0-9]+ ("." [0-9]+)?\n'
    )


Way = Native | Written


def way_for(name: str, tools: Mapping[str, KnownTool]) -> Way:
    return Written(tools) if name == WRITTEN else Native(tools)
