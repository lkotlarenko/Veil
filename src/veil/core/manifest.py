# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Reads ``veil-addon.json``, in which every addon says what it is and what it needs.

The addons of Veil and those by other people use the same file. docs/ADDON_SDK.md explains it. Everything here
may come from a stranger: every text, number and list is checked, and unknown words are refused.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, NoReturn
from urllib.parse import urlsplit

from veil.core.errors import Problem
from veil.core.glances import Widget
from veil.core.media_types import FILE_KINDS, kind_of
from veil.core.settings import Setting

SDK_VERSION = 1
SDK = "1.2"  # What addons read as ``host.sdk``. The second number grows with each addition.
FILE = "veil-addon.json"
MAX_MANIFEST = 64 * 1024
MAX_SETTINGS = 30
MAX_HOSTS = 20
MAX_WIDGETS = 5
MAX_LONG = 300
EVERYWHERE = "*"

# Shown as groups on the homepage, in this order, as soon as addons use more than one.
CATEGORIES = {
    "browse": "Browse", "devices": "Between your devices", "words": "Words, numbers and learning", "media-tools": "Media tools",
    "more": "More",
}  # fmt: skip
SETTING_KINDS = ("switch", "number", "text", "choice", "secret")
ADDON_ID = re.compile(r"[a-z][a-z0-9-]{1,30}")
_VERSION = re.compile(r"(0|[1-9]\d{0,5})\.(0|[1-9]\d{0,5})\.(0|[1-9]\d{0,5})")
_ICON = re.compile(r"[a-z0-9-]{1,40}")
_NAME = re.compile(r"[a-z][a-z0-9_]{0,39}")
_LABEL = r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?"
_HOST = re.compile(rf"(\*\.)?({_LABEL}\.)+[a-z]([a-z0-9-]{{0,61}}[a-z0-9])")
_ENDING = re.compile(r"\.[a-z0-9]{1,12}")
_PART = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._-]{0,99}")

_FIELDS = {
    "sdk_version", "id", "name", "version", "author", "license", "homepage", "description", "category", "icon",
    "entry_frontend", "entry_backend", "permissions", "accepts", "settings_schema", "widgets",
}  # fmt: skip
_PERMISSIONS = {"network", "storage", "input_files", "study_cards"}
# Only addons that are a part of Veil can have these. They run inside of it.
_OWN_FIELDS = {"provides", "accepts_links"}
_OWN_PERMISSIONS = {"folders", "shared_folders", "programs"}
_SETTING = {"name", "kind", "label", "default", "choices", "minimum", "maximum", "help", "presets", "unit"}
_OWN_SETTING = {"shared", "needs"}


class ManifestError(Problem):
    """The description of an addon is wrong. The text says where, for the person who wrote it."""


@dataclass(frozen=True)
class Capabilities:
    """Everything an addon may touch. Whatever is missing here is refused.

    ``folders`` names settings of kind "folders". ``network`` lists the names of servers that it may ask, and
    ``*`` stands for every public one. ``shared_folders`` allows new files in
    folders that other addons share, and ``input_files`` the files that the user
    hands over. ``study_cards`` allows to give cards to an addon that keeps them. ``storage`` allows files of
    its own, which are kept until the addon deletes them. ``required_binaries`` are other programs that it
    starts. Veil offers to fetch those that are in ``core/binary_catalog.py``.
    """

    folders: tuple[str, ...] = ()
    network: tuple[str, ...] = ()
    shared_folders: bool = False
    input_files: bool = False
    study_cards: bool = False
    storage: bool = False
    required_binaries: tuple[str, ...] = ()

    def reaches(self, host: str) -> bool:
        """Tell whether the addon may ask this server."""
        host = host.lower().rstrip(".")
        return any(
            name in {EVERYWHERE, host} or (name.startswith("*.") and host.endswith(name[1:]))
            for name in self.network
        )


@dataclass(frozen=True)
class Accepts:
    """What other addons can hand over. ``action`` is a verb for a button, such as "Compress"."""

    action: str
    kinds: tuple[str, ...]
    endings: tuple[str, ...] = ()  # Of a kind that is named here, only files with these endings.
    actions: Mapping[str, str] = field(
        default_factory=dict
    )  # Another text of the button for some of the kinds.


@dataclass(frozen=True)
class AcceptsLinks:
    """An address of a web page that other addons can hand over. ``needs`` names a switch that has to be on."""

    action: str
    needs: str = ""


@dataclass(frozen=True)
class Manifest:
    id: str
    name: str
    version: str
    author: str
    license: str
    description: str
    icon: str
    homepage: str = ""
    category: str = "browse"
    entry_frontend: str = "ui/index.js"
    entry_backend: str = ""
    capabilities: Capabilities = Capabilities()
    accepts: Accepts | None = None
    accepts_links: AcceptsLinks | None = None
    settings: tuple[Setting, ...] = ()
    widgets: tuple[Widget, ...] = ()
    offered_kinds: tuple[str, ...] = ()
    keeps_files: bool = False
    keeps_cards: bool = False
    data: Mapping[str, Any] = field(default_factory=dict)  # What the file says, word for word.


def version_number(version: str) -> tuple[int, ...]:
    """Turn 1.10.0 into something that can be compared."""
    return tuple(int(part) for part in version.split("."))


def _wrong(place: str, text: str) -> NoReturn:
    raise ManifestError(f"The description of the addon is wrong at “{place}”: {text}")


def _text(data: Mapping[str, Any], name: str, limit: int, *, needed: bool = True) -> str:
    value = data.get(name, "")
    if not isinstance(value, str) or len(value) > limit or not value.isprintable():
        _wrong(name, f"use plain text with up to {limit} characters.")
    if needed and not value.strip():
        _wrong(name, "this is missing.")
    return value.strip()


def _names(value: object, place: str, known: tuple[str, ...]) -> tuple[str, ...]:
    if not isinstance(value, list) or not value or any(item not in known for item in value):
        _wrong(place, f"use a list with some of: {', '.join(known)}.")
    return tuple(dict.fromkeys(value))


def _switch(data: Mapping[str, Any], name: str) -> bool:
    value = data.get(name, False)
    if not isinstance(value, bool):
        _wrong(name, "use true or false.")
    return value


def _only(data: object, known: set[str], place: str) -> dict[str, Any]:
    if not isinstance(data, dict):
        _wrong(place, "use an object in { }.")
    if unknown := sorted(str(name) for name in set(data) - known):
        _wrong(place, f"“{unknown[0][:40]}” does not exist in version {SDK_VERSION} of the rules for addons.")
    return data


def _file(data: Mapping[str, Any], name: str, default: str) -> str:
    """A file of the package. The page lies in a folder of its own, because everything in it is public."""
    value = data.get(name, default)
    if value == "" and not default:
        return ""
    parts = value.split("/") if isinstance(value, str) else []
    if (
        not 1 <= len(parts) <= 6
        or not all(_PART.fullmatch(part) for part in parts)
        or parts[-1][-3:] != ".js"
    ):
        _wrong(name, "use the path of a file that ends with .js, such as ui/index.js.")
    return str(value)


def _setting(data: object, own: bool) -> Setting:
    item = _only(data, _SETTING | (_OWN_SETTING if own else set()), "settings_schema")
    name, kind = item.get("name"), item.get("kind")
    if not isinstance(name, str) or not _NAME.fullmatch(name):
        _wrong("settings_schema", "a name consists of small letters, digits and _.")
    if kind not in (*SETTING_KINDS, *(("folders", "service") if own else ())):
        _wrong(name, f"use one of these kinds: {', '.join(SETTING_KINDS)}.")
    numbers = {key: item[key] for key in ("minimum", "maximum") if key in item}
    presets = item.get("presets", [])
    if (
        not isinstance(presets, list) or len(presets) > 6
        or any(type(value) is not int or abs(value) > 2**53 for value in (*numbers.values(), *presets))
    ):  # fmt: skip
        _wrong(name, "use whole numbers for minimum, maximum and presets.")
    choices = item.get("choices", [])
    if (
        not isinstance(choices, list) or len(choices) > 50 or (kind == "choice") != bool(choices)
        or any(not isinstance(text, str) or not text.strip() or len(text) > 100 or not text.isprintable() for text in choices)
    ):  # fmt: skip
        _wrong(name, "only a setting of the kind choice has choices, and up to 50.")
    usual: Any = {
        "switch": False,
        "number": numbers.get("minimum", 0),
        "text": "",
        "service": "",
        "choice": (*choices, "")[0],
    }
    default = item.get("default", usual.get(kind))
    setting = Setting(
        name, kind, _text(item, "label", 80), default=tuple(default) if kind == "folders" and default else default,
        choices=tuple(choices), help=_text(item, "help", MAX_LONG, needed=False), shared=_switch(item, "shared"),
        presets=tuple(presets), unit=_text(item, "unit", 12, needed=False), needs=_text(item, "needs", 40, needed=False), **numbers,
    )  # fmt: skip
    if kind == "secret" and default is not None:
        _wrong(name, "a secret cannot have a default.")
    if kind == "folders":
        return replace(setting, default=())
    if kind != "secret":
        try:
            setting.check(default)
        except Problem as exc:
            _wrong(name, f"the default does not fit. {exc}")
    return setting


def _endings(data: object, kinds: tuple[str, ...]) -> tuple[str, ...]:
    if not isinstance(data, list) or len(data) > 20:
        _wrong("endings", 'use a list such as [".pdf"].')
    for ending in data:
        if (
            not isinstance(ending, str)
            or not _ENDING.fullmatch(ending)
            or kind_of(f"file{ending}") not in kinds
        ):
            _wrong(
                "endings", "use small letters with a dot, such as .pdf, and only endings of the kinds above."
            )
    return tuple(dict.fromkeys(data))


def _widgets(data: object) -> tuple[Widget, ...]:
    if not isinstance(data, list) or len(data) > MAX_WIDGETS:
        _wrong("widgets", f"use a list with up to {MAX_WIDGETS} widgets.")
    found = []
    for entry in data:
        item = _only(entry, {"id", "name"}, "widgets")
        if not isinstance(item.get("id"), str) or not _NAME.fullmatch(item["id"]):
            _wrong("widgets", "an id consists of small letters, digits and _.")
        found.append(Widget(item["id"], _text(item, "name", 40)))
    if len({widget.id for widget in found}) != len(found):
        _wrong("widgets", "two widgets have the same id.")
    return tuple(found)


def _capabilities(data: object, own: bool) -> Capabilities:
    item = _only(data, _PERMISSIONS | (_OWN_PERMISSIONS if own else set()), "permissions")
    hosts = item.get("network", [])
    if (
        not isinstance(hosts, list) or len(hosts) > MAX_HOSTS
        or any(not isinstance(host, str) or not (host == EVERYWHERE or (len(host) < 254 and _HOST.fullmatch(host))) for host in hosts)
    ):  # fmt: skip
        _wrong(
            "network", f"use a list with up to {MAX_HOSTS} names such as api.example.org or *.example.org."
        )
    folders, programs = item.get("folders", []), item.get("programs", [])
    if any(not isinstance(group, list) or any(not isinstance(name, str) for name in group) for group in (folders, programs)):  # fmt: skip
        _wrong("permissions", "use lists for folders and programs.")
    return Capabilities(
        folders=tuple(folders), network=tuple(dict.fromkeys(hosts)), shared_folders=_switch(item, "shared_folders"),
        input_files=_switch(item, "input_files"), study_cards=_switch(item, "study_cards"),
        storage=_switch(item, "storage"), required_binaries=tuple(programs),
    )  # fmt: skip


def check_manifest(data: object, *, own: bool = False) -> Manifest:
    """Check a description and return it in one clean form. ``own`` addons are a part of Veil."""
    if isinstance(data, dict) and type(data.get("sdk_version")) is int and data["sdk_version"] > SDK_VERSION:
        raise ManifestError("This addon needs a newer version of Veil. Update Veil first.")
    item = _only(data, _FIELDS | (_OWN_FIELDS if own else set()), FILE)
    if type(item.get("sdk_version")) is not int or item["sdk_version"] != SDK_VERSION:
        _wrong("sdk_version", f"use the number {SDK_VERSION}.")
    addon_id, version, icon, category = (item.get(name) for name in ("id", "version", "icon", "category"))
    if not isinstance(addon_id, str) or not ADDON_ID.fullmatch(addon_id):
        _wrong("id", "use 2 to 31 small letters, digits and -, and begin with a letter.")
    if not isinstance(version, str) or not _VERSION.fullmatch(version):
        _wrong("version", "use three numbers, such as 1.0.0.")
    if not isinstance(icon, str) or not _ICON.fullmatch(icon):
        _wrong("icon", "use the name of an icon, such as notebook.")
    if not isinstance(category, str) or category not in CATEGORIES:
        _wrong("category", f"use one of: {', '.join(CATEGORIES)}.")
    homepage = _text(item, "homepage", MAX_LONG, needed=False)
    if homepage and (
        urlsplit(homepage).scheme != "https" or not urlsplit(homepage).hostname or " " in homepage
    ):
        _wrong("homepage", "use an address that begins with https://.")
    capabilities = _capabilities(item.get("permissions", {}), own)
    accepts = None
    if (wanted := item.get("accepts")) is not None:
        wanted = _only(wanted, {"action", "actions", "kinds", "endings"}, "accepts")
        kinds = _names(wanted.get("kinds"), "kinds", FILE_KINDS)
        texts = _only(wanted.get("actions", {}), set(kinds), "actions")
        actions = {kind: _text(texts, kind, 30) for kind in texts}
        accepts = Accepts(
            _text(wanted, "action", 30), kinds, _endings(wanted.get("endings", []), kinds), actions
        )
        if not capabilities.input_files:
            _wrong("accepts", "this needs the permission input_files.")
    schema = item.get("settings_schema", [])
    if not isinstance(schema, list) or len(schema) > MAX_SETTINGS:
        _wrong("settings_schema", f"use a list with up to {MAX_SETTINGS} settings.")
    settings = tuple(_setting(entry, own) for entry in schema)
    if len({setting.name for setting in settings}) != len(settings):
        _wrong("settings_schema", "two settings have the same name.")
    links = None
    if (wanted := item.get("accepts_links")) is not None:
        wanted = _only(wanted, {"action", "needs"}, "accepts_links")
        links = AcceptsLinks(
            _text(wanted, "action", 30), _text(wanted, "needs", 40) if "needs" in wanted else ""
        )
        if links.needs and links.needs not in {entry.name for entry in settings if entry.kind == "switch"}:
            _wrong("accepts_links", "“needs” is the name of a switch in the settings.")
    provides = _only(item.get("provides", {}), {"files", "keeps_files", "keeps_cards"}, "provides")
    frontend = _file(item, "entry_frontend", "ui/index.js")
    backend = _file(item, "entry_backend", "")
    if "/" not in frontend or backend.startswith(f"{frontend.rpartition('/')[0]}/"):
        _wrong("entry_frontend", "put the page into a folder of its own, without the backend.")
    return Manifest(
        id=addon_id, name=_text(item, "name", 40), version=version, author=_text(item, "author", 80),
        license=_text(item, "license", 60), description=_text(item, "description", 200), icon=icon,
        homepage=homepage, category=category, entry_frontend=frontend, entry_backend=backend,
        capabilities=capabilities, accepts=accepts, accepts_links=links, settings=settings,
        widgets=_widgets(item.get("widgets", [])),
        offered_kinds=_names(provides["files"], "files", FILE_KINDS) if "files" in provides else (),
        keeps_files=_switch(provides, "keeps_files"), keeps_cards=_switch(provides, "keeps_cards"), data=item,
    )  # fmt: skip


def parse_manifest(data: bytes, *, own: bool = False) -> Manifest:
    return check_manifest(parse_json(data, MAX_MANIFEST), own=own)


def parse_json(data: bytes, limit: int) -> Any:
    try:
        if len(data) > limit:
            raise ValueError("too long")
        return json.loads(data)
    except (ValueError, RecursionError) as exc:
        raise ManifestError(
            "The description of the addon cannot be read. It has to be a short JSON file."
        ) from exc


def own_manifest(module: Path) -> Manifest | None:
    """Return the description next to the module of an addon that is a part of Veil."""
    file = module.with_name(FILE)
    return parse_manifest(file.read_bytes(), own=True) if file.is_file() else None


def describe(manifest: Manifest, known: Capabilities | None = None) -> list[dict[str, Any]]:
    """Say in plain words what an addon wants. With ``known``, mark what an older version did not have."""
    wants, before = manifest.capabilities, known or manifest.capabilities
    found: list[dict[str, Any]] = []

    def add(icon: str, title: str, text: str, *, new: bool, strong: bool = False) -> None:
        found.append({"icon": icon, "title": title, "text": text, "new": known is not None and new, "strong": strong})  # fmt: skip

    if wants.network:
        fresh = not all(before.reaches(host) for host in wants.network)
        if EVERYWHERE in wants.network:
            add("globe", "Use the whole internet", "It can ask every public website, and send there what you type into it or hand to it.", new=fresh, strong=True)  # fmt: skip
        else:
            add("globe", "Use the internet", f"It can talk with {', '.join(wants.network)}, and send there what you type into it or hand to it.", new=fresh)  # fmt: skip
    if wants.input_files:
        add("folder-open", "Read files that you hand to it", "Only those that you choose for it. It cannot look for others.", new=not before.input_files)  # fmt: skip
    if wants.study_cards:
        add("layers", "Make cards for learning", "It can add cards to an addon such as Cards, and change those that it made.", new=not before.study_cards)  # fmt: skip
    if wants.storage:
        add("hard-drive", "Remember things", "It can keep up to 5 MB of its own data on this computer.", new=not before.storage)  # fmt: skip
    return found
