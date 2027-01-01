# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Checks what a model wants to hand to a tool. This is the part of JSON Schema that tools need, and nothing more.

The errors are in English, because the model reads them and tries again.
"""

from __future__ import annotations

import json
from collections.abc import Iterator, Mapping
from typing import Any

MAX_SCHEMA = 20_000  # Characters, of a tool that comes from somewhere else.
MAX_DEPTH = 6
MAX_WORDS = 200_000  # Characters of one text, if the tool sets no limit of its own.
MAX_ITEMS = 1000
MAX_ERRORS = 5
_TYPES: dict[str, tuple[type, ...]] = {
    "object": (dict,), "array": (list,), "string": (str,), "integer": (int,), "number": (int, float), "boolean": (bool,), "null": (type(None),),
}  # fmt: skip


def _fits(value: Any, kind: str) -> bool:
    if isinstance(value, bool):
        return kind == "boolean"
    if kind == "integer" and isinstance(value, float):
        return value.is_integer()
    return isinstance(value, _TYPES.get(kind, ()))


def _kinds(schema: Mapping[str, Any]) -> list[str]:
    kind = schema.get("type")
    return [one for one in kind if isinstance(one, str)] if isinstance(kind, list) else [kind] if isinstance(kind, str) else []  # fmt: skip


def _limit(schema: Mapping[str, Any], name: str, usual: float) -> float:
    found = schema.get(name)
    return found if isinstance(found, int | float) and not isinstance(found, bool) else usual


def _errors(schema: Mapping[str, Any], value: Any, where: str, depth: int) -> Iterator[str]:
    if depth > MAX_DEPTH:
        yield f"{where} is nested too deeply"
        return
    kinds = _kinds(schema)
    if kinds and not any(_fits(value, kind) for kind in kinds):
        yield f"{where} has to be of the type {' or '.join(kinds)}"
        return
    allowed = schema.get("enum")
    if isinstance(allowed, list) and value not in allowed:
        yield f"{where} has to be one of {json.dumps(allowed, ensure_ascii=False)[:500]}"
    if isinstance(value, str):
        if len(value) > _limit(schema, "maxLength", MAX_WORDS):
            yield f"{where} is too long"
        elif len(value) < _limit(schema, "minLength", 0):
            yield f"{where} is too short"
    elif isinstance(value, int | float) and not isinstance(value, bool):
        least, most = _limit(schema, "minimum", -1e15), _limit(schema, "maximum", 1e15)
        if not least <= value <= most:
            yield f"{where} has to be between {least:g} and {most:g}"
    elif isinstance(value, list):
        if not _limit(schema, "minItems", 0) <= len(value) <= _limit(schema, "maxItems", MAX_ITEMS):
            yield f"{where} has the wrong number of items"
            return
        inner = schema.get("items")
        for index, item in enumerate(value):
            yield from _errors(inner if isinstance(inner, Mapping) else {}, item, f"{where}[{index}]", depth + 1)  # fmt: skip
    elif isinstance(value, dict):
        known = schema.get("properties")
        known = known if isinstance(known, Mapping) else {}
        needed = schema.get("required")
        for name in needed if isinstance(needed, list) else ():
            if name not in value:
                yield f"{_inside(where, str(name))} is missing"
        for name, item in value.items():
            if name in known:
                yield from _errors(known[name] if isinstance(known[name], Mapping) else {}, item, _inside(where, str(name)), depth + 1)  # fmt: skip
            elif schema.get("additionalProperties") is False:
                yield f"{_inside(where, str(name)[:60])} is not known"


def _inside(where: str, name: str) -> str:
    return name if where == "arguments" else f"{where}.{name}"


def errors(schema: Mapping[str, Any], value: Any) -> list[str]:
    """What is wrong with the arguments for a tool. Nothing, if the list is empty."""
    found: list[str] = []
    if not isinstance(value, dict):
        return ["arguments have to be a JSON object"]
    for error in _errors({"type": "object", **schema}, value, "arguments", 0):
        found.append(error)
        if len(found) == MAX_ERRORS:
            break
    return found


def is_usable(schema: object) -> bool:
    """Whether a description from somewhere else is small enough and looks like one for a tool."""

    def depth(value: Any) -> int:
        if isinstance(value, dict):
            return 1 + max(map(depth, value.values()), default=0)
        return 1 + max(map(depth, value), default=0) if isinstance(value, list) else 0

    def elsewhere(value: Any) -> bool:
        """Whether somebody would have to look up a part of it in another place."""
        if isinstance(value, dict):
            return any((name == "$ref" and not (isinstance(item, str) and item.startswith("#"))) or elsewhere(item) for name, item in value.items())  # fmt: skip
        return isinstance(value, list) and any(map(elsewhere, value))

    if not isinstance(schema, dict) or schema.get("type", "object") != "object":
        return False
    try:
        return (
            not elsewhere(schema) and len(json.dumps(schema)) <= MAX_SCHEMA and depth(schema) <= 3 * MAX_DEPTH
        )
    except (ValueError, TypeError, RecursionError):
        return False


def fields(*needed: str, **known: Mapping[str, Any]) -> dict[str, Any]:
    """A schema for an object with these fields. Nothing else may be in it."""
    return {"type": "object", "properties": {name: dict(about) for name, about in known.items()}, "required": list(needed), "additionalProperties": False}  # fmt: skip


def text(description: str, most: int = 0, **more: Any) -> dict[str, Any]:
    return {"type": "string", "description": description, **({"maxLength": most} if most else {}), **more}


def whole(description: str, least: int = 0, most: int = 2**53) -> dict[str, Any]:
    return {"type": "integer", "description": description, "minimum": least, "maximum": most}
