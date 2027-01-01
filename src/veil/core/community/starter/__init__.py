# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Writes the files of a new addon from its description. They work at once, and show how to use each ability.

The texts lie next to this file. A line ``//? library`` begins a part that only belongs to addons with a library, and
``//.`` ends it. Only names that the check of the description allows get into the code: ids, servers and kinds of
files. The page reads every free text from ``host.addon``, so nobody has to think about quotation marks.
"""

from __future__ import annotations

import io
import json
import re
import zipfile
from collections.abc import Mapping
from pathlib import Path

from veil.core.capabilities import EVERYWHERE, Manifest
from veil.core.manifest import FILE, GUEST_KINDS

GUIDE = "https://github.com/lkotlarenko/Veil/blob/main/docs/ADDON_SDK.md"
QUESTIONS = ".tests/questions.json"
_MOMENT = (2020, 1, 1, 0, 0, 0)  # The same files always make the same package.
_WORD = re.compile(r"§([a-z]+)§")


def _traits(manifest: Manifest) -> set[str]:
    """Everything that a part of the texts can depend on."""
    wants = manifest.capabilities
    found = {
        "program": manifest.entry_backend, "storage": wants.storage, "database": wants.database, "library": wants.library,
        "input_files": wants.input_files, "network": wants.network, "services": wants.services, "study_cards": wants.study_cards,
        # The part with FFmpeg lets people choose a sound.
        "ffmpeg": wants.required_binaries and wants.input_files, "badge": wants.badge, "outside": wants.badge or manifest.widgets,
        "settings": manifest.settings, "gamepad": manifest.pad_actions, "accepts": manifest.accepts,
        "notifications": wants.notifications, "dates": wants.dates, "search": wants.search, "measures": wants.measures, "sharing": wants.sharing,
        "awake": wants.stay_awake, "tasks": manifest.entry_backend and (wants.input_files or wants.own_times),
        "models": wants.language_models, "agent": wants.agent_tools, "folders": wants.folders, "calendar": wants.calendar_feeds,
        "statistics": wants.other_measures, "captions": wants.captions, "speech": wants.speech and wants.input_files,
        "reading": wants.read_text and wants.input_files, "wakes": wants.own_times, "voice": wants.voice_input, "tools": manifest.tools, "links": wants.resolve_links,
    }  # fmt: skip
    return {name for name, there in found.items() if there}


def _text(name: str, traits: set[str], words: Mapping[str, str]) -> str:
    lines, wanted = [], True
    for line in Path(__file__).with_name(f"{name}.txt").read_text(encoding="utf-8").splitlines():
        if line.startswith("//?"):
            wanted = all((word.lstrip("!") in traits) != word.startswith("!") for word in line.split()[1:])
        elif line == "//.":
            wanted = True
        elif wanted:
            lines.append(line)
    # In one go, so that nothing in a word can be mistaken for another one.
    return _WORD.sub(lambda found: words[found[1]], "\n".join(lines) + "\n")


def _questions(manifest: Manifest) -> str:
    questions: list[dict[str, object]] = [
        {"run": "hello", "data": {"name": "Ada"}, "answer": "Hello Ada!"},
        {"run": "hello", "data": {"name": ""}, "answer": "Hello you!"},
        {"run": "hello", "data": {"name": 5}, "problem": "There is no name"},
    ]
    if manifest.capabilities.input_files:
        questions.append(
            {"task": "report", "files": ["example.txt"], "answer": {"files": 1}, "file": "report.txt"}
        )
    lines = ",\n".join(f"  {json.dumps(question)}" for question in questions)
    return f"[\n{lines}\n]\n"


def starter(manifest: Manifest) -> dict[str, str]:
    """Return the text of every file, by its path."""
    wants, traits = manifest.capabilities, _traits(manifest)
    host = wants.network[0] if wants.network else ""
    outside = ["await host.badge('New');"] if wants.badge else []
    outside += [f"await host.widget('{widget.id}', {{ value: 'Hello', text: 'From your addon' }});" for widget in manifest.widgets]  # fmt: skip
    words = {
        "id": manifest.id, "name": manifest.name, "description": manifest.description, "guide": GUIDE, "table": "".join(manifest.migrations[:1]),
        "kinds": json.dumps(manifest.accepts.kinds if manifest.accepts else GUEST_KINDS).replace('"', "'"),
        "address": f"https://{'example.org' if host == EVERYWHERE else host.replace('*.', 'www.')}/",
        "topic": manifest.notifications[0].id if manifest.notifications else "", "feed": manifest.dates[0].id if manifest.dates else "",
        "measure": manifest.measures[0].id if manifest.measures else "",
        "tools": "\n".join(f"    async {tool.name}(given, _veil) {{ return `{tool.name}: ${{JSON.stringify(given)}}`; }}," for tool in manifest.tools),
        "outside": "\n".join(f"        {line}" for line in outside),
        "gamepad": "\n".join(f"  host.onGamepad('{action.name}', () => say('{action.name} ({action.button})'));" for action in manifest.pad_actions),
    }  # fmt: skip
    style = manifest.entry_frontend.rpartition("/")[0] + "/style.css"
    files = {
        FILE: json.dumps(manifest.data, indent=2, ensure_ascii=False) + "\n",
        manifest.entry_frontend: _text("index.js", traits, words),
        style: _text("style.css", traits, words),
    }
    about = {FILE: "What the addon is, and what it may do", manifest.entry_frontend: "Its page", style: "The styles of its page"}  # fmt: skip
    if manifest.entry_backend:
        files[manifest.entry_backend] = _text("backend.js", traits, words)
        files[QUESTIONS] = _questions(manifest)
        about[manifest.entry_backend] = "Its program, for work that a page cannot do"
        about[QUESTIONS] = "Questions for the program, with the right answers"
        if wants.input_files:
            files[".tests/example.txt"] = "One two three.\n"
    for index, name in enumerate(manifest.migrations):
        files[name] = _text("1.sql", traits, words) if index == 0 else "-- The next step.\n"
        about[name] = "The tables of its database"
    words["files"] = "\n".join(f"| `{name}` | {text} |" for name, text in about.items())
    return {"README.md": _text("README.md", traits, words), **files}


def pack(files: Mapping[str, str | bytes], folder: str = "") -> bytes:
    """Make a ZIP file, with everything in ``folder``."""
    target = io.BytesIO()
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, text in files.items():
            entry = zipfile.ZipInfo(f"{folder}/{name}" if folder else name, _MOMENT)
            entry.compress_type, entry.external_attr = zipfile.ZIP_DEFLATED, 0o644 << 16
            archive.writestr(entry, text)
    return target.getvalue()
