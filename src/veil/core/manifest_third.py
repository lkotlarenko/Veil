# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What came with the third version of the rules for addons: tools for language models, and finding files behind links."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any, NoReturn

from veil.core.capabilities import GuestTool

MAX_TOOLS, MAX_INPUTS, MAX_SITES = 20, 12, 20
# A permission and the field with the same name belong together.
FIELDS = {"tools"}
# Those that Veil's own addons also have, under the same names. They only need the third version in addons by other people.
SAME = {"language_models", "agent_tools", "calendar_feeds", "other_measures", "captions", "folders"}
PERMISSIONS = FIELDS | SAME | {"resolve_links", "speech", "read_text", "voice_input", "own_times"}
TYPES = ("string", "integer", "number", "boolean")
_NAME = re.compile(r"[a-z][a-z0-9_]{0,39}")

Wrong = Callable[[str, str], NoReturn]


def _line(value: object, most: int) -> str:
    return value.strip() if isinstance(value, str) and len(value) <= most and value.isprintable() else ""


def _input(name: object, about: object, wrong: Wrong) -> dict[str, Any]:
    if not isinstance(name, str) or not _NAME.fullmatch(name):
        wrong("tools", "the name of an input consists of small letters, digits and _.")
    if not isinstance(about, dict) or set(about) - {"type", "text", "choices", "optional"}:
        wrong("tools", "an input has a type, a text, and perhaps choices and optional.")
    if about.get("type") not in TYPES:
        wrong("tools", f"the type of an input is one of: {', '.join(TYPES)}.")
    if not (text := _line(about.get("text"), 200)):
        wrong("tools", "every input needs a text with up to 200 characters that explains it.")
    if not isinstance(about.get("optional", False), bool):
        wrong("tools", "optional is true or false.")
    found: dict[str, Any] = {"type": about["type"], "description": text}
    if "choices" in about:
        choices = about["choices"]
        if about["type"] != "string" or not isinstance(choices, list) or not 0 < len(choices) <= 30 or not all(_line(one, 100) for one in choices):  # fmt: skip
            wrong("tools", "choices are a list with up to 30 texts, for an input of the type string.")
        found["enum"] = choices
    elif about["type"] == "string":
        found["maxLength"] = 20_000
    return found


def parse_tools(data: object, wrong: Wrong) -> tuple[GuestTool, ...]:
    if not isinstance(data, list) or not 0 < len(data) <= MAX_TOOLS:
        wrong("tools", f"use a list with up to {MAX_TOOLS} tools.")
    found = []
    for item in data:
        if not isinstance(item, dict) or set(item) - {"name", "title", "description", "inputs", "changes"}:
            wrong("tools", "a tool has a name, a title, a description, inputs and changes.")
        name, title = item.get("name"), _line(item.get("title"), 60)
        description, inputs = _line(item.get("description"), 500), item.get("inputs", {})
        if not isinstance(name, str) or not _NAME.fullmatch(name):
            wrong("tools", "a name consists of small letters, digits and _.")
        if not title or not description:
            wrong("tools", "every tool needs a title for people and a description for the model.")
        if not isinstance(inputs, dict) or len(inputs) > MAX_INPUTS:
            wrong("tools", f"inputs are an object with up to {MAX_INPUTS} entries.")
        if not isinstance(item.get("changes", False), bool):
            wrong("tools", "changes is true or false.")
        schema = {
            "type": "object", "properties": {key: _input(key, about, wrong) for key, about in inputs.items()},
            "required": [key for key, about in inputs.items() if not about.get("optional")], "additionalProperties": False,
        }  # fmt: skip
        found.append(GuestTool(name, title, description, schema, item.get("changes", False)))
    if len({tool.name for tool in found}) != len(found):
        wrong("tools", "two tools have the same name.")
    return tuple(found)
