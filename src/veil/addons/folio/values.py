# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Settings of extensions: every value has a kind, and only values that the extension described are taken."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from veil.addons.folio import packages
from veil.core.amounts import is_number
from veil.core.errors import Problem
from veil.core.i18n import t

MAX_VALUE = 20_000


def all_values(about: Mapping[str, Any], saved: Mapping[str, Any]) -> dict[str, Any]:
    """Return all values that an extension can read: the standard ones, and over them what was saved."""
    found = {item["key"]: value for item in packages.flat(about["settings"]) if (value := standard(item))}
    languages = about["languages"]
    if languages:
        chosen = languages[:1] if about["choose"] == "single" else languages
        found |= {"languages": ["texts", chosen], "language": ["text", chosen[0]]}
    if about["urls"]:
        found["url"] = ["text", about["urls"][0]]
    return {**found, **saved}


def is_value(value: object) -> bool:
    kinds = {"data": str, "bool": bool, "int": int, "float": int | float, "text": str, "texts": list}
    return isinstance(value, list) and len(value) == 2 and isinstance(value[0], str) and value[0] in kinds and (
        isinstance(value[1], kinds[value[0]])
    )  # fmt: skip


def standard(item: Mapping[str, Any]) -> list[Any] | None:
    """Return the first value of a setting in the way that extensions read it."""
    default = item.get("default")
    if default is None:
        return None
    match item["type"]:
        case "switch":
            return ["bool", default]
        case "segment":
            return ["int", default]
        case "stepper":
            return ["int", int(default)] if float(default).is_integer() else ["float", default]
        case "multi-select" | "editable-list":
            return ["texts", default]
        case "select" | "text":
            return ["text", default]
    return None


def checked(item: Mapping[str, Any], value: Any) -> list[Any] | None:
    """Return a value as extensions read it. Nothing means the standard one."""
    kind = item["type"]
    known = [option["id"] for option in item.get("options") or ()]
    wrong = Problem(t("{title}: choose one of the options.", title=item["title"] or t("This setting")))
    if value is None:
        return None
    if kind == "switch":
        if not isinstance(value, bool):
            raise wrong
        return ["bool", value]
    if kind == "segment":
        if type(value) is not int or not 0 <= value < len(known):
            raise wrong
        return ["int", value]
    if kind == "stepper":
        if not is_number(value) or not item["min"] <= value <= item["max"]:
            raise Problem(
                t(
                    "{title}: enter a number from {min} to {max}.",
                    title=item["title"],
                    min=format(item["min"], "g"),
                    max=format(item["max"], "g"),
                )
            )
        return ["int", int(value)] if float(value).is_integer() else ["float", value]
    if kind in {"multi-select", "editable-list"}:
        if not isinstance(value, list) or len(value) > 500 or not all(isinstance(part, str) and len(part) <= packages.MAX_TEXT for part in value):  # fmt: skip
            raise wrong
        if kind == "multi-select" and not set(value) <= set(known):
            raise wrong
        return ["texts", list(dict.fromkeys(value))]
    if not isinstance(value, str) or len(value) > MAX_VALUE or (kind == "select" and value not in known):
        raise wrong
    return ["text", value]


def own_settings(about: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The choice of a language and an address, which Folio itself adds if the extension wants that."""
    first: list[dict[str, Any]] = []
    plain = {"notification": "", "requires": "", "requires_not": ""}
    languages = [{"id": name, "name": name} for name in about["languages"]]
    if about["choose"] == "single" or (len(languages) > 1 and about["choose"]):
        kind = "select" if about["choose"] == "single" else "multi-select"
        key = "language" if kind == "select" else "languages"
        first.append({**plain, "type": kind, "key": key, "title": t("Language"), "options": languages, "language": True,
                      "default": about["languages"][0] if kind == "select" else about["languages"]})  # fmt: skip
    if len(about["urls"]) > 1:
        options = [{"id": url, "name": url.partition("://")[2].strip("/")} for url in about["urls"]]
        first.append({**plain, "type": "select", "key": "url", "title": t("Address of the site"), "options": options, "default": about["urls"][0]})  # fmt: skip
    return first


def with_values(items: Sequence[Mapping[str, Any]], saved: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Add the present values to settings. Passwords are left out."""
    found = []
    for item in items:
        if "items" in item:
            found.append({**item, "items": with_values(item["items"], saved)})
            continue
        shown = dict(item)
        if item["type"] == "login":
            shown["value"] = item["key"] in saved
        elif item.get("secret"):
            shown["value"], shown["set"] = "", bool(saved.get(item["key"], ["", ""])[1])
        elif item["type"] not in {"button", "link"}:
            value = saved.get(item["key"])
            shown["value"] = value[1] if value else item.get("default")
        found.append(shown)
    return found
