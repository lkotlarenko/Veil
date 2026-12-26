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

from veil.core.calendar_feeds import Feed, FeedError, check_feeds
from veil.core.errors import Problem
from veil.core.finding import Shortcut
from veil.core.glances import Widget
from veil.core.i18n import N, t
from veil.core.measures import Measure, MeasureError, check_measures
from veil.core.media_types import FILE_KINDS, kind_of
from veil.core.notifications.notes import NoteError, Topic, check_topics
from veil.core.settings import Setting

SDK_VERSION = 2
SDK_VERSIONS = (1, 2)  # Those of the first version still work, but cannot use what came with the second.
SDK = "2.0"  # What addons read as ``host.sdk``. The second number grows with each addition.
FILE = "veil-addon.json"
MAX_MANIFEST = 64 * 1024
MAX_SETTINGS = 30
MAX_HOSTS = 20
MAX_WIDGETS = 5
MAX_SHORTCUTS = 40
MAX_TIPS = 6
MAX_MIGRATIONS = 200
MAX_LONG = 300
MAX_TOPICS, MAX_FEEDS, MAX_MEASURES = 8, 8, 12
EVERYWHERE = "*"
# What the library of an addon by other people can hold. Backups and programs could do more than a file.
GUEST_KINDS = ("image", "video", "audio", "text", "deck", "book", "subtitle")

# Shown as groups on the homepage, in this order, as soon as addons use more than one.
CATEGORIES = {
    "browse": N("Browse"), "devices": N("Between your devices"), "life": N("Everyday life"), "words": N("Words, numbers and learning"), "media-tools": N("Media tools"),
    "more": N("More"),
}  # fmt: skip
SETTING_KINDS = ("switch", "number", "text", "choice", "secret")
ADDON_ID = re.compile(r"[a-z][a-z0-9-]{1,30}")
_VERSION = re.compile(r"(0|[1-9]\d{0,5})\.(0|[1-9]\d{0,5})\.(0|[1-9]\d{0,5})")
_ICON = re.compile(r"[a-z0-9-]{1,40}")
_NAME = re.compile(r"[a-z][a-z0-9_]{0,39}")
_LABEL = r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?"
_HOST = re.compile(rf"(\*\.)?({_LABEL}\.)+[a-z]([a-z0-9-]{{0,61}}[a-z0-9])")
_ENDING = re.compile(r"\.[a-z0-9]{1,12}")
_PLACE = re.compile(r"[A-Za-z0-9_-]{1,60}(/[A-Za-z0-9_-]{1,60}){0,3}")
_PART = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._-]{0,99}")

_FIELDS = {
    "sdk_version", "id", "name", "version", "author", "license", "homepage", "description", "category", "icon",
    "entry_frontend", "entry_backend", "permissions", "accepts", "settings_schema", "widgets",
    "migrations", "gamepad_actions", "short_name", "shortcuts", "tips", "words",
}  # fmt: skip
# What came with the second version. A permission and the field with the same name belong together.
_SECOND = {"notifications", "dates", "measures"}
_SECOND_PERMISSIONS = _SECOND | {"search", "sharing", "stay_awake"}
# The rights of addons by other people. The second line came with version 1.3 of the kit.
_PERMISSIONS = {"network", "storage", "input_files", "study_cards"} | {
    "database", "library", "offer_files", "keep_files", "services", "programs", "badge",
}  # fmt: skip
# Only addons that are a part of Veil can have these. They run inside of it.
_OWN_FIELDS = {"provides", "accepts_links"}
_OWN_PERMISSIONS = {"folders", "shared_folders", "calendar_feeds", "other_measures", "own_servers"}
# What only addons by other people need, because the others have tables and folders of their own.
_GUEST_PERMISSIONS = {"database", "library", "offer_files", "keep_files", "services", "badge"}
# The programs that addons by other people may use, and only through checks of Veil. The names are for people.
GUEST_PROGRAMS = {"ffmpeg": "FFmpeg"}
# Buttons of a gamepad that do nothing on a page until it says what. People can put them elsewhere.
PAD_BUTTONS = ("west", "north", "l2", "r2")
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
    hands over. ``study_cards`` allows to give cards to an addon that keeps them,
    ``calendar_feeds`` to read the dates of all others, ``other_measures`` their numbers of each day, and ``own_servers`` to ask servers that
    the owner typed in, which may be at home. ``storage`` allows files of
    its own, which are kept until the addon deletes them. ``required_binaries`` are other programs that it
    starts. Veil offers to fetch those that are in ``core/binary_catalog.py``.

    The rest is for addons by other people. ``database`` allows a database of its own, ``library`` a folder for
    files, ``offer_files`` names the kinds of these that other addons may use, ``keep_files`` lets
    others put files in, ``services`` allows a folder at a service that the owner chooses in the
    settings, and ``badge`` a small sign next to its name. ``notifications`` lets it say something outside of its page,
    ``dates`` show something in a calendar, ``search`` be found by the search of Veil, ``measures`` have numbers in the statistics,
    ``sharing`` offer something to other people who use this Veil, and ``stay_awake`` ask not to be put to rest for a while.
    """

    folders: tuple[str, ...] = ()
    network: tuple[str, ...] = ()
    shared_folders: bool = False
    input_files: bool = False
    study_cards: bool = False
    calendar_feeds: bool = False
    other_measures: bool = False
    own_servers: bool = False
    storage: bool = False
    required_binaries: tuple[str, ...] = ()
    database: bool = False
    library: bool = False
    offer_files: tuple[str, ...] = ()
    keep_files: bool = False
    services: bool = False
    badge: bool = False
    notifications: bool = False
    dates: bool = False
    search: bool = False
    measures: bool = False
    sharing: bool = False
    stay_awake: bool = False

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
class PadAction:
    """What a button of a gamepad does on the page of an addon by other people."""

    name: str
    label: str
    button: str

    def public(self) -> dict[str, str]:
        return {"name": self.name, "label": self.label, "button": self.button}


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
    short_name: str = ""  # Where there is little room, such as in the navigation of a phone.
    entry_frontend: str = "ui/index.js"
    entry_backend: str = ""
    capabilities: Capabilities = Capabilities()
    accepts: Accepts | None = None
    accepts_links: AcceptsLinks | None = None
    settings: tuple[Setting, ...] = ()
    widgets: tuple[Widget, ...] = ()
    shortcuts: tuple[Shortcut, ...] = ()
    tips: tuple[str, ...] = ()  # What people may not find by themselves, for a page that explains the tools.
    words: str = ""  # Other names for it, which only the search knows.
    migrations: tuple[str, ...] = ()  # Files with SQL, one for each step of its own database.
    pad_actions: tuple[PadAction, ...] = ()
    notifications: tuple[Topic, ...] = ()
    dates: tuple[Feed, ...] = ()
    measures: tuple[Measure, ...] = ()
    offered_kinds: tuple[str, ...] = ()
    keeps_files: bool = False
    kept_kinds: tuple[str, ...] = ()  # Without any, all kinds are welcome.
    keeps_cards: bool = False
    data: Mapping[str, Any] = field(default_factory=dict)  # What the file says, word for word.


def version_number(version: str) -> tuple[int, ...]:
    """Turn 1.10.0 into something that can be compared."""
    return tuple(int(part) for part in version.split("."))


def _wrong(place: str, text: str) -> NoReturn:
    raise ManifestError(
        t("The description of the addon is wrong at “{place}”: {text}", place=place, text=text)
    )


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


def needed_version(data: Mapping[str, Any]) -> int:
    """The oldest version of the rules that a description can use. With it, the addon also works in older versions of Veil."""
    return 2 if _SECOND_PERMISSIONS & set(data.get("permissions", {})) else 1


def _only(data: object, known: set[str], place: str, version: int = SDK_VERSION) -> dict[str, Any]:
    if not isinstance(data, dict):
        _wrong(place, "use an object in { }.")
    if unknown := sorted(str(name) for name in set(data) - known):
        later = version < SDK_VERSION and unknown[0] in _SECOND_PERMISSIONS
        _wrong(place, f"“{unknown[0][:40]}” does not exist in version {version} of the rules for addons.{f' Use sdk_version {SDK_VERSION}.' if later else ''}")  # fmt: skip
    return data


def _path(value: object, ending: str) -> bool:
    parts = value.split("/") if isinstance(value, str) else []
    return 1 <= len(parts) <= 6 and all(_PART.fullmatch(part) for part in parts) and parts[-1].endswith(ending)  # fmt: skip


def _file(data: Mapping[str, Any], name: str, default: str) -> str:
    """A file of the package. The page lies in a folder of its own, because everything in it is public."""
    value = data.get(name, default)
    if value == "" and not default:
        return ""
    if not _path(value, ".js"):
        _wrong(name, "use the path of a file that ends with .js, such as ui/index.js.")
    return str(value)


def _migrations(data: object, wanted: bool) -> tuple[str, ...]:
    if (
        not isinstance(data, list) or len(data) > MAX_MIGRATIONS or len(set(map(str, data))) != len(data)
        or not all(_path(name, ".sql") for name in data)
    ):  # fmt: skip
        _wrong("migrations", 'use a list of different files such as ["database/1.sql"].')
    if bool(data) != wanted:
        _wrong("migrations", "the permission database and at least one step belong together.")
    return tuple(data)


def _pad_actions(data: object) -> tuple[PadAction, ...]:
    if not isinstance(data, list) or len(data) > len(PAD_BUTTONS):
        _wrong("gamepad_actions", f"use a list with up to {len(PAD_BUTTONS)} actions.")
    found = []
    for entry in data:
        item = _only(entry, {"name", "label", "button"}, "gamepad_actions")
        if not isinstance(item.get("name"), str) or not _NAME.fullmatch(item["name"]):
            _wrong("gamepad_actions", "a name consists of small letters, digits and _.")
        if item.get("button") not in PAD_BUTTONS:
            _wrong("gamepad_actions", f"use one of these buttons: {', '.join(PAD_BUTTONS)}.")
        found.append(PadAction(item["name"], _text(item, "label", 30), item["button"]))
    if len({action.name for action in found}) != len(found) or len({action.button for action in found}) != len(found):  # fmt: skip
        _wrong("gamepad_actions", "every name and every button can only be there once.")
    return tuple(found)


def _setting(data: object, own: bool, services: bool) -> Setting:
    item = _only(data, _SETTING | (_OWN_SETTING if own else set()), "settings_schema")
    name, kind = item.get("name"), item.get("kind")
    if not isinstance(name, str) or not _NAME.fullmatch(name):
        _wrong("settings_schema", "a name consists of small letters, digits and _.")
    if kind == "service" and not own and not services:
        _wrong(name, "a setting of the kind service needs the permission services.")
    if kind not in (*SETTING_KINDS, "service", *(("folders",) if own else ())):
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


def _shortcuts(data: object) -> tuple[Shortcut, ...]:
    if not isinstance(data, list) or len(data) > MAX_SHORTCUTS:
        _wrong("shortcuts", f"use a list with up to {MAX_SHORTCUTS} places.")
    found = []
    for entry in data:
        item = _only(entry, {"title", "path", "text", "words", "icon"}, "shortcuts")
        if not isinstance(item.get("path"), str) or not _PLACE.fullmatch(item["path"]):
            _wrong("shortcuts", "a path consists of letters, digits, _ and -, with / between its parts.")
        icon = item.get("icon", "")
        if not isinstance(icon, str) or (icon and not _ICON.fullmatch(icon)):
            _wrong("shortcuts", "use the name of an icon, such as notebook.")
        text, words = _text(item, "text", 120, needed=False), _text(item, "words", 200, needed=False)
        found.append(Shortcut(_text(item, "title", 40), item["path"], text, words, icon))
    if len({shortcut.path for shortcut in found}) != len(found):
        _wrong("shortcuts", "two of them lead to the same place.")
    return tuple(found)


def _tips(data: object) -> tuple[str, ...]:
    if not isinstance(data, list) or len(data) > MAX_TIPS:
        _wrong("tips", f"use a list with up to {MAX_TIPS} short texts.")
    return tuple(_text({"tips": tip}, "tips", 200) for tip in data)


def _said(data: object, place: str, most: int, more: set[str]) -> list[dict[str, Any]]:
    """Things with an id, a name and perhaps an explanation, such as the kinds of notifications."""
    if not isinstance(data, list) or not 0 < len(data) <= most:
        _wrong(place, f"use a list with up to {most} entries.")
    found = [_only(entry, {"id", "label", "help"} | more, place) for entry in data]
    for item in found:
        if not isinstance(item.get("id"), str):
            _wrong(place, "an id consists of small letters, digits and -.")
        item["label"], item["help"] = _text(item, "label", 60), _text(item, "help", 200, needed=False)
    return found


def _topics(data: object) -> tuple[Topic, ...]:
    return tuple(Topic(item["id"], item["label"], item["help"]) for item in _said(data, "notifications", MAX_TOPICS, set()))  # fmt: skip


def _feeds(data: object) -> tuple[Feed, ...]:
    return tuple(Feed(item["id"], item["label"], item["help"]) for item in _said(data, "dates", MAX_FEEDS, set()))  # fmt: skip


def _measures(data: object) -> tuple[Measure, ...]:
    """They are always private, so no other addon gets the numbers."""
    found = []
    for item in _said(data, "measures", MAX_MEASURES, {"unit", "average", "digits"}):
        digits = item.get("digits", 0)
        if type(digits) is not int or not 0 <= digits <= 3:
            _wrong("measures", "use a number from 0 to 3 for digits.")
        found.append(Measure(item["id"], item["label"], _text(item, "unit", 12, needed=False), mean=_switch(item, "average"), digits=digits, private=True))  # fmt: skip
    return tuple(found)


def _capabilities(data: object, own: bool, sdk: int) -> Capabilities:
    known = (_PERMISSIONS - _GUEST_PERMISSIONS) | _OWN_PERMISSIONS if own else _PERMISSIONS
    item = _only(data, known | (_SECOND_PERMISSIONS if sdk > 1 and not own else set()), "permissions", sdk)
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
    if not own and (set(programs) - set(GUEST_PROGRAMS) or len(set(programs)) != len(programs)):
        _wrong("programs", f"an addon can use these programs: {', '.join(GUEST_PROGRAMS)}.")
    library = _switch(item, "library")
    offered = _names(item["offer_files"], "offer_files", GUEST_KINDS) if "offer_files" in item else ()
    keeps = _switch(item, "keep_files")
    if (offered or keeps) and not library:
        _wrong("permissions", "offer_files and keep_files need the permission library.")
    return Capabilities(
        folders=tuple(folders), network=tuple(dict.fromkeys(hosts)), shared_folders=_switch(item, "shared_folders"),
        input_files=_switch(item, "input_files"), study_cards=_switch(item, "study_cards"), calendar_feeds=_switch(item, "calendar_feeds"),
        other_measures=_switch(item, "other_measures"), own_servers=_switch(item, "own_servers"),
        storage=_switch(item, "storage"), required_binaries=tuple(programs), database=_switch(item, "database"),
        library=library, offer_files=offered, keep_files=keeps, services=_switch(item, "services"),
        badge=_switch(item, "badge"), **{name: _switch(item, name) for name in sorted(_SECOND_PERMISSIONS)},
    )  # fmt: skip


def check_manifest(data: object, *, own: bool = False) -> Manifest:
    """Check a description and return it in one clean form. ``own`` addons are a part of Veil."""
    if isinstance(data, dict) and type(data.get("sdk_version")) is int and data["sdk_version"] > SDK_VERSION:
        raise ManifestError("This addon needs a newer version of Veil. Update Veil first.")
    sdk = data.get("sdk_version") if isinstance(data, dict) else SDK_VERSION
    if type(sdk) is not int or sdk not in SDK_VERSIONS:
        _wrong("sdk_version", f"use the number {SDK_VERSION}.")
    item = _only(data, _FIELDS | (_OWN_FIELDS if own else _SECOND if sdk > 1 else set()), FILE, sdk)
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
    capabilities = _capabilities(item.get("permissions", {}), own, sdk)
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
    settings = tuple(_setting(entry, own, capabilities.services) for entry in schema)
    if len({setting.name for setting in settings}) != len(settings):
        _wrong("settings_schema", "two settings have the same name.")
    if not own and capabilities.services != (sum(setting.kind == "service" for setting in settings) == 1):
        _wrong("settings_schema", "the permission services needs exactly one setting of the kind service.")
    links = None
    if (wanted := item.get("accepts_links")) is not None:
        wanted = _only(wanted, {"action", "needs"}, "accepts_links")
        links = AcceptsLinks(
            _text(wanted, "action", 30), _text(wanted, "needs", 40) if "needs" in wanted else ""
        )
        if links.needs and links.needs not in {entry.name for entry in settings if entry.kind == "switch"}:
            _wrong("accepts_links", "“needs” is the name of a switch in the settings.")
    for name in sorted(_SECOND):
        if getattr(capabilities, name) != (name in item):
            _wrong(name, f"the permission {name} and the field {name} belong together.")
    topics = _topics(item["notifications"]) if capabilities.notifications else ()
    feeds = _feeds(item["dates"]) if capabilities.dates else ()
    measures = _measures(item["measures"]) if capabilities.measures else ()
    try:
        check_topics(topics, set())
        check_feeds(feeds)
        check_measures(measures)
    except (NoteError, FeedError, MeasureError):
        _wrong("id", "in notifications, dates and measures, each id is there once, and consists of small letters, digits and -.")  # fmt: skip
    provides = _only(item.get("provides", {}), {"files", "keeps_files", "keeps_cards"}, "provides")
    frontend = _file(item, "entry_frontend", "ui/index.js")
    backend = _file(item, "entry_backend", "")
    if "/" not in frontend or backend.startswith(f"{frontend.rpartition('/')[0]}/"):
        _wrong("entry_frontend", "put the page into a folder of its own, without the backend.")
    if not own and capabilities.required_binaries and not backend:
        _wrong("programs", "only a backend can use programs, so this needs entry_backend.")
    return Manifest(
        id=addon_id, name=_text(item, "name", 40), version=version, author=_text(item, "author", 80),
        license=_text(item, "license", 60), description=_text(item, "description", 200), icon=icon,
        homepage=homepage, category=category, short_name=_text(item, "short_name", 14, needed=False), entry_frontend=frontend, entry_backend=backend,
        capabilities=capabilities, accepts=accepts, accepts_links=links, settings=settings,
        widgets=_widgets(item.get("widgets", [])), shortcuts=_shortcuts(item.get("shortcuts", [])), tips=_tips(item.get("tips", [])),
        words=_text(item, "words", 200, needed=False),
        migrations=_migrations(item.get("migrations", []), capabilities.database),
        pad_actions=_pad_actions(item.get("gamepad_actions", [])), notifications=topics, dates=feeds, measures=measures,
        offered_kinds=_names(provides["files"], "files", FILE_KINDS) if "files" in provides else (),
        keeps_files=isinstance(provides.get("keeps_files"), list) or _switch(provides, "keeps_files"),
        kept_kinds=_names(provides["keeps_files"], "keeps_files", FILE_KINDS) if isinstance(provides.get("keeps_files"), list) else (),
        keeps_cards=_switch(provides, "keeps_cards"), data=item,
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


# How far a right reaches, for the signs next to it. The first word is for programs, the second for people.
RISKS = {"low": N("Low risk"), "some": N("Some risk"), "high": N("High risk")}


def describe(manifest: Manifest, known: Capabilities | None = None) -> list[dict[str, Any]]:
    """Say in plain words what an addon wants. With ``known``, mark what an older version did not have."""
    wants, before = manifest.capabilities, known or manifest.capabilities
    found: list[dict[str, Any]] = []

    def add(risk: str, icon: str, title: str, text: str, *, new: bool) -> None:
        found.append(
            {"icon": icon, "title": title, "text": text, "new": known is not None and new, "strong": risk == "high",
             "risk": risk, "risk_name": RISKS[risk]}
        )  # fmt: skip

    if wants.network:
        fresh = not all(before.reaches(host) for host in wants.network)
        if EVERYWHERE in wants.network:
            add("high", "globe", t("Use the whole internet"), t("It can ask every public website, and send there what you type into it or hand to it."), new=fresh)  # fmt: skip
        else:
            add("some", "globe", t("Use the internet"), t("It can talk with {join}, and send there what you type into it or hand to it.", join=', '.join(wants.network)), new=fresh)  # fmt: skip
    if wants.services:
        add("some", "cloud", t("Keep files at a service of yours"), t("Only if you choose one in its settings. It gets one folder there, “veil-addon-{id}”, and never sees your password or other files.", id=manifest.id), new=not before.services)  # fmt: skip
    if wants.input_files:
        add("some", "folder-open", t("Read files that you hand to it"), t("Only those that you choose for it. It cannot look for others."), new=not before.input_files)  # fmt: skip
    if wants.keep_files:
        add("some", "inbox", t("Take files from other tools"), t("You can send files from other tools to it, and it can read those."), new=not before.keep_files)  # fmt: skip
    if wants.offer_files:
        add("some", "share-2", t("Offer files to other tools"), t("Files that it made can be chosen in other tools, such as the Gallery. Nothing goes there by itself."), new=bool(set(wants.offer_files) - set(before.offer_files)))  # fmt: skip
    for program in wants.required_binaries:
        if program in GUEST_PROGRAMS:
            add("some", "clapperboard", t("Work with {guest_programs}", guest_programs=GUEST_PROGRAMS[program]), t("It can convert videos, music and pictures that it may read. Veil checks every step, and nothing else can be started."), new=program not in before.required_binaries)  # fmt: skip
    if wants.study_cards:
        add("low", "layers", t("Make cards for learning"), t("It can add cards to an addon such as Cards, and change those that it made."), new=not before.study_cards)  # fmt: skip
    if wants.library:
        add("low", "folder", t("Keep files of its own"), t("It can keep up to 10 GB in a folder of its own on this computer. It cannot see other files."), new=not before.library)  # fmt: skip
    if wants.database:
        add("low", "database", t("Keep a list of its own"), t("It can keep up to 500 MB of its own entries on this computer, apart from everything else."), new=not before.database)  # fmt: skip
    if wants.storage:
        add("low", "hard-drive", t("Remember things"), t("It can keep up to 5 MB of its own data on this computer."), new=not before.storage)  # fmt: skip
    if wants.sharing:
        add("some", "users", t("Share with other people here"), t("You choose what it shares, and with whom. The others have to accept it first."), new=not before.sharing)  # fmt: skip
    if wants.notifications:
        add("low", "bell", t("Send you notifications"), t("Also as a reminder at a certain time. You can switch off each kind in the settings."), new=not before.notifications)  # fmt: skip
    if wants.dates:
        add("low", "calendar", t("Show dates in your calendar"), t("Only its own. It cannot read what else is in there."), new=not before.dates)  # fmt: skip
    if wants.search:
        add("low", "search", t("Be found by the search"), t("What it writes down for the search appears among the results. It does not learn what you look for."), new=not before.search)  # fmt: skip
    if wants.measures:
        add("low", "chart-column", t("Have numbers in the statistics"), t("Only you see them. It cannot read the numbers of other tools."), new=not before.measures)  # fmt: skip
    if wants.stay_awake:
        add("low", "clock", t("Stay ready for a while"), t("It may ask Veil not to put it to rest for up to an hour, which needs some memory."), new=not before.stay_awake)  # fmt: skip
    if wants.badge or manifest.widgets:
        add("low", "bell", t("Show you something outside of its page"), t("A small number next to its name, and short texts on the homepage if you switch them on."), new=wants.badge and not before.badge)  # fmt: skip
    return found
