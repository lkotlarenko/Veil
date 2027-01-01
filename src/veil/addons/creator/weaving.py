# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Turns a design into the files of a real addon, and leaves everything alone that people wrote themselves.

These files belong to the Creator: ``ui/design.js``, ``ui/builder.js``, ``ui/builder.css``, and the steps in ``database`` that carry its mark.
In the description and the translations it only touches what the design needs. Everything else is written once and never again.
"""

from __future__ import annotations

import json
import re
from collections.abc import Collection, Iterable, Mapping
from functools import cache
from pathlib import Path
from typing import Any

from veil.addons.creator.design import (
    KINDS,
    actions_of,
    each_part,
    host_of,
    read_design,
    texts_of,
    write_design,
)
from veil.core.community.hints import USES
from veil.core.errors import Problem
from veil.core.i18n import t
from veil.core.manifest import FILE, SDK_VERSION, needed_version

DESIGN, BUILDER, LOOKS, INDEX, STYLE, PROGRAM = (
    "ui/design.js",
    "ui/builder.js",
    "ui/builder.css",
    "ui/index.js",
    "ui/style.css",
    "backend.js",
)
MARK = "-- Written by the Addon Creator. Never change a step that is already out."
_TYPES = {"number": "REAL", "switch": "INTEGER"}
_TABLE = re.compile(
    r'^CREATE TABLE "(\w+)" \(id INTEGER PRIMARY KEY, made TEXT NOT NULL(.*)\);$', re.MULTILINE
)
_COLUMN = re.compile(r'^ALTER TABLE "(\w+)" ADD COLUMN "(\w+)" \w+;$', re.MULTILINE)
Files = dict[str, str | bytes]


@cache
def template(name: str) -> str:
    return Path(__file__).with_name("templates").joinpath(f"{name}.txt").read_text(encoding="utf-8")


def text_of(files: Mapping[str, str | bytes], name: str) -> str:
    text = files.get(name, "")
    return text if isinstance(text, str) else ""


def description(files: Mapping[str, str | bytes]) -> dict[str, Any]:
    """The description as it is, also if something is missing in it."""
    try:
        data = json.loads(text_of(files, FILE))
    except (ValueError, RecursionError) as exc:
        raise Problem("The description of the addon cannot be read. Repair veil-addon.json in the code first.") from exc  # fmt: skip
    if not isinstance(data, dict):
        raise Problem(
            "The description of the addon cannot be read. Repair veil-addon.json in the code first."
        )
    return data


def write_description(files: Files, data: Mapping[str, Any]) -> None:
    files[FILE] = json.dumps(data, indent=2, ensure_ascii=False) + "\n"


# --- What the addon needs ---


def needs(design: Mapping[str, Any]) -> dict[str, Any]:
    """The permissions for everything in a design, as they stand in a description."""
    found: dict[str, Any] = {"database": True} if design["tables"] else {}
    hosts: list[str] = []
    for _, _, part in each_part(design):
        if part["kind"] == "files":
            found |= {"library": True, "input_files": True}
            if part.get("take"):
                found["keep_files"] = True
            if part.get("offer"):
                found["offer_files"] = sorted({*found.get("offer_files", []), *(part.get("kinds") or ["image", "text"])}, key=KINDS.index)  # fmt: skip
        if part.get("speech") and (part["kind"] == "input" or part.get("search")):
            found["voice_input"] = True
        for action in actions_of(part):
            match action["do"]:
                case "notify":
                    found["notifications"] = True
                case "model":
                    found["language_models"] = True
                case "card":
                    found["study_cards"] = True
                case "fetch" | "load":
                    hosts.append(host_of(action.get("url", "")))
    if hosts := sorted({host for host in hosts if host}):
        found["network"] = hosts
    return found


def _runs(design: Mapping[str, Any]) -> bool:
    return any(
        action["do"] in {"program", "task"} for _, _, part in each_part(design) for action in actions_of(part)
    )


def _own_code(files: Mapping[str, str | bytes]) -> str:
    """Only what people wrote themselves says whether they still need a permission."""
    code = "\n".join(text for name, text in files.items() if isinstance(text, str) and name.endswith((".js", ".mjs")) and name not in {DESIGN, BUILDER})  # fmt: skip
    return re.sub(r"/\*.*?\*/|(?<![:\"'`])//[^\n]*", "", code, flags=re.DOTALL)


def _permissions(
    before: dict[str, Any], old: dict[str, Any], new: dict[str, Any], code: str
) -> dict[str, Any]:
    """Add what the design needs now, and take away what only its last version needed."""
    made = dict(before)
    for right, value in old.items():
        if right in new or re.search(USES.get(right, r"(?!)"), code):
            continue
        if isinstance(value, list):
            left = [entry for entry in made.get(right, []) if entry not in value]
            if left:
                made[right] = left
                continue
        made.pop(right, None)
    for right, value in new.items():
        if isinstance(value, list):
            gone = set(old.get(right, [])) - set(value)
            kept = [entry for entry in made.get(right, []) if entry not in gone or entry in code]
            made[right] = [*kept, *(entry for entry in value if entry not in kept)]
        else:
            made[right] = value
    return made


def _describe(files: Files, old: Mapping[str, Any] | None, new: Mapping[str, Any]) -> None:
    data = description(files)
    before = data.get("permissions")
    wanted = _permissions(before if isinstance(before, dict) else {}, needs(old) if old else {}, needs(new), _own_code(files))  # fmt: skip
    data["permissions"] = wanted
    if wanted.get("notifications"):
        data.setdefault("notifications", [{"id": "news", "label": t("News"), "help": ""}])
    else:
        data.pop("notifications", None)
    if _runs(new):
        data.setdefault("entry_backend", PROGRAM)
        files.setdefault(str(data["entry_backend"]), template("backend.js"))
    steps = [name for name in data.get("migrations", []) if isinstance(name, str) and name in files]
    steps += sorted(
        (name for name in files if _own_step(files, name) and name not in steps), key=_step_number
    )
    if steps and wanted.get("database"):
        data["migrations"] = steps
    else:
        data.pop("migrations", None)
    if type(data.get("sdk_version")) is int and data["sdk_version"] < (least := needed_version(data)):
        data["sdk_version"] = least
    write_description(files, data)


# --- The tables ---


def _own_step(files: Mapping[str, str | bytes], name: str) -> bool:
    return name.startswith("database/") and text_of(files, name).startswith(MARK)


def _step_number(name: str) -> tuple[int, str]:
    found = re.search(r"\d+", name)
    return (int(found[0]) if found else 0, name)


def _known(steps: Iterable[str]) -> dict[str, set[str]]:
    """Which fields the tables have after the steps that the Creator wrote."""
    known: dict[str, set[str]] = {}
    for step in steps:
        for table, rest in _TABLE.findall(step):
            known[table] = set(re.findall(r'"(\w+)" \w+', rest))
        for table, column in _COLUMN.findall(step):
            known.setdefault(table, set()).add(column)
    return known


def _steps(files: Files, design: Mapping[str, Any], locked: Collection[str]) -> None:
    """Write one step with everything that the locked ones do not have yet.

    Nothing is ever taken out of a table. A field that somebody removed from the design stays there, with what people wrote into it.
    """
    for name in [name for name in files if _own_step(files, name) and name not in locked]:
        del files[name]
    known = _known(text_of(files, name) for name in sorted(files, key=_step_number) if _own_step(files, name))
    lines = []
    for table in design["tables"]:
        columns = [(field["id"], _TYPES.get(field["kind"], "TEXT")) for field in table["fields"] if field["kind"] != "formula"]  # fmt: skip
        if table["id"] not in known:
            rest = "".join(f', "{name}" {kind}' for name, kind in columns)
            lines.append(f'CREATE TABLE "{table["id"]}" (id INTEGER PRIMARY KEY, made TEXT NOT NULL{rest});')
        else:
            lines += [f'ALTER TABLE "{table["id"]}" ADD COLUMN "{name}" {kind};' for name, kind in columns if name not in known[table["id"]]]  # fmt: skip
    if lines:
        number = 1 + max((_step_number(name)[0] for name in files if name.startswith("database/")), default=0)
        files[f"database/{number}.sql"] = "\n".join([MARK, *lines]) + "\n"


# --- The words ---


def locale_files(files: Mapping[str, str | bytes]) -> list[str]:
    return sorted(name for name in files if re.fullmatch(r"locales/[A-Za-z-]{2,10}\.json", name))


def read_words(files: Mapping[str, str | bytes], name: str) -> dict[str, dict[str, Any]]:
    try:
        data = json.loads(text_of(files, name) or "{}")
    except (ValueError, RecursionError) as exc:
        raise Problem(t("The translations in {file} cannot be read. Repair them in the code first.", file=name)) from exc  # fmt: skip
    data = data if isinstance(data, dict) else {}
    return {
        part: dict(data[part]) if isinstance(data.get(part), dict) else {} for part in ("page", "program")
    }


def write_words(files: Files, name: str, words: Mapping[str, Mapping[str, Any]]) -> None:
    files[name] = json.dumps({part: dict(sorted(words.get(part, {}).items())) for part in ("page", "program")}, indent=2, ensure_ascii=False) + "\n"  # fmt: skip


@cache
def own_words() -> dict[str, dict[str, str]]:
    """What ``builder.js`` says itself, by language."""
    found: dict[str, dict[str, str]] = json.loads(template("words.json"))
    return found


def described_texts(data: Mapping[str, Any]) -> list[str]:
    """What people read from the description."""
    found: dict[str, None] = {}

    def walk(item: object, name: str = "") -> None:
        if isinstance(item, dict):
            for key, value in item.items():
                walk(value, str(key))
        elif isinstance(item, list):
            for value in item:
                walk(value, name)
        elif isinstance(item, str) and item.strip() and name in {"name", "description", "label", "help", "title", "text", "tips", "words", "action", "short_name"}:  # fmt: skip
            found.setdefault(item)

    walk({key: value for key, value in data.items() if key not in {"permissions", "id", "settings_schema", "tools", "gamepad_actions"}})  # fmt: skip
    for entry in [*_entries(data, "settings_schema"), *_entries(data, "gamepad_actions")]:
        walk({key: value for key, value in entry.items() if key != "name"})
        choices = entry.get("choices")
        walk(list(choices.values()) if isinstance(choices, dict) else [], "label")
    return list(found)


def _entries(data: Mapping[str, Any], name: str) -> list[dict[str, Any]]:
    value = data.get(name)
    return [entry for entry in value if isinstance(entry, dict)] if isinstance(value, list) else []


def _translate(files: Files, old: Mapping[str, Any] | None, new: Mapping[str, Any]) -> None:
    now = set(texts_of(new))
    gone = (set(texts_of(old)) if old else set()) - now
    code = _own_code(files)
    for name in locale_files(files):
        words = read_words(files, name)
        own = own_words().get(name[8:-5], {})
        words["page"] = {
            **own,
            **{
                key: value
                for key, value in words["page"].items()
                if key not in gone or key in own or key in code
            },
        }
        write_words(files, name, words)


# --- Everything ---


def weave(files: Mapping[str, str | bytes], design: Mapping[str, Any], locked: Collection[str] = ()) -> Files:
    """Return the files with a new design. ``locked`` are the steps of the database that somebody may have already."""
    made = dict(files)
    try:
        old: dict[str, Any] | None = read_design(text_of(files, DESIGN)) if DESIGN in files else None
    except Problem:
        old = None
    made[DESIGN], made[BUILDER], made[LOOKS] = write_design(design), template("builder.js"), template("builder.css")  # fmt: skip
    made.setdefault(INDEX, template("index.js"))
    made.setdefault(STYLE, template("style.css"))
    _steps(made, design, locked)
    _describe(made, old, design)
    _translate(made, old, design)
    return made


def first_files(
    name: str, author: str, design: Mapping[str, Any], icon: str, languages: Iterable[str]
) -> Files:
    """The files of a new project."""
    data = {
        "sdk_version": SDK_VERSION, "id": id_for(name), "name": name, "version": "1.0.0", "author": author, "license": "AGPL-3.0-or-later",
        "description": name, "category": "more", "icon": icon, "entry_frontend": INDEX, "permissions": {},
    }  # fmt: skip
    files: Files = {}
    write_description(files, data)
    for language in languages:
        write_words(files, f"locales/{language}.json", {})
    return weave(files, design)


def id_for(name: str) -> str:
    """A short name out of letters that every addon id can have."""
    import unicodedata

    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    found = re.sub(r"[^a-z0-9]+", "-", plain).strip("-").lstrip("0123456789-")[:28].rstrip("-")
    return found if len(found) > 1 else "my-addon"
