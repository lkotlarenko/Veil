# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Helps people to write an addon: checks its description and makes the first files. Nothing is installed or kept."""

from __future__ import annotations

import base64
import hashlib
import tempfile
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from veil.core.capabilities import Manifest
from veil.core.errors import Problem
from veil.core.manifest import (
    CATEGORIES,
    GUEST_KINDS,
    PAD_BUTTONS,
    SDK,
    SDK_VERSION,
    check_manifest,
    needed_version,
)
from veil.core.media_types import ADDON
from veil.core.permissions import describe
from veil.security.files import private_folder
from veil.web.exchange import Endpoint, Exchange

# One example of each permission, in the order in which the page shows them.
_EXAMPLES: dict[str, dict[str, Any]] = {
    "storage": {"storage": True},
    "database": {"database": True},
    "library": {"library": True},
    "input_files": {"input_files": True},
    "offer_files": {"library": True, "offer_files": ["image"]},
    "keep_files": {"library": True, "keep_files": True},
    "network": {"network": ["api.example.org"]},
    "services": {"services": True},
    "study_cards": {"study_cards": True},
    "programs": {"programs": ["ffmpeg"]},
    "badge": {"badge": True},
    "notifications": {"notifications": True},
    "dates": {"dates": True},
    "search": {"search": True},
    "measures": {"measures": True},
    "sharing": {"sharing": True},
    "stay_awake": {"stay_awake": True},
    "own_times": {"own_times": True},
    "language_models": {"language_models": True},
    "agent_tools": {"agent_tools": True},
    "tools": {"tools": True},
    "folders": {"folders": ["folders"]},
    "calendar_feeds": {"calendar_feeds": True},
    "other_measures": {"other_measures": True},
    "captions": {"captions": True},
    "speech": {"speech": True},
    "read_text": {"read_text": True},
    "voice_input": {"voice_input": True},
    "resolve_links": {"network": ["api.example.org"], "resolve_links": ["api.example.org"]},
}


def _permission(right: str, permissions: dict[str, Any]) -> dict[str, Any]:
    """Describe one permission in the words that people read before they install an addon."""
    sketch = {
        "sdk_version": SDK_VERSION, "id": "example", "name": "Example", "version": "1.0.0", "author": "A", "license": "A", "description": "A",
        "category": "more", "icon": "blocks", "permissions": permissions, "entry_backend": "backend.js",
    }  # fmt: skip
    for name in {"notifications", "dates", "measures"} & set(permissions):
        sketch[name] = [{"id": "one", "label": "One"}]
    if "tools" in permissions:
        sketch["tools"] = [{"name": "one", "title": "One", "description": "One"}]
    if "folders" in permissions:
        sketch["settings_schema"] = [{"name": "folders", "kind": "folders", "label": "Folders"}]
    if "database" in permissions:
        sketch["migrations"] = ["1.sql"]
    if "services" in permissions:
        sketch["settings_schema"] = [{"name": "place", "kind": "service", "label": "Place"}]
    shown = {"programs": "required_binaries"}.get(right, right)
    found = [want for want in describe(check_manifest(sketch)) if want["permission"] == shown]
    return {
        "name": right,
        "version": needed_version({"permissions": permissions}),
        **{key: found[0][key] for key in ("icon", "title", "text", "risk", "risk_name")},
    }


def get_studio(_exchange: Exchange) -> dict[str, Any]:
    return {
        "sdk": SDK, "sdk_version": SDK_VERSION, "categories": CATEGORIES, "kinds": GUEST_KINDS, "buttons": PAD_BUTTONS,
        "permissions": [_permission(name, permissions) for name, permissions in _EXAMPLES.items()],
    }  # fmt: skip


def _sketch(exchange: Exchange) -> tuple[Manifest, dict[str, Any]]:
    """Check the planned addon like one that somebody wants to install, and say what people would see."""
    from veil.core.community.sources import check_stranger
    from veil.core.community.starter import pack, starter

    manifest = check_manifest(exchange.data.get("manifest"))
    check_stranger(manifest, exchange.host.community.taken)
    package = pack({name: text for name, text in starter(manifest).items() if not name.startswith(".")})
    return manifest, {
        **exchange.host.community.facts(manifest), "sha256": hashlib.sha256(package).hexdigest(), "size": len(package),
        "state": "new", "repository": "", "address": "", "listed": False, "before": "",
    }  # fmt: skip


def post_check(exchange: Exchange) -> dict[str, Any]:
    """Say what people would see before they install the planned addon, or what is still wrong."""
    from veil.core.community.starter import starter

    try:
        manifest, addon = _sketch(exchange)
    except Problem as exc:  # Usual while somebody is still writing.
        return {"problem": str(exc), "addon": None, "files": []}
    files = [{"name": name, "text": text} for name, text in starter(manifest).items()]
    return {"problem": "", "addon": addon, "files": files}


def post_starter(exchange: Exchange) -> dict[str, Any]:
    """Pack the first files of the planned addon."""
    from veil.core.community.starter import pack, starter

    manifest, _ = _sketch(exchange)
    package = pack(starter(manifest), manifest.id)
    return {"name": f"{manifest.id}.zip", "data": base64.b64encode(package).decode("ascii")}


def post_entry(exchange: Exchange) -> dict[str, Any]:
    """Write the file with which somebody proposes a finished addon for the community list."""
    from veil.core.community.catalog import entry_of, entry_text

    file = exchange.app.addons.inputs.open_all([exchange.data.get("ref")], (ADDON,))[0]
    with tempfile.TemporaryDirectory(
        dir=private_folder(exchange.app.jobs.folder.parent / "community")
    ) as place:
        entry = entry_of(file.path, Path(place) / "addon", exchange.data.get("address"), exchange.host.community.taken)  # fmt: skip
    return {"name": f"{entry['id']}.json", "text": entry_text(entry), "title": f"{entry['name']} {entry['version']}"}  # fmt: skip


ENDPOINTS: Iterable[Endpoint] = (
    Endpoint("GET", "/api/studio", get_studio, owner=True),
    Endpoint("POST", "/api/studio/check", post_check, owner=True),
    Endpoint("POST", "/api/studio/starter", post_starter, owner=True),
    Endpoint("POST", "/api/studio/entry", post_entry, owner=True),
)
