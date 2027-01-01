# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""All folders that somebody uses in Veil, in one place."""

from __future__ import annotations

import shutil
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any

from veil.core.settings import Setting, Settings
from veil.web.exchange import Endpoint, Exchange


def _lists(exchange: Exchange) -> Iterator[tuple[dict[str, str], Setting, Settings]]:
    """Every list of folders, with the addon that it belongs to."""
    chooses = exchange.app.rights.chooses
    for stand in exchange.app.addons.stands.values():
        for setting in stand.about.settings_schema:
            if setting.kind == "folders" and (chooses or setting.shared):
                yield (
                    {"id": stand.id, "name": stand.name, "icon": stand.icon},
                    setting,
                    stand.context.settings,
                )


def _free(path: Path) -> int | None:
    try:
        return shutil.disk_usage(path).free
    except OSError:
        return None


def get_my_folders(exchange: Exchange) -> dict[str, Any]:
    app = exchange.app
    main, usable = app.folder_book.main(), {folder.path for folder in app.addons.shared.all()}
    groups = []
    for addon, setting, settings in _lists(exchange):
        folders = [
            {**app.picker.describe(path), "real": path.name, "missing": not path.is_dir(), "main": path == main,
             "free": _free(path), "change": app.rights.may_change(path), "usable": path in usable}
            for path in map(Path, settings.get(setting.name) or ())
        ]  # fmt: skip
        groups.append({"addon": addon, "setting": setting.name, "label": setting.label, "help": setting.help,
                       "shared": setting.shared, "maximum": setting.maximum, "folders": folders})  # fmt: skip
    return {"groups": groups, "chooses": app.rights.chooses, "main": main in usable}


def _mine(exchange: Exchange) -> Path:
    """The folder that a page means, if this person really uses it."""
    path = exchange.app.picker.find(exchange.data.get("id"))
    known = {
        Path(item) for _, setting, settings in _lists(exchange) for item in settings.get(setting.name) or ()
    }
    if path not in known | {folder.path for folder in exchange.app.addons.shared.all()}:
        exchange.app.addons.shared.find("")  # Says that it is not there any more.
    return path


def _changed(exchange: Exchange) -> dict[str, Any]:
    exchange.app.events.publish("addons", {})
    return get_my_folders(exchange)


def post_name(exchange: Exchange) -> dict[str, Any]:
    exchange.app.folder_book.call(_mine(exchange), exchange.data.get("name"))
    return _changed(exchange)


def post_main(exchange: Exchange) -> dict[str, Any]:
    """Choose where new files go if nothing else is chosen. Without an id, there is no such folder."""
    path = _mine(exchange) if exchange.data.get("id") else None
    if path is not None:
        exchange.app.rights.check_change(path)
        exchange.app.addons.shared.find(exchange.app.picker.describe(path)["id"])
    exchange.app.folder_book.prefer(path)
    return _changed(exchange)


ENDPOINTS: Iterable[Endpoint] = (
    Endpoint("GET", "/api/my-folders", get_my_folders),
    Endpoint("POST", "/api/my-folders/name", post_name),
    Endpoint("POST", "/api/my-folders/main", post_main),
)
