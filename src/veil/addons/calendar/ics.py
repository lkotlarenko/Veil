# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The format of calendar files (RFC 5545), as a tree of parts with properties. What a property means is not decided here.

A file may come from anybody. So everything is counted while it is read, and nothing in it names another file or address that
Veil would open. Whatever is not understood stays in the tree, so that writing it again loses nothing.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field

MAX_FILE = 20 * 1024 * 1024
MAX_LINE = 100_000  # Characters, after broken lines were put together.
MAX_PARTS = 100_000
MAX_PROPERTIES = 1_000_000
MAX_DEPTH = 6
_WIDTH = 75  # Bytes of a line that is written.
_NAME = re.compile(r"[A-Za-z0-9-]{1,60}")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff]")
_ESCAPED = re.compile(r"\\(.)", re.DOTALL)


class BadCalendar(ValueError):
    """This is no calendar file that Veil reads."""


@dataclass
class Property:
    """One line. ``value`` is as it stands in the file, see ``text_of``."""

    name: str
    value: str
    parameters: dict[str, str] = field(default_factory=dict)


@dataclass
class Part:
    """Something between BEGIN and END, such as an event."""

    name: str
    properties: list[Property] = field(default_factory=list)
    parts: list[Part] = field(default_factory=list)

    def first(self, name: str) -> Property | None:
        return next((item for item in self.properties if item.name == name), None)

    def every(self, name: str) -> list[Property]:
        return [item for item in self.properties if item.name == name]

    def text(self, name: str) -> str:
        """The text of a property, or an empty one."""
        found = self.first(name)
        return text_of(found.value) if found else ""

    def put(self, name: str, value: str, **parameters: str) -> None:
        """Set a property at its old place, or remove it if the value is empty."""
        old = self.first(name)
        others = [item for item in self.properties if item.name != name or item is old]
        if not value:
            self.properties = [item for item in others if item is not old]
            return
        new = Property(name, value, {key.upper(): text for key, text in parameters.items() if text})
        self.properties = [new if item is old else item for item in others] if old else [*others, new]


def text_of(value: str) -> str:
    """Undo what ``escaped`` does."""
    return _ESCAPED.sub(lambda match: "\n" if match[1] in "nN" else match[1], value)


def escaped(text: str) -> str:
    text = _CONTROL.sub("", text.replace("\r\n", "\n").replace("\r", "\n"))
    return text.replace("\\", "\\\\").replace("\n", "\\n").replace(",", "\\,").replace(";", "\\;")


def _lines(data: bytes) -> Iterator[str]:
    """The lines of a file, each put together again. Programs break long ones, even in the middle of a letter."""
    data = data.removeprefix(b"\xef\xbb\xbf").replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    data = data.replace(b"\n ", b"").replace(b"\n\t", b"")
    start = 0
    while start < len(data):
        end = data.find(b"\n", start)
        end = len(data) if end < 0 else end
        if end - start > MAX_LINE:
            raise BadCalendar("a line is too long")
        if line := data[start:end]:
            yield _CONTROL.sub("", line.decode("utf-8", "replace"))
        start = end + 1


def _property(line: str) -> Property:
    """Take a line apart. A colon or semicolon between quotes belongs to a parameter."""
    pieces, start, quoted = [], 0, False
    for at, sign in enumerate(line):
        if sign == '"':
            quoted = not quoted
        elif sign in ";:" and not quoted:
            pieces.append(line[start:at])
            start = at + 1
            if sign == ":":
                break
    else:
        raise BadCalendar("a line has no value")
    name, *rest = pieces
    if not _NAME.fullmatch(name):
        raise BadCalendar("a line has no name")
    parameters = {}
    for item in rest[:50]:
        key, given, value = item.partition("=")
        if given and _NAME.fullmatch(key):
            parameters[key.upper()] = value.strip('"') if value.count('"') == 2 else value.replace('"', "")
    return Property(name.upper(), line[start:], parameters)


def read(data: bytes) -> Part:
    """Read a whole file. The result has all calendars in it, because some files have several."""
    if len(data) > MAX_FILE:
        raise BadCalendar("the file is too large")
    root = Part("FILE")
    open_parts = [root]
    parts = properties = 0
    for line in _lines(data):
        if not line.strip():
            continue
        try:
            found = _property(line)
        except BadCalendar:
            if open_parts == [root]:
                raise  # The very beginning is something else.
            continue  # A single broken line is no reason to lose a whole calendar.
        if found.name == "BEGIN":
            parts += 1
            if parts > MAX_PARTS or len(open_parts) > MAX_DEPTH:
                raise BadCalendar("there are too many parts")
            part = Part(found.value.strip().upper()[:60])
            open_parts[-1].parts.append(part)
            open_parts.append(part)
        elif found.name == "END":
            if len(open_parts) < 2 or open_parts[-1].name != found.value.strip().upper()[:60]:
                raise BadCalendar("the parts do not fit together")
            open_parts.pop()
        elif len(open_parts) == 1:
            raise BadCalendar("this is no calendar")
        else:
            properties += 1
            if properties > MAX_PROPERTIES:
                raise BadCalendar("there are too many lines")
            open_parts[-1].properties.append(found)
    if len(open_parts) != 1 or not any(part.name == "VCALENDAR" for part in root.parts):
        raise BadCalendar("this is no calendar")
    return root


def _broken(line: str) -> Iterator[bytes]:
    """Break a line so that no letter is cut in two."""
    piece = b""
    for sign in line:
        more = sign.encode("utf-8", "replace")
        if len(piece) + len(more) > _WIDTH:
            yield piece
            piece = b" "
        piece += more
    yield piece


def _written(part: Part) -> Iterator[str]:
    yield f"BEGIN:{part.name}"
    for item in part.properties:
        given = "".join(
            f';{key}="{value}"' if re.search(r"[:;,]", value) else f";{key}={value}"
            for key, value in item.parameters.items()
        )
        yield f"{item.name}{given}:{item.value}"
    for child in part.parts:
        yield from _written(child)
    yield f"END:{part.name}"


def write(calendar: Part) -> bytes:
    lines: Iterable[str] = _written(calendar)
    # Without a line break inside, nothing can pretend to be another line.
    return b"".join(b"\r\n".join(_broken(_CONTROL.sub("", line).replace("\n", " ").replace("\r", " "))) + b"\r\n" for line in lines)  # fmt: skip


def calendar(parts: Iterable[Part], name: str = "") -> Part:
    """A new calendar around some parts."""
    whole = Part("VCALENDAR", [Property("VERSION", "2.0"), Property("PRODID", "-//Veil//Calendar//EN"), Property("CALSCALE", "GREGORIAN")])  # fmt: skip
    if name:
        whole.properties.append(Property("X-WR-CALNAME", escaped(name)))
    whole.parts = list(parts)
    return whole
