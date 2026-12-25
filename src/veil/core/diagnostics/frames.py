# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Where in a program something went wrong, without a single path, value or message."""

from __future__ import annotations

import importlib.util
import re
import sys
import traceback
from types import TracebackType

MOST = 40  # Lines of one trace. The last ones say most.
_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,60}")
_LINE = re.compile(r'\s*File "(?P<file>[^"\n]+)", line (?P<line>\d{1,7}) in (?P<name>[^\n]+)')
_SIGNALS = (
    "Segmentation fault", "Aborted", "Bus error", "Illegal instruction", "Floating-point exception", "Stack overflow",
    "access violation", "stack overflow", "int divide by zero",
)  # fmt: skip


def module_of(path: str) -> str:
    """The module that a file belongs to. Only names that exist in public code are given out, never those of a folder."""
    parts = path.replace("\\", "/").removesuffix(".py").removesuffix("/__init__").split("/")
    for index, top in enumerate(parts):
        names = parts[index:]
        if not all(_NAME.fullmatch(name) for name in names):
            continue
        name = ".".join(names)
        if name in sys.modules or (top == "veil" and _is_part(name)):
            return name
        if top in sys.stdlib_module_names or (len(names) > 1 and _is_known(top)):
            return top
    return "unknown"


def _is_part(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError, AttributeError):
        return False


def _is_known(top: str) -> bool:
    """Whether this is a library that Veil uses."""
    return _is_part(top) and top.lower() not in {"src", "tests", "home"}


def _function(name: str) -> str:
    return ".".join(re.findall(r"[A-Za-z0-9_<>]{1,60}", name)[-2:])


def _line(module: str, line: int, function: str) -> str:
    return f"{module}:{line} in {_function(function)}"


def kind_of(error: BaseException) -> str:
    """The kind of an error with its number, but without its text, which may contain anything."""
    name = _function(type(error).__name__)
    number = error.errno if isinstance(error, OSError) else None
    return f"{name} {number}" if isinstance(number, int) else name


def _of_trace(trace: TracebackType | None) -> list[str]:
    found = []
    for frame, line in traceback.walk_tb(trace):
        module = frame.f_globals.get("__name__")
        known = isinstance(module, str) and module in sys.modules
        found.append(_line(module if known else "unknown", line, frame.f_code.co_name))  # type: ignore[arg-type]
    return found


def of_error(error: BaseException) -> list[str]:
    """What led to an error, the oldest first."""
    chain: list[BaseException] = []
    now: BaseException | None = error
    while now is not None and now not in chain and len(chain) < 5:
        chain.append(now)
        now = now.__cause__ or (None if now.__suppress_context__ else now.__context__)
    lines = [line for one in reversed(chain) for line in (*_of_trace(one.__traceback__), kind_of(one))]
    return lines[-MOST:]


def of_fault(text: str) -> list[str]:
    """What Python wrote while the whole program broke. Everything that is not known is left out."""
    lines: list[str] = []
    for line in text.splitlines():
        if found := _LINE.fullmatch(line):
            lines.append(_line(module_of(found["file"]), int(found["line"]), found["name"]))
        elif line.startswith(("Fatal Python error", "Windows fatal exception")):
            lines.append("Fatal: " + next((name for name in _SIGNALS if name in line), "unknown"))
        elif line.startswith("Current thread"):
            lines.append("Current thread, the newest call first:")
        elif line.startswith("Thread"):
            lines.append("Another thread:")
    return lines[:MOST]


def addon_in(trace: list[str]) -> str:
    """The addon in which it happened, if there is one."""
    found = [match.group(1) for line in trace if (match := re.match(r"veil\.addons\.([a-z_]+)", line))]
    return found[-1] if found else ""
