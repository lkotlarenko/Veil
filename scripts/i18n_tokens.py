#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Reads the sentences out of scripts: a small reader that knows texts, templates and comments."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# What a page loads by itself.
FIRST = Path(__file__).resolve().parents[1] / "src" / "veil" / "web" / "static" / "shell" / "main.js"
_IMPORT = re.compile(
    r"""^\s*(?:import|export)\s[^'"]*?from\s*['"](\.[^'"]+)['"]|^\s*import\s*['"](\.[^'"]+)['"]""", re.M
)
_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f", "v": "\v", "0": "\0", "\n": ""}
_SPACE = re.compile(r"\s+|//[^\n]*|/\*.*?\*/", re.S)
_NAME = re.compile(r"[\w$#]+")
_BEFORE_PATTERN = set("(,=:[!&|?{};+-*%<>~^") | {"return", "typeof", "case", "=>"}


@dataclass
class Token:
    kind: str  # name, sign, text, or template
    value: Any
    line: int


def _unescape(text: str) -> str:
    def one(match: re.Match[str]) -> str:
        code = match[1]
        if code[0] in "ux" and len(code) > 1:
            return chr(int(code[1:].strip("{}"), 16))
        return _ESCAPES.get(code, code)

    text = re.sub(r"\\(u\{[0-9a-fA-F]+\}|u[0-9a-fA-F]{4}|x[0-9a-fA-F]{2}|.)", one, text, flags=re.S)
    return text.encode("utf-16", "surrogatepass").decode("utf-16")


def tokens(source: str, at: int = 0, line: int = 1, *, inside: bool = False) -> tuple[list[Token], int]:
    """Split a script into its parts, as far as texts need it. ``inside`` ends at the bracket of a template."""
    found: list[Token] = []
    depth = 0
    while at < len(source):
        if space := _SPACE.match(source, at):
            line, at = line + space[0].count("\n"), space.end()
            continue
        sign = source[at]
        if sign in "'\"":
            end = at + 1
            while source[end] != sign:
                end += 2 if source[end] == "\\" else 1
            found.append(Token("text", _unescape(source[at + 1 : end]), line))
            at = end + 1
        elif sign == "`":
            pieces, inner, start, end = [], [], line, at + 1
            begin = end
            while source[end] != "`":
                if source[end] == "\\":
                    end += 2
                elif source.startswith("${", end):
                    pieces.append(_unescape(source[begin:end]))
                    more, end = tokens(source, end + 2, line + source.count("\n", at, end), inside=True)
                    inner += more
                    begin = end
                else:
                    end += 1
            pieces.append(_unescape(source[begin:end]))
            line += source.count("\n", at, end)
            found.append(Token("template", pieces, start))
            found += inner
            at = end + 1
        elif sign == "/" and (
            not found
            or (
                isinstance(found[-1].value, str)
                and found[-1].kind != "text"
                and found[-1].value in _BEFORE_PATTERN
            )
        ):
            end, group = at + 1, False
            while source[end] != "/" or group:
                group = True if source[end] == "[" else False if source[end] == "]" else group
                end += 2 if source[end] == "\\" else 1
            found.append(Token("pattern", source[at : end + 1], line))
            at = end + 1
        elif name := _NAME.match(source, at):
            found.append(Token("name", name[0], line))
            at = name.end()
        else:
            if inside and sign == "}" and not depth:
                return found, at + 1
            depth += {"{": 1, "}": -1}.get(sign, 0)
            sign = "=>" if source.startswith("=>", at) else sign
            found.append(Token("sign", sign, line))
            at += len(sign)
    return found, at


def script_texts(source: str) -> Iterator[tuple[str, int, bool]]:
    """Return the marked texts of a script, with their lines, and whether they are about a number."""
    found, _ = tokens(source)
    for index, token in enumerate(found[:-1]):
        before = found[index - 1].value if index else ""
        if token.kind != "name" or token.value not in {"t", "many"} or before in (".", "function"):
            continue
        after = found[index + 1]
        if token.value == "t" and after.kind == "template":
            yield (
                "".join(f"{{{at - 1}}}{piece}" if at else piece for at, piece in enumerate(after.value)),
                after.line,
                False,
            )
        elif after.value == "(" and token.value == "t" and index + 2 < len(found):
            if (text := found[index + 2]).kind == "text":
                yield text.value, text.line, False
            elif text.kind == "template" and len(text.value) == 1:
                yield text.value[0], text.line, False
        elif after.value == "(" and token.value == "many":
            depth, commas = 0, 0
            for later in found[index + 2 :]:
                if later.kind == "sign":
                    depth += {"(": 1, "[": 1, "{": 1, ")": -1, "]": -1, "}": -1}.get(later.value, 0)
                    commas += later.value == "," and not depth
                    if depth < 0:
                        break
                elif later.kind == "text" and not depth and commas == 2:
                    yield later.value, later.line, True
                    break


def loaded_first() -> set[Path]:
    """Return the scripts that every page loads at once."""
    found: set[Path] = set()
    waiting = [FIRST]
    while waiting:
        file = waiting.pop().resolve()
        if file not in found:
            found.add(file)
            waiting += [
                file.parent / (one or other) for one, other in _IMPORT.findall(file.read_text("utf-8"))
            ]
    return found
