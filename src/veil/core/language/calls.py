# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What a model says when it wants to use a tool. This only reads the wish. Nothing here does anything."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

MAX_CALLS = 16  # In one answer.
MAX_ID = 200
MAX_EXTRA = 200_000


@dataclass
class ToolCall:
    """``arguments`` is what the model wrote, which may be no JSON at all. ``extra`` belongs to the service, which wants it back."""

    id: str = ""
    name: str = ""
    arguments: str = ""
    extra: Mapping[str, Any] = field(default_factory=dict)

    def sent(self) -> dict[str, Any]:
        told = {"id": self.id, "type": "function", "function": {"name": self.name, "arguments": self.arguments or "{}"}}  # fmt: skip
        return {**told, "extra_content": dict(self.extra)} if self.extra else told


def take_calls(delta: Mapping[str, Any], calls: dict[int, ToolCall]) -> int:
    """Put together what comes in pieces. Return how many characters came."""
    pieces = delta.get("tool_calls")
    came = 0
    for place, piece in enumerate(pieces if isinstance(pieces, list) else ()):
        if not isinstance(piece, Mapping):
            continue
        index = piece.get("index")
        index = index if isinstance(index, int) and not isinstance(index, bool) else place
        if index not in calls and len(calls) >= MAX_CALLS:
            continue
        call = calls.setdefault(index, ToolCall())
        if isinstance(number := piece.get("id"), str) and number:
            call.id = number[:MAX_ID]
        if isinstance(extra := piece.get("extra_content"), dict) and len(str(extra)) <= MAX_EXTRA:
            call.extra = extra
        about = piece.get("function")
        if isinstance(about, Mapping):
            if isinstance(name := about.get("name"), str) and not call.name:
                call.name = name[:MAX_ID]
            written = about.get("arguments")
            if isinstance(written, str):
                call.arguments += written
                came += len(written)
    return came
