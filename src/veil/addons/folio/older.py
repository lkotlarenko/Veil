# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Descriptions of older extensions, which lists for Rakuyomi still offer, in the words of the newer ones.

Nothing is checked here. What comes out goes through the same checks as every other description. The names that
filters get here are read again in ``host/older.js``.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from typing import Any

MOST = 3000
_OLD_FILTERS = {"title", "author", "group", "genre"}


def is_older(source: Mapping[str, Any], filters: object) -> bool:
    """Tell whether an extension is described like before version 0.7 of Aidoku."""
    info = source.get("info")
    if not isinstance(info, dict) or "languages" in info or "config" in source:
        return False
    return (
        "lang" in info or "nsfw" in info or any(item.get("type") in _OLD_FILTERS for item in _dicts(filters))
    )


def renewed(source: Mapping[str, Any], filters: object, settings: object) -> tuple[dict[str, Any], Any, Any]:
    """Return the description, the filters and the settings like those of a newer extension."""
    info = dict(source["info"])
    codes = [item.get("code") for item in _dicts(source.get("languages"))]
    own = [info["lang"]] if info.get("lang") not in (None, "", "multi") else []
    info |= {"languages": codes or own, "contentRating": info.get("nsfw", info.get("contentRating"))}
    if codes and "languageSelectType" in source:
        choose = source["languageSelectType"]
    else:
        choose = "multi" if len(codes) > 1 else ""
    renewed_source = {
        "info": info,
        "listings": [{"name": item.get("name"), "id": item.get("name")} for item in _dicts(source.get("listings"))],
        "config": {"languageSelectType": choose},
    }  # fmt: skip
    return renewed_source, list(_filters(filters)), _settings(settings)


def _dicts(value: object) -> list[dict[str, Any]]:
    return [item for item in value[:MOST] if isinstance(item, dict)] if isinstance(value, list) else []


def _filters(value: object, group: str = "") -> Iterator[dict[str, Any]]:
    genres = []
    for item in _dicts(value):
        name = str(item.get("name") or "")
        match item.get("type"):
            case "author":
                yield {"type": "text", "id": "author", "title": name or "Author"}
            case "text":
                yield {"type": "text", "id": f"text:{name}", "title": name}
            case "select":
                options = item.get("options")
                count = len(options) if isinstance(options, list) else 0
                yield {
                    "type": "select", "id": f"select:{name}", "title": name, "options": options,
                    "ids": [str(at) for at in range(min(count, MOST))], "default": str(item.get("default") or 0),
                }  # fmt: skip
            case "sort":
                yield {
                    "type": "sort", "id": f"sort:{name}", "title": name, "options": item.get("options"),
                    "canAscend": item.get("canAscend") is True, "default": item.get("default") or {"index": 0},
                }  # fmt: skip
            case "check":
                yield {
                    "type": "check", "id": f"check:{name}", "title": group, "name": name,
                    "canExclude": item.get("canExclude") is True, "default": item.get("default"),
                }  # fmt: skip
            case "genre" if name:
                genres.append(item)
            case "group" if not group:
                yield from _filters(item.get("filters"), name or "Genres")
            case _:
                pass  # The words of a search are always there. A kind that is not known is left out.
    if genres:
        # Single buttons for every genre would fill many screens.
        yield {
            "type": "multi-select", "id": f"genres:{group}", "title": group or "Genres", "isGenre": True,
            "canExclude": any(item.get("canExclude") is True for item in genres),
            "options": [item["name"] for item in genres],
            "ids": [f"{item['name']}\x1f{item.get('id') or ''}" for item in genres],
        }  # fmt: skip


def _settings(value: object, depth: int = 0) -> list[dict[str, Any]]:
    found = []
    for item in _dicts(value) if depth < 5 else []:
        new = dict(item)
        if item.get("type") == "segment" and "options" not in item:
            new["options"] = item.get("titles") or item.get("values")
        if "items" in item:
            new["items"] = _settings(item["items"], depth + 1)
        found.append(new)
    return found
