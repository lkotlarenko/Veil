# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A report for whoever repairs Veil. It is in English, and the owner reads it before sending it anywhere.

Each line comes from a list of harmless things. As a second lock, names from this computer are searched for and removed.
"""

from __future__ import annotations

import getpass
import platform
import re
import socket
import sqlite3
import sys
import time
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlencode

from veil import __version__
from veil.core.diagnostics.crash import Crash
from veil.core.packaged import is_packaged
from veil.security.redact import redact

ISSUES = "https://github.com/lkotlarenko/Veil/issues/new"
MOST_CRASHES = 3
LONGEST_NOTE = 2000
# Names of accounts that say nothing about anybody, and would only make the report hard to read.
_HARMLESS = {"veil", "root", "user", "admin", "home", "core", "python", "linux", "windows", "localhost"}
_MB, _GB = 1024**2, 1024**3
# The start of a path, folders whose names may have spaces, and a file whose name may have some before its ending.
_PATH = re.compile(
    r"""(?:(?<![A-Za-z])[A-Za-z]:[\\/]|\\\\|~/|file://|(?<![\w.])/(?:home|Users|root|mnt|media|run|srv|tmp|var|Volumes)/)
        (?:[^\s\\/"'<>|]*(?:[ ][^\s\\/"'<>|]+){0,8}[\\/])* [^\s"'<>|]* (?:(?:[ ][^\s\\/"'<>|.]+){0,5}\.[A-Za-z0-9]{1,5}\b)?""",
    re.VERBOSE,
)
_ADDRESS = re.compile(
    r"https?://[^\s\"'<>]+|\b(?:\d{1,3}\.){3}\d{1,3}\b|(?<![\w.+-])[\w.+-]+@[\w-]+\.[\w.-]+\b"
)
_COLONS = re.compile(
    r"(?<![\w:])(?:[0-9A-Fa-f]{0,4}:){2,7}[0-9A-Fa-f]{0,4}(?:%\w+)?(?![\w:])"
)  # IPv6, and those of network cards.
_KEY = re.compile(r"(?<![\w-])(?=[\w-]*\d)(?=[\w-]*[A-Za-z])[\w-]{20,}(?:\.[\w-]+)*")


@dataclass(frozen=True)
class Facts:
    """What the report says about this computer and this Veil."""

    addons: list[str]  # Only those that come with Veil. Others may have a private name.
    others: int = 0
    people: int = 1
    uptime: float = 0.0
    memory: int | None = None
    free_memory: int | None = None
    free_space: int | None = None
    safe: bool = False
    language: str = "en"
    browser: str = ""
    crashes: list[Crash] = field(default_factory=list)
    trail: list[dict[str, object]] = field(default_factory=list)


def system() -> str:
    """The system and its version, such as "Windows 11 (AMD64)"."""
    name = platform.system()
    if name == "Darwin":
        about = f"macOS {platform.mac_ver()[0]}"
    elif name == "Linux":
        try:
            known = platform.freedesktop_os_release()
            about = f"Linux, {known.get('ID', 'unknown')} {known.get('VERSION_ID', '')}".strip()
        except OSError:
            about = "Linux"
    else:
        about = f"{name} {platform.release()}"
    return re.sub(r"[^\w .,-]", "", about)[:60] + f" ({re.sub(r'[^A-Za-z0-9_]', '', platform.machine())})"


def private_words(folders: Iterable[Path], more: Iterable[str]) -> list[str]:
    """Names that say who somebody is. The longest come first, so that no part of one remains."""
    found = {str(folder) for folder in folders} | {str(Path.home()), Path.home().name, *more}
    for ask in (getpass.getuser, socket.gethostname):
        try:
            found.add(ask())
        except (OSError, KeyError, ImportError):
            continue
    return sorted(
        (word for word in found if len(word) >= 3 and word.lower() not in _HARMLESS), key=len, reverse=True
    )


def clean(text: str, private: Iterable[str]) -> str:
    text = _KEY.sub("***", redact(_ADDRESS.sub("***", text)))
    text = _COLONS.sub(lambda found: "***" if "::" in found[0] or found[0].count(":") > 4 else found[0], text)
    for word in private:
        text = re.sub(rf"(?<![^\W_]){re.escape(word)}(?![^\W_])", "***", text, flags=re.IGNORECASE)
    return _PATH.sub("***", text)


def _size(value: int | None, unit: int, name: str) -> str:
    return "unknown" if value is None else f"{value / unit:.1f} {name}"


def _moment(at: float) -> str:
    return time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(at))


def _of_crash(crash: Crash) -> list[str]:
    code = "" if crash.code is None else f", code {crash.code}"
    where = f", in {crash.addon}" if crash.addon else ""
    careful = ", in safe mode" if crash.safe else ""
    title = f"### {_moment(crash.at)}: {crash.kind}{code}{where}{careful}"
    return [title, "", f"Veil {crash.version}, ran for {round(crash.lasted)} s", "", "```", *(crash.trace or ["(no trace)"]), "```", ""]  # fmt: skip


def write(facts: Facts, note: str, private: Iterable[str], fault: Sequence[str] = ()) -> str:
    """Return the report as Markdown. ``fault`` is what it is about, see ``FaultBook.lines``."""
    private = list(private)
    lines = ["## What happened", "", note.strip()[:LONGEST_NOTE] or "(nothing written)", ""]
    if fault:
        lines += ["## This fault", "", *fault, ""]
    lines += [
        "## Veil", "",
        f"- Version: {__version__}, {'installed' if is_packaged() else 'from source'}{', in safe mode' if facts.safe else ''}",
        f"- System: {system()}",
        f"- Python {platform.python_version()}, SQLite {sqlite3.sqlite_version}",
        f"- Running for: {round(facts.uptime / 60)} min",
        f"- Memory: Veil {_size(facts.memory, _MB, 'MB')}, free {_size(facts.free_memory, _GB, 'GB')}",
        f"- Free disk space: {_size(facts.free_space, _GB, 'GB')}",
        f"- Addons in use: {', '.join(facts.addons) or 'none'}; by others: {facts.others}",
        f"- Users: {facts.people}, language: {facts.language}",
        f"- Browser: {facts.browser or 'unknown'}", "",
    ]  # fmt: skip
    if facts.crashes:
        lines += ["## Crashes", ""]
        for crash in facts.crashes[:MOST_CRASHES]:
            lines += _of_crash(crash)
    lines += ["## Last warnings", "", "```"]
    for item in facts.trail:
        at = item["at"]
        lines.append(f"{_moment(at if isinstance(at, float) else 0.0)} {item['level']}: {item['text']}")
        trace = item["trace"]
        lines += [f"    {part}" for part in trace] if isinstance(trace, list) else []
    lines += ["```" if facts.trail else "(none)\n```", ""]
    return clean("\n".join(lines), private)


def issue_link(facts: Facts) -> str:
    """A new issue with the title, the version and the system filled in. The report itself never gets into an address."""
    title = "Veil stopped unexpectedly" if facts.crashes else ""
    where = {"win32": "Windows", "linux": "Linux, AppImage"}.get(sys.platform, "")
    if sys.platform == "darwin":
        where = "macOS with Apple silicon" if platform.machine() == "arm64" else "macOS with Intel"
    if not is_packaged():
        where = "From source"
    return f"{ISSUES}?{urlencode({key: value for key, value in {'template': 'bug.yml', 'title': title, 'version': __version__, 'system': where}.items() if value})}"
