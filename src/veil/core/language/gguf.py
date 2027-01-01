# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Reads the beginning of a GGUF file: what kind of model it is, how much it can remember, and how much memory that needs.

The file comes from a stranger, so everything in it has a limit, and nothing of it is believed before it was checked.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, BinaryIO

from veil.core.errors import Problem
from veil.core.i18n import N
from veil.core.letters import visible

MAGIC = b"GGUF"
VERSIONS = (2, 3)
MAX_FACTS = 5000
MAX_KEY = 1024
MAX_WORDS = 4 * 1024**2  # Bytes of one text, such as the rules for a chat.
MAX_LIST = 4_000_000
MAX_READ = 256 * 1024**2
MAX_DEPTH = 2
_SIZES = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}
_SHAPES = {0: "B", 1: "b", 2: "H", 3: "h", 4: "I", 5: "i", 6: "f", 7: "?", 10: "Q", 11: "q", 12: "d"}
_TEXT, _LIST = 8, 9
_RULES = "tokenizer.chat_template"  # How a chat looks like for this model.
_WANTED = ("context_length", "block_count", "embedding_length", "attention.head_count", "attention.head_count_kv", "attention.key_length")  # fmt: skip
NO_MODEL = N("This is not a model that Veil can use. It needs a file that ends with .gguf.")


@dataclass(frozen=True)
class Facts:
    kind: str = ""  # Such as "qwen3", the family of the model.
    name: str = ""
    size: str = ""  # Such as "4B".
    licence: str = ""
    remembers: int = 0  # The longest chat that it was made for, in pieces of words.
    layers: int = 0
    each: int = 0  # Bytes of memory for each piece of a word in the chat.
    sees: bool = False  # Whether this is the part that looks at pictures, not a model of its own.
    chats: bool = False  # Whether the file says how a chat looks like.
    tools: bool = False  # Whether the model has learned to use tools by itself.
    parts: int = 1


class _Reader:
    def __init__(self, file: BinaryIO) -> None:
        self._file = file
        self._end = file.seek(0, 2)
        file.seek(0)
        self._left = MAX_READ

    def take(self, size: int) -> bytes:
        self._left -= size
        data = self._file.read(size) if size >= 0 and self._left >= 0 else b""
        if len(data) != size:
            raise Problem(NO_MODEL)
        return data

    def skip(self, size: int) -> None:
        self._left -= size
        if size < 0 or self._left < 0:
            raise Problem(NO_MODEL)
        if self._file.seek(size, 1) > self._end:
            raise Problem(NO_MODEL)

    def number(self, kind: int) -> Any:
        return struct.unpack(f"<{_SHAPES[kind]}", self.take(_SIZES[kind]))[0]

    def words(self, limit: int, keep: bool = True) -> str:
        size = self.number(10)
        if size > limit:
            raise Problem(NO_MODEL)
        if keep:
            return self.take(size).decode("utf-8", "replace")
        self.skip(size)
        return ""

    def value(self, kind: int, keep: bool, depth: int = 0) -> Any:
        if kind == _TEXT:
            return self.words(MAX_WORDS, keep)
        if kind == _LIST:
            inner, count = self.number(4), self.number(10)
            if count > MAX_LIST or depth >= MAX_DEPTH:
                raise Problem(NO_MODEL)
            if inner in _SIZES:
                # A list of numbers only matters if it says the same for every layer.
                first = self.number(inner) if count else 0
                self.skip(_SIZES[inner] * max(0, count - 1))
                return first
            for _ in range(count):
                self.value(inner, False, depth + 1)
            return None
        if kind not in _SIZES:
            raise Problem(NO_MODEL)
        return self.number(kind)


def read(path: Path) -> Facts:
    """Describe a model. Raise a Problem if this is none."""
    try:
        with path.open("rb") as file:
            return _read(_Reader(file))
    except (OSError, struct.error, OverflowError, ValueError) as exc:
        raise Problem(NO_MODEL) from exc


def _read(reader: _Reader) -> Facts:
    if reader.take(4) != MAGIC or reader.number(4) not in VERSIONS:
        raise Problem(NO_MODEL)
    reader.number(10)  # How many tables of numbers follow.
    count = reader.number(10)
    if count > MAX_FACTS:
        raise Problem(NO_MODEL)
    found: dict[str, Any] = {}
    chats = tools = False
    for _ in range(count):
        key = reader.words(MAX_KEY)
        kind = reader.number(4)
        keep = key.startswith("general.") or key.endswith(_WANTED) or key == "split.count"
        value = reader.value(kind, keep or key == _RULES)
        if key == _RULES:
            chats, tools = True, isinstance(value, str) and "tools" in value
        if keep:
            found[key] = value
    return replace(_facts(found, chats), tools=tools)


def _facts(found: dict[str, Any], chats: bool) -> Facts:
    def words(name: str, most: int = 100) -> str:
        value = found.get(f"general.{name}")
        return visible(value, most) if isinstance(value, str) else ""

    family = words("architecture", 40)

    def number(name: str, most: int) -> int:
        value = found.get(f"{family}.{name}")
        return value if isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= most else 0

    layers = number("block_count", 10_000)
    heads = number("attention.head_count", 10_000)
    both = number("attention.head_count_kv", 10_000) or heads
    wide = number("attention.key_length", 100_000) or (number("embedding_length", 1_000_000) // heads if heads else 0)  # fmt: skip
    parts = found.get("split.count")
    return Facts(
        kind=family, name=words("name"), size=words("size_label", 20), licence=words("license", 60),
        remembers=number("context_length", 100_000_000), layers=layers,
        each=layers * both * wide * 4,  # Two numbers of two bytes each.
        sees=family == "clip" or words("type", 20) == "mmproj", chats=chats,
        parts=parts if isinstance(parts, int) and 0 < parts < 1000 else 1,
    )  # fmt: skip
