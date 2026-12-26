# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Reads small XML files of strangers.

A file with its own document type is refused, whatever its encoding is. Only those can define entities,
which can grow without end or name other files.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any
from xml.etree import ElementTree
from xml.parsers import expat

MAX_DEPTH = 100
MAX_PARTS = 500_000


class BadXml(ValueError):
    """This is no XML that Veil reads."""


def read_xml(
    data: bytes, encoding: str | None = None, *, may_name_type: bool = False, parts: int | None = None
) -> ElementTree.Element:
    """Return the root. Names with a namespace look like ``{address}name``.

    ``encoding`` counts more than what the file says about itself. With ``may_name_type``, a file may name a
    document type, as old books do. It is never loaded, and a file that defines anything itself is still refused.
    """
    most = MAX_PARTS if parts is None else parts
    builder = ElementTree.TreeBuilder()
    parser = expat.ParserCreate(encoding, "}")
    parser.buffer_text = True
    depth = count = 0

    def full(name: str) -> str:
        return f"{{{name}" if "}" in name else name

    def start(name: str, attributes: dict[str, str]) -> None:
        nonlocal depth, count
        depth, count = depth + 1, count + 1
        if depth > MAX_DEPTH or count > most:
            raise BadXml("too large")
        builder.start(full(name), {full(key): value for key, value in attributes.items()})

    def end(name: str) -> None:
        nonlocal depth
        depth -= 1
        builder.end(full(name))

    def refuse(*_details: Any) -> None:
        raise BadXml("document type")

    def name_type(_name: str, _system: str | None, _public: str | None, defines: int) -> None:
        if defines or not may_name_type:
            raise BadXml("document type")

    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.CharacterDataHandler = builder.data
    parser.StartDoctypeDeclHandler = name_type
    parser.EntityDeclHandler = refuse
    try:
        parser.Parse(data, True)
        return builder.close()
    except (expat.ExpatError, AssertionError, ValueError, LookupError) as exc:
        raise BadXml("broken") from exc


def stream_xml(
    data: bytes, start: Callable[[str, Mapping[str, str]], None], end: Callable[[str], None], text: Callable[[str], None]
) -> None:  # fmt: skip
    """Read a large file piece by piece, without keeping it. Names come without their namespace."""
    parser = expat.ParserCreate(None, "}")
    parser.buffer_text = True
    depth = 0

    def begin(name: str, attributes: dict[str, str]) -> None:
        nonlocal depth
        depth += 1
        if depth > MAX_DEPTH:
            raise BadXml("too large")
        start(name.rpartition("}")[2], attributes)

    def finish(name: str) -> None:
        nonlocal depth
        depth -= 1
        end(name.rpartition("}")[2])

    def refuse(*_details: Any) -> None:
        raise BadXml("document type")

    parser.StartElementHandler = begin
    parser.EndElementHandler = finish
    parser.CharacterDataHandler = text
    parser.StartDoctypeDeclHandler = refuse
    parser.EntityDeclHandler = refuse
    try:
        parser.Parse(data, True)
    except expat.ExpatError as exc:
        raise BadXml("broken") from exc
