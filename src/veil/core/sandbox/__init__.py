# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""How Veil runs programs that it does not trust: in a Deno process without any permission.

Such a process cannot read or write files, connect, start programs or see variables. It only talks through its
input and output, with the messages that ``pack`` and ``unpack`` define. ``channel.js`` is the other side. Whoever starts it
decides which questions it answers.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, TypeVar

from veil.core.process import NotHeard

T = TypeVar("T")
log = logging.getLogger("veil")

FOLDER = Path(__file__).resolve().parent
MEMORY = 256  # MB for the values of a program, and as much for its own memory.
MAX_PROCESS = 1536 * 1024**2  # For everything. Windows enforces this one.
OPTIONS = (
    "run", "--quiet", "--no-prompt", "--no-config", "--no-remote", "--no-npm", "--no-lock", "--cached-only",
    f"--v8-flags=--max-old-space-size={MEMORY},--wasm-max-mem-pages={MEMORY * 16}",
)  # fmt: skip
QUIET = {"DENO_NO_UPDATE_CHECK": "1", "DENO_NO_PROMPT": "1", "NO_COLOR": "1"}
MAX_MESSAGE = 128 * 1024**2
MAX_HEAD = 32 * 1024**2


def second_try(work: Callable[[], T]) -> T:
    """Do it once more if the program ended before it heard anything.

    Seen on Windows only, and the cause is not known. So the log says how it ended. Nothing has happened
    then: whatever such a program does, it has to ask for.
    """
    try:
        return work()
    except NotHeard as exc:
        log.warning("A locked-in program is started once more. %s", exc)
        return work()


def pack(head: Mapping[str, Any], parts: Sequence[bytes] = ()) -> bytes:
    text = json.dumps({**head, "parts": [len(part) for part in parts]}).encode()
    size = 4 + len(text) + sum(len(part) for part in parts)
    if size > MAX_MESSAGE:
        raise ValueError("This message is too long.")
    return b"".join((size.to_bytes(4, "big"), len(text).to_bytes(4, "big"), text, *parts))


def unpack(data: bytes) -> tuple[dict[str, Any], list[bytes]]:
    """Read a message. Raises ValueError for anything that is none."""
    size = int.from_bytes(data[:4], "big")
    if size > MAX_HEAD or size + 4 > len(data):
        raise ValueError("This is no message.")
    try:
        head = json.loads(data[4 : 4 + size])
    except RecursionError as exc:
        raise ValueError("This is no message.") from exc
    sizes = head.get("parts") if isinstance(head, dict) else None
    if not isinstance(sizes, list) or not all(type(part) is int and part >= 0 for part in sizes):
        raise ValueError("This is no message.")
    parts, at = [], 4 + size
    for part in sizes:
        parts.append(data[at : at + part])
        at += part
    if at != len(data):
        raise ValueError("This message has another length.")
    return head, parts
