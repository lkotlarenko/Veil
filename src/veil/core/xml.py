# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Reads small XML files of strangers.

A file with its own document type is refused, whatever its encoding is. Only those can define entities,
which can grow without end or name other files.
"""

from __future__ import annotations

from typing import Any
from xml.etree import ElementTree
from xml.parsers import expat

MAX_DEPTH = 100
MAX_PARTS = 500_000


class BadXml(ValueError):
    """This is no XML that Veil reads."""


def read_xml(data: bytes, encoding: str | None = None) -> ElementTree.Element:
    """Return the root. Names with a namespace look like ``{address}name``.

    ``encoding`` counts more than what the file says about itself.
    """
    builder = ElementTree.TreeBuilder()
    parser = expat.ParserCreate(encoding, "}")
    parser.buffer_text = True
    depth = parts = 0

    def full(name: str) -> str:
        return f"{{{name}" if "}" in name else name

    def start(name: str, attributes: dict[str, str]) -> None:
        nonlocal depth, parts
        depth, parts = depth + 1, parts + 1
        if depth > MAX_DEPTH or parts > MAX_PARTS:
            raise BadXml("too large")
        builder.start(full(name), {full(key): value for key, value in attributes.items()})

    def end(name: str) -> None:
        nonlocal depth
        depth -= 1
        builder.end(full(name))

    def refuse(*_details: Any) -> None:
        raise BadXml("document type")

    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.CharacterDataHandler = builder.data
    parser.StartDoctypeDeclHandler = refuse
    parser.EntityDeclHandler = refuse
    try:
        parser.Parse(data, True)
        return builder.close()
    except (expat.ExpatError, AssertionError, ValueError, LookupError) as exc:
        raise BadXml("broken") from exc
