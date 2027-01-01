# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What somebody arranged in the visual builder: tables, pages, their parts, and what buttons do.

A design is a list of plain values in ``ui/design.js``, so people can also read and change it as code. Nothing in it is ever
run. ``SHAPES`` and ``ACTIONS`` say everything that it can have, and the page gets them from here, too.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Any, NoReturn
from urllib.parse import urlsplit

from veil.addons.creator.formulas import check_formula
from veil.core.errors import Problem
from veil.core.i18n import t

MAX_DESIGN = 600_000
MAX_TABLES, MAX_FIELDS, MAX_PAGES, MAX_PARTS, MAX_ACTIONS, MAX_DEEP = 20, 30, 20, 300, 12, 4
NAME = re.compile(r"[a-z][a-z0-9_]{0,39}")
FUNCTION = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,39}")
FIELD_KINDS = (
    "text",
    "long",
    "number",
    "date",
    "switch",
    "choice",
    "formula",
)  # A formula is worked out, and never saved.
HEAD = "// Written by the Addon Creator of Veil: what the pages show. You can change it here, too.\nexport default "
_RESERVED = {"id", "made"}  # Every table has them.

# The kind of each value: text has free words, line a short one, and the rest are names, choices and lists.
_FILTER = {"filter": "filter"}
_LIST = {
    "table": "table", "title": "field", "details": "fields", "sort": "field", "order": ("down", "up"), **_FILTER,
    "most": "number", "search": "flag", "speech": "flag", "filters": "fields", "change": "flag", "remove": "flag", "buttons": "buttons", "empty": "line",
}  # fmt: skip
SHAPES: dict[str, dict[str, Any]] = {
    "heading": {"text": "line"},
    "text": {"text": "text"},
    "line": {},
    "card": {"title": "line", "parts": "parts"},
    "row": {"parts": "parts"},
    "fold": {"title": "line", "parts": "parts"},
    "button": {"label": "line", "icon": "icon", "look": ("plain", "primary", "quiet", "danger"), "actions": "actions"},
    "input": {"name": "name", "label": "line", "input": ("text", "long", "number", "date", "switch", "choice", "slider"), "help": "line", "value": "value",
              "choices": "lines", "min": "number", "max": "number", "step": "number", "speech": "flag"},
    "form": {"table": "table", "label": "line"},
    "list": {**_LIST, "tick": "field", "look": ("rows", "cards", "wide")},
    "table": {name: kind for name, kind in _LIST.items() if name != "title"},
    "number": {"label": "line", "table": "table", "of": ("count", "sum", "average", "highest", "lowest", "streak"), "field": "field", "unit": "line", "trend": "field", **_FILTER},
    "chart": {"label": "line", "table": "table", "by": "field", "of": ("count", "sum"), "field": "field", "look": ("columns", "line", "spark"), **_FILTER},
    "result": {"label": "line", "formula": "formula", "unit": "line"},
    "calendar": {"table": "table", "day": "field", "title": "field", "details": "fields", "change": "flag", "remove": "flag"},
    "quiz": {"table": "table", "front": "field", "back": "field", "level": "field", "due": "field", "empty": "line"},
    "picture": {"file": "file", "about": "line"},
    "files": {"label": "line", "kinds": "kinds", "empty": "line", "take": "flag", "offer": "flag", "look": ("rows", "tiles")},
    "own": {"run": "function"},
}  # fmt: skip
for _shape in SHAPES.values():  # Every part can depend on what is in a field, or in a table.
    _shape["when"] = "when"
_WHEN = {
    "name": "name",
    "table": "table",
    "how": ("is", "not", "more", "less", "filled", "empty"),
    "value": "line",
}
ACTIONS: dict[str, dict[str, Any]] = {
    "say": {"text": "line"},
    "ask": {"text": "line"},
    "go": {"page": "page"},
    "dialog": {"page": "page"},
    "close": {},
    "link": {"url": "line"},
    "copy": {"text": "text"},
    "set": {"into": "name", "value": "text"},
    "reshape": {"from": "name", "how": ("upper", "lower", "title", "tidy", "sort", "unique", "reverse"), "into": "name"},
    "clear": {},
    "add": {"table": "table", "entry": "entry"},
    "update": {"table": "table", "entry": "entry"},
    "delete": {"table": "table"},
    "empty": {"table": "table"},
    "share": {"table": "table", "text": "text", "file": "name"},
    "notify": {"title": "line", "text": "line"},
    "fetch": {"url": "line", "path": "line", "into": "name"},
    "load": {"url": "line", "path": "line", "table": "table", "entry": "entry", "key": "field"},
    "model": {"text": "text", "system": "text", "into": "name", "table": "table", "asked": "field", "answered": "field"},
    "card": {"front": "text", "back": "text"},
    "program": {"run": "function", "into": "name"},
    "task": {"run": "function", "into": "name"},
    "own": {"run": "function"},
}  # fmt: skip
# What people see, so these words are translated.
_WORDS = {"text", "line", "lines"}
_NOT_SEEN = {("link", "url"), ("fetch", "url"), ("fetch", "path"), ("load", "url"), ("load", "path")}
KINDS = ("image", "video", "audio", "text", "deck", "book", "subtitle")


class DesignError(Problem):
    """The design cannot be shown in the builder. The text says where the mistake is."""

    line = 0


@dataclass(frozen=True)
class Flaw:
    """Something that will not work. ``page`` and ``part`` lead there, such as ``home`` and ``2.0``."""

    text: str
    page: str = ""
    part: str = ""


def _wrong(place: str, text: str) -> NoReturn:
    raise DesignError(t("The design is wrong at “{place}”: {text}", place=place, text=text))


def read_design(text: str) -> dict[str, Any]:
    """Read ``ui/design.js``. Only plain values count, because nothing of it is run here."""
    if len(text) > MAX_DESIGN:
        raise DesignError("This design is too large.")
    start = re.match(r"(?:\s*//[^\n]*\n)*\s*export\s+default\s+", text)
    if start is None:
        raise DesignError("The design has to begin with “export default”.")
    body = text[start.end() :].strip().removesuffix(";")
    try:
        data = json.loads(body)
    except json.JSONDecodeError as exc:
        line = text[: text.find(body) + exc.pos].count("\n") + 1
        wrong = DesignError(t("The design cannot be read at line {line}. It may only have plain values, such as \"text\", 5 and true.", line=line))  # fmt: skip
        wrong.line = line
        raise wrong from exc
    except RecursionError as exc:
        raise DesignError("This design is too large.") from exc
    return check_design(data)


def write_design(design: Mapping[str, Any]) -> str:
    return f"{HEAD}{json.dumps(design, indent=2, ensure_ascii=False)};\n"


def check_design(data: object) -> dict[str, Any]:
    """Return the design in one clean form, or say what is wrong with it."""
    item = _object(data, {"version", "tables", "pages"}, "design")
    if item.get("version", 1) != 1:
        raise DesignError("This design was made with a newer version of Veil.")
    tables = [_table(entry) for entry in _list(item.get("tables", []), "tables", MAX_TABLES)]
    _once([table["id"] for table in tables], "tables")
    count = [0]
    pages = [_page(entry, count) for entry in _list(item.get("pages"), "pages", MAX_PAGES)]
    if not pages:
        _wrong("pages", t("there has to be at least one page."))
    _once([page["id"] for page in pages], "pages")
    return {"version": 1, "tables": tables, "pages": pages}


def _object(data: object, known: set[str], place: str) -> dict[str, Any]:
    if not isinstance(data, dict):
        _wrong(place, t("use an object in curly brackets."))
    if unknown := sorted(str(name)[:40] for name in set(data) - known):
        _wrong(place, t("“{name}” does not exist here.", name=unknown[0]))
    return data


def _list(data: object, place: str, most: int) -> list[Any]:
    if not isinstance(data, list) or len(data) > most:
        _wrong(place, t("use a list with up to {most} entries.", most=most))
    return data


def _once(names: list[str], place: str) -> None:
    if len(set(names)) != len(names):
        _wrong(place, t("two of them have the same name."))


def _words(data: object, place: str, most: int = 200) -> str:
    if not isinstance(data, str) or len(data) > most:
        _wrong(place, t("use a text with up to {most} characters.", most=most))
    return data


def _name(data: object, place: str, rule: re.Pattern[str] = NAME) -> str:
    if not isinstance(data, str) or not rule.fullmatch(data):
        _wrong(place, t("use small letters, digits and _, and begin with a letter."))
    return data


def _number(data: object, place: str) -> float | int:
    if isinstance(data, bool) or not isinstance(data, int | float) or not -1e15 < data < 1e15:
        _wrong(place, t("use a number."))
    return data


def _table(data: object) -> dict[str, Any]:
    item = _object(data, {"id", "label", "fields"}, "tables")
    name = _name(item.get("id"), "tables")
    fields = []
    for entry in _list(item.get("fields"), name, MAX_FIELDS):
        field = _object(entry, {"id", "label", "kind", "needed", "help", "unit", "choices", "value", "min", "max", "formula"}, name)  # fmt: skip
        kind = field.get("kind")
        made: dict[str, Any] = {
            "id": _name(field.get("id"), name),
            "label": _words(field.get("label"), name),
            "kind": kind,
        }
        if kind not in FIELD_KINDS:
            _wrong(name, t("use one of: {names}.", names=", ".join(FIELD_KINDS)))
        if made["id"] in _RESERVED:
            _wrong(name, t("“{name}” is a name that Veil uses itself.", name=made["id"]))
        made |= _values({key: value for key, value in field.items() if key not in made}, {
            "needed": "flag", "help": "line", "unit": "line", "choices": "lines", "value": "value", "min": "number", "max": "number", "formula": "formula",
        }, name)  # fmt: skip
        fields.append(made)
    if all(field["kind"] == "formula" for field in fields):
        _wrong(name, t("a table needs at least one field."))
    _once([field["id"] for field in fields], name)
    return {"id": name, "label": _words(item.get("label"), name), "fields": fields}


def _page(data: object, count: list[int]) -> dict[str, Any]:
    item = _object(data, {"id", "title", "tab", "parts"}, "pages")
    name = _name(item.get("id"), "pages")
    page: dict[str, Any] = {"id": name, "title": _words(item.get("title"), name), "parts": _parts(item.get("parts", []), name, count, 1)}  # fmt: skip
    if item.get("tab") is False:
        page["tab"] = False
    return page


def _parts(data: object, place: str, count: list[int], deep: int) -> list[dict[str, Any]]:
    if deep > MAX_DEEP:
        _wrong(place, t("there are too many cards in each other."))
    made = []
    for index, entry in enumerate(_list(data, place, MAX_PARTS)):
        here = f"{place}.{index}"
        count[0] += 1
        if count[0] > MAX_PARTS:
            _wrong(place, t("use a list with up to {most} entries.", most=MAX_PARTS))
        kind = entry.get("kind") if isinstance(entry, dict) else None
        if not isinstance(kind, str) or kind not in SHAPES:
            _wrong(here, t("use one of: {names}.", names=", ".join(SHAPES)))
        shape = SHAPES[kind]
        item = _object(entry, {"kind", *shape}, here)
        inside = {"parts": _parts(item.get("parts", []), here, count, deep + 1)} if "parts" in shape else {}
        rest = {name: value for name, value in item.items() if name not in {"kind", "parts"}}
        made.append({"kind": kind, **_values(rest, shape, here), **inside})
    return made


def _values(data: Mapping[str, Any], shape: Mapping[str, Any], place: str) -> dict[str, Any]:
    return {name: _value(value, shape[name], f"{place}.{name}") for name, value in data.items()}


def _value(value: Any, kind: Any, place: str) -> Any:
    if isinstance(kind, tuple):
        if value not in kind:
            _wrong(place, t("use one of: {names}.", names=", ".join(kind)))
        return value
    match kind:
        case "text":
            return _words(value, place, 20_000)
        case "line":
            return _words(value, place, 1000)
        case "lines":
            found = [_words(entry, place, 100) for entry in _list(value, place, 50)]
            _once(found, place)
            return found
        case "flag":
            if not isinstance(value, bool):
                _wrong(place, t("use true or false."))
            return value
        case "number":
            return _number(value, place)
        case "value":
            return _words(value, place, 1000) if isinstance(value, str) else _number(value, place)
        case "function":
            return _name(value, place, FUNCTION)
        case "name" | "table" | "field" | "page":
            return _name(value, place) if value else ""
        case "fields":
            return [_name(entry, place) for entry in _list(value, place, MAX_FIELDS)]
        case "icon":
            return _name(value, place, re.compile(r"[a-z0-9-]{1,40}")) if value else ""
        case "file":
            return _name(value, place, re.compile(r"(?!/|.*\.\.)[\w./ -]{1,200}")) if value else ""
        case "kinds":
            return [_value(entry, KINDS, place) for entry in _list(value, place, len(KINDS))]
        case "formula":
            return _words(value, place, 500)
        case "when":
            return _values(_object(value, set(_WHEN), place), _WHEN, place)
        case "filter":
            item = _object(value, {"field", "how", "value"}, place)
            return _values(
                item, {"field": "field", "how": ("is", "not", "more", "less"), "value": "line"}, place
            )
        case "entry":
            if not isinstance(value, dict) or len(value) > MAX_FIELDS:
                _wrong(place, t("use an object in curly brackets."))
            return {_name(key, place): _words(text, place, 20_000) for key, text in value.items()}
        case "buttons":
            return [_values(_object(entry, {"label", "icon", "actions"}, place), {"label": "line", "icon": "icon", "actions": "actions"}, place) for entry in _list(value, place, 6)]  # fmt: skip
        case "actions":
            return [_action(entry, place) for entry in _list(value, place, MAX_ACTIONS)]
    raise AssertionError(kind)


def _action(data: object, place: str) -> dict[str, Any]:
    do = data.get("do") if isinstance(data, dict) else None
    if not isinstance(do, str) or do not in ACTIONS:
        _wrong(place, t("use one of: {names}.", names=", ".join(ACTIONS)))
    item = _object(data, {"do", *ACTIONS[do]}, place)
    return {
        "do": do,
        **_values({name: value for name, value in item.items() if name != "do"}, ACTIONS[do], place),
    }


# --- What is in a design ---


def each_part(design: Mapping[str, Any]) -> Iterator[tuple[str, str, dict[str, Any]]]:
    """All parts with the page and the place where they are."""

    def walk(page: str, parts: list[dict[str, Any]], place: str) -> Iterator[tuple[str, str, dict[str, Any]]]:
        for index, part in enumerate(parts):
            yield page, f"{place}{index}", part
            yield from walk(page, part.get("parts", []), f"{place}{index}.")

    for page in design["pages"]:
        yield from walk(page["id"], page["parts"], "")


def actions_of(part: Mapping[str, Any]) -> Iterator[dict[str, Any]]:
    yield from part.get("actions", [])
    for button in part.get("buttons", []):
        yield from button.get("actions", [])


def texts_of(design: Mapping[str, Any]) -> list[str]:
    """Everything that people read on the pages, once each, in the order of the pages."""
    found: dict[str, None] = {}

    def take(owner: str, item: Mapping[str, Any], shape: Mapping[str, Any]) -> None:
        for name, kind in shape.items():
            value = item.get(name)
            if isinstance(kind, tuple) or kind not in _WORDS or (owner, name) in _NOT_SEEN or not value:
                continue
            for text in value if isinstance(value, list) else [value]:
                found.setdefault(text)

    for page in design["pages"]:
        found.setdefault(page["title"])
    for _, _, part in each_part(design):
        take(part["kind"], part, SHAPES[part["kind"]])
        for button in part.get("buttons", []):
            found.setdefault(button.get("label", ""))
        for action in actions_of(part):
            take(action["do"], action, ACTIONS[action["do"]])
    for table in design["tables"]:
        found.setdefault(table["label"])
        for field in table["fields"]:
            take("field", field, {"label": "line", "help": "line", "unit": "line", "choices": "lines"})
    # A text that is only a placeholder, such as {title}, is the same in every language.
    return [text for text in found if re.sub(r"\{\w+\}", "", text).strip()]


def host_of(url: str) -> str:
    """The server of an address, or nothing if that is not fixed."""
    try:
        address = urlsplit(url)
        host = address.hostname or ""
    except ValueError:
        return ""
    return (
        host
        if address.scheme == "https" and re.fullmatch(r"(?:[a-z0-9][a-z0-9-]*\.)+[a-z][a-z0-9-]+", host)
        else ""
    )


_DAYS = {"calendar": "day", "quiz": "due", "number": "trend"}


def _kind_of(tables: Mapping[str, Mapping[str, Any]], part: Mapping[str, Any], name: str) -> str:
    """The kind of the field that a part uses for something, or nothing if there is none."""
    return str(tables.get(part.get("table", ""), {}).get(part.get(name, ""), {}).get("kind", ""))


def _unclear(kind: str, value: Any, names: set[Any], tables: Mapping[str, Any]) -> str:
    """What is wrong with a formula of a page, or with the rule that says when a part is shown."""
    if kind == "formula":
        return check_formula(value or "", {name for name in names if name}, page=True)
    if value and value.get("table"):
        return "" if value["table"] in tables else t("Choose a table.")
    if value and value.get("name") not in names:
        return t("Choose a field that decides whether this is shown.")
    return ""


def flaws(design: Mapping[str, Any], files: Mapping[str, Any]) -> list[Flaw]:
    """Everything that is well written but will not do anything."""
    tables = {table["id"]: {field["id"]: field for field in table["fields"]} for table in design["tables"]}
    pages = {page["id"] for page in design["pages"]}
    found: list[Flaw] = []
    names = {part.get("name") for _, _, part in each_part(design) if part["kind"] == "input"}

    for table in design["tables"]:
        stored = {field["id"] for field in table["fields"] if field["kind"] != "formula"}
        for field in table["fields"]:
            if field["kind"] == "formula" and (problem := check_formula(field.get("formula", ""), stored)):
                found.append(Flaw(f"{field['label']}: {problem}"))

    def say(text: str, page: str, place: str) -> None:
        found.append(Flaw(text, page, place))

    def look(item: Mapping[str, Any], shape: Mapping[str, Any], page: str, place: str) -> None:
        table = tables.get(item.get("table", ""))
        for name, kind in shape.items():
            value = item.get(name)
            if kind == "table" and value not in tables and not (not value and "text" in shape):
                say(t("Choose a table."), page, place)
            elif kind == "field" and value and table is not None and value not in table:
                say(t("The field “{name}” is no longer there.", name=value), page, place)
            elif kind == "fields" and table is not None and (gone := [one for one in value or [] if one not in table]):  # fmt: skip
                say(t("The field “{name}” is no longer there.", name=gone[0]), page, place)
            elif kind in {"formula", "when"} and (problem := _unclear(kind, value, names, tables)):
                say(problem, page, place)
            elif kind == "page" and value not in pages:
                say(t("Choose a page."), page, place)
            elif kind == "function" and not value:
                say(t("Choose what it runs."), page, place)
            elif kind == "file" and f"ui/{value}" not in files:
                say(t("Choose a picture."), page, place)
            elif kind == "name" and name in {"into", "from"} and value and value not in names:
                say(t("There is no field with the name “{name}” for the answer.", name=value), page, place)

    for page, place, part in each_part(design):
        look(part, SHAPES[part["kind"]], page, place)
        if part["kind"] == "button" and not part.get("actions"):
            say(t("This button does nothing yet."), page, place)
        if part["kind"] in {"button", "input"} and not part.get("label", "").strip():
            say(t("This needs a label, also for people who hear the page."), page, place)
        if part["kind"] == "input" and not part.get("name"):
            say(t("This field needs a name, so that others can use what is in it."), page, place)
        if part["kind"] == "picture" and not part.get("about", "").strip():
            say(t("Describe this picture for people who cannot see it."), page, place)
        if part["kind"] == "chart" and not part.get("by"):
            say(t("Choose what the chart shows next to each other."), page, place)
        if part["kind"] in _DAYS and _kind_of(tables, part, _DAYS[part["kind"]]) not in {"date", ""}:
            say(t("Choose a field with a day."), page, place)
        if part["kind"] == "number" and part.get("of") == "streak" and _kind_of(tables, part, "field") not in {"date", ""}:  # fmt: skip
            say(t("Choose a field with a day."), page, place)
        if part["kind"] == "quiz" and not all(part.get(name) for name in ("front", "back", "level", "due")):
            say(t("Choose the question, the answer, the level and the next day."), page, place)
        if part["kind"] == "calendar" and not part.get("day"):
            say(t("Choose a field with a day."), page, place)
        if part["kind"] == "number" and part.get("of", "count") != "count" and not part.get("field"):
            say(t("Choose the field for this number."), page, place)
        for action in actions_of(part):
            look(action, ACTIONS[action["do"]], page, place)
            if action["do"] in {"fetch", "load"} and not host_of(action.get("url", "")):
                say(
                    t("Write an address that begins with https:// and names the website itself."), page, place
                )
            if action["do"] in {"update", "delete"} and part["kind"] not in {"list", "table"}:
                say(t("Only a button next to an entry can change or delete that entry."), page, place)
    return found
