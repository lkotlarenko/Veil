# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Reads the packages of extensions (.aix), and brings what is in them into one clean form.

Packages come from strangers. Only the parts named here are used, and every text, number and list in them
is checked and limited, whether it is in a file or an extension makes it while it runs.
"""

from __future__ import annotations

import json
import math
import re
import shutil
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from veil.core.errors import Problem
from veil.core.i18n import N
from veil.security.unpack import BadArchive, unpack_zip

MAX_PACKAGE = 40 * 1024**2
MAX_FILES = 40
MAX_UNPACKED = 80 * 1024**2
MAX_JSON = 2 * 1024**2
MAX_WASM = 40 * 1024**2
MAX_ICON = 4 * 1024**2
MAX_OPTIONS = 3000
MAX_FILTERS = 100
MAX_LISTINGS = 100
MAX_SETTINGS = 300
MAX_DEPTH = 4
MAX_TEXT = 300
MAX_LONG = 2000
APP = (0, 9)  # The version of Aidoku whose interface Folio has.
RATINGS = (0, 1, 2)  # Safe, partly for adults, only for adults.
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}")
_LANGUAGE = re.compile(r"[A-Za-z]{2,8}(-[A-Za-z0-9]{1,8}){0,3}")
DAMAGED = N("This file is damaged or not an extension.")
NEWER = N("This extension needs a newer version of its interface than Folio has.")
OLDER = N("This extension was made for an old version of Aidoku. Look for a newer one.")


@dataclass(frozen=True)
class Package:
    id: str
    name: str
    version: int
    about: dict[str, Any]
    wasm: bytes
    icon: Path | None


def is_id(value: object) -> bool:
    """Tell whether an extension may have this id. It never becomes a part of a path."""
    return isinstance(value, str) and _ID.fullmatch(value) is not None


def text(value: object, limit: int = MAX_TEXT) -> str:
    return "".join(sign for sign in value[:limit] if sign >= " " or sign == "\n").strip() if isinstance(value, str) else ""  # fmt: skip


def web_address(value: object) -> str:
    """Return an address on the internet, or nothing."""
    found = text(value, 2000)
    return found if re.match(r"https?://[^/\s]", found, re.IGNORECASE) else ""


def languages(value: object) -> list[str]:
    found = value if isinstance(value, list) else [value]
    kept = [item for item in found[:200] if isinstance(item, str) and _LANGUAGE.fullmatch(item)]
    return list(dict.fromkeys(kept))


def _texts(value: object, limit: int = MAX_OPTIONS) -> list[str]:
    return (
        [item[:MAX_TEXT] for item in value[:limit] if isinstance(item, str)]
        if isinstance(value, list)
        else []
    )


def _number(value: object) -> float | None:
    good = (
        isinstance(value, int | float)
        and not isinstance(value, bool)
        and math.isfinite(value)
        and abs(value) < 1e12
    )
    return value if good else None  # type: ignore[return-value]


def _dicts(value: object, limit: int) -> list[dict[str, Any]]:
    return [item for item in value[:limit] if isinstance(item, dict)] if isinstance(value, list) else []


def fitting(info: Mapping[str, Any]) -> str:
    """Return why an extension cannot be used here, or nothing."""
    if _version(info.get("minAppVersion"), (0, 0)) > APP:
        return NEWER
    if _version(info.get("maxAppVersion"), APP) < (0, 8):
        return OLDER
    return ""


def _version(value: object, otherwise: tuple[int, int]) -> tuple[int, int]:
    found = re.match(r"(\d{1,4})(?:\.(\d{1,4}))?", value) if isinstance(value, str) else None
    return (int(found[1]), int(found[2] or 0)) if found else otherwise


# --- Packages ---


def read_package(file: Path, folder: Path, check: Callable[[], None] = lambda: None) -> Package:
    """Unpack a package into ``folder``, which must be new, and read it. Raises a Problem for people."""
    if file.stat().st_size > MAX_PACKAGE:
        raise Problem("This extension is too large.")
    try:
        unpack_zip(file, folder, check, most=MAX_FILES, room=MAX_UNPACKED)
        source = _json(folder / "Payload" / "source.json")
        wasm = _part(folder / "Payload" / "main.wasm", MAX_WASM)
        info = source.get("info") if isinstance(source, dict) else None
        if not isinstance(info, dict) or not isinstance(source, dict):
            raise ValueError("There is no description.")
        identity, name, version = info.get("id"), text(info.get("name"), 100), info.get("version")
        if not is_id(identity) or not name or type(version) is not int or not 0 <= version < 2**31:
            raise ValueError("The description is not complete.")
        if not wasm.startswith(b"\0asm"):
            raise ValueError("There is no program.")
        filters, settings = (
            _optional(folder / "Payload" / f"{part}.json") for part in ("filters", "settings")
        )
    except (BadArchive, OSError, ValueError, RecursionError) as exc:
        shutil.rmtree(folder, ignore_errors=True)
        raise Problem(DAMAGED) from exc
    if reason := fitting(info):
        shutil.rmtree(folder, ignore_errors=True)
        raise Problem(reason)
    config = source.get("config") if isinstance(source.get("config"), dict) else {}
    assert isinstance(config, dict)  # noqa: S101
    first = web_address(info.get("url"))
    urls = list(dict.fromkeys(filter(None, (first, *map(web_address, _texts(info.get("urls"), 50))))))
    breaking = config.get("breakingChangeVersion")
    rating = info.get("contentRating")
    about = {
        "languages": languages(info.get("languages") or info.get("lang")),
        "rating": rating if rating in RATINGS else 0,
        "url": urls[0] if urls else "", "urls": urls if config.get("allowsBaseUrlSelect") is True else [],
        "choose": config.get("languageSelectType") if config.get("languageSelectType") in {"single", "multi"} else "",
        "breaking": breaking if type(breaking) is int else 0,
        "hides_filters": config.get("hidesFiltersWhileSearching") is True,
        "listings": clean_listings(source.get("listings")),
        "filters": clean_filters(filters), "settings": clean_settings(settings),
    }  # fmt: skip
    icon = folder / "Payload" / "icon.png"
    return Package(str(identity), name, version, about, wasm, icon if icon.is_file() and icon.stat().st_size <= MAX_ICON else None)  # fmt: skip


def _part(path: Path, limit: int) -> bytes:
    if path.stat().st_size > limit:
        raise ValueError("This part is too large.")
    return path.read_bytes()


def _json(path: Path) -> Any:
    return json.loads(_part(path, MAX_JSON))


def _optional(path: Path) -> Any:
    return _json(path) if path.is_file() else []


# --- What people can choose ---


def clean_listings(value: object) -> list[dict[str, Any]]:
    """Lists of a site, such as "New"."""
    found = []
    for item in _dicts(value, MAX_LISTINGS):
        name = text(item.get("name"), 100)
        identity = str(item.get("id") or name)[:MAX_TEXT]
        kind = item.get("kind")
        if name:
            found.append({"id": identity, "name": name, "kind": 1 if kind in {1, "list"} else 0})
    return found


def _options(item: Mapping[str, Any]) -> list[dict[str, str]]:
    names, ids = _texts(item.get("options")), _texts(item.get("ids"))
    return [{"id": ids[at] if at < len(ids) else name, "name": name} for at, name in enumerate(names)]


def clean_filters(value: object) -> list[dict[str, Any]]:
    """What a search can be narrowed down with."""
    found: list[dict[str, Any]] = []
    for item in _dicts(value, MAX_FILTERS):
        kind, title = item.get("type"), text(item.get("title"), 100)
        base = {"type": kind, "id": str(item.get("id") or title or kind)[:MAX_TEXT], "title": title}
        match kind:
            case "text":
                found.append({**base, "placeholder": text(item.get("placeholder"), 100)})
            case "sort":
                chosen = item.get("default") if isinstance(item.get("default"), dict) else {}
                assert isinstance(chosen, dict)  # noqa: S101
                options = _texts(item.get("options"))
                index = chosen.get("index")
                if options:
                    found.append({
                        **base, "options": options, "turns": item.get("canAscend") is not False,
                        "index": index if type(index) is int and 0 <= index < len(options) else 0,
                        "ascending": chosen.get("ascending") is True, "chosen": bool(chosen),
                    })  # fmt: skip
            case "check":
                name = text(item.get("name"), 100) or title
                state = item.get("default")
                found.append({
                    **base, "name": name, "excludes": item.get("canExclude") is True,
                    "value": {True: 1, False: -1}.get(state, 0) if isinstance(state, bool) else 0,
                })  # fmt: skip
            case "select":
                options_ = _options(item)
                chosen_ = item.get("default")
                if options_:
                    known = {option["id"] for option in options_}
                    found.append({**base, "options": options_, "genre": item.get("isGenre") is True,
                                  "value": chosen_ if chosen_ in known else options_[0]["id"]})  # fmt: skip
            case "multi-select":
                if options_ := _options(item):
                    found.append({
                        **base, "options": options_, "excludes": item.get("canExclude") is True, "genre": item.get("isGenre") is True,
                        "included": _texts(item.get("defaultIncluded")), "excluded": _texts(item.get("defaultExcluded")),
                    })  # fmt: skip
            case "range":
                found.append({**base, "min": _number(item.get("min")), "max": _number(item.get("max")),
                              "decimal": item.get("decimal") is True})  # fmt: skip
            case "note":
                found.append({**base, "text": text(item.get("text"), MAX_LONG)})
            case _:
                pass  # A kind of a later version.
    return found


def clean_settings(value: object, depth: int = 0) -> list[dict[str, Any]]:
    """The settings of an extension. Groups and pages have more of them in ``items``."""
    found: list[dict[str, Any]] = []
    for item in _dicts(value, MAX_SETTINGS) if depth < MAX_DEPTH else []:
        kind = item.get("type")
        base: dict[str, Any] = {
            "type": kind, "key": str(item.get("key") or "")[:MAX_TEXT], "title": text(item.get("title"), 200),
            "notification": str(item.get("notification") or "")[:MAX_TEXT],
            "requires": str(item.get("requires") or "")[:MAX_TEXT], "requires_not": str(item.get("requiresFalse") or "")[:MAX_TEXT],
        }  # fmt: skip
        if kind in {"group", "page"}:
            inner = clean_settings(item.get("items"), depth + 1)
            found.append(
                {**base, "footer": text(item.get("footer") or item.get("info"), MAX_LONG), "items": inner}
            )
            continue
        if kind == "link":
            if address := web_address(item.get("url")):
                found.append({**base, "url": address})
            continue
        if not base["key"]:
            continue
        match kind:
            case "select" | "picker" | "segment" | "multi-select":
                values = _texts(item.get("options" if kind == "segment" else "values"))
                titles = _texts(item.get("titles"))
                options = [
                    {"id": name, "name": titles[at] if at < len(titles) else name}
                    for at, name in enumerate(values)
                ]
                standard: Any = item.get("default")
                if kind == "multi-select":
                    standard = [name for name in _texts(standard) if name in values]
                elif kind == "segment":
                    standard = standard if type(standard) is int and 0 <= standard < len(values) else 0
                elif standard not in values:
                    standard = None
                if options:
                    found.append({**base, "type": "select" if kind == "picker" else kind, "options": options, "default": standard})  # fmt: skip
            case "switch":
                found.append(
                    {
                        **base,
                        "about": text(item.get("subtitle"), MAX_LONG),
                        "default": item.get("default") is True,
                    }
                )
            case "stepper":
                low, high = _number(item.get("minimumValue")), _number(item.get("maximumValue"))
                step = _number(item.get("stepValue"))
                if low is not None and high is not None and low <= high:
                    found.append({**base, "min": low, "max": high, "step": step if step and step > 0 else 1, "default": _number(item.get("default"))})  # fmt: skip
            case "text":
                found.append({**base, "placeholder": text(item.get("placeholder"), 200), "secret": item.get("secure") is True,
                              "default": str(item["default"])[:MAX_LONG] if isinstance(item.get("default"), str) else None})  # fmt: skip
            case "editable-list":
                found.append(
                    {
                        **base,
                        "placeholder": text(item.get("placeholder"), 200),
                        "default": _texts(item.get("default"), 500),
                    }
                )
            case "button":
                found.append(base)
            case "login":
                method = item.get("method")
                found.append({**base, "method": method if method in {"basic", "oauth", "web"} else "web", "email": item.get("useEmail") is True})  # fmt: skip
            case _:
                pass
    return found


def flat(settings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """All settings without their groups."""
    found: list[dict[str, Any]] = []
    for item in settings:
        found += flat(item["items"]) if "items" in item else [item]
    return found
