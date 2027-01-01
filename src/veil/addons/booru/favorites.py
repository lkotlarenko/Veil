# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Saved posts as files on this computer, for whoever wants that. Nothing is ever deleted or replaced there."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from veil.addons.booru.definition import SourceDefinition
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.filing import save_new
from veil.core.shared import SharedFolder

INSIDE = "Board Favorites"
ON, DETAILS = "keep_favorites", "favorite_details"


class Favorites:
    def __init__(self, context: AddonContext) -> None:
        self._context = context

    @property
    def on(self) -> bool:
        return bool(self._context.settings.get(ON))

    @property
    def details(self) -> bool:
        return bool(self._context.settings.get(DETAILS))

    def _chosen(self) -> str:
        rows = self._context.database.read("SELECT folder FROM booru_favorites")
        return str(rows[0]["folder"]) if rows else ""

    def folder(self) -> SharedFolder | None:
        """The folder that somebody chose for this, or the default one, or the only one. Only folders this person may fill are there."""
        folders = self._context.shared.all()
        chosen = self._chosen()
        if chosen:  # If it is gone at the moment, the files must not end up somewhere else.
            return next((folder for folder in folders if folder.id == chosen), None)
        main = next((folder for folder in folders if self._context.shared.is_main(folder.path)), None)
        return main or (folders[0] if len(folders) == 1 else None)

    def choose(self, folder_id: str) -> None:
        """Without an id, it is the default folder again."""
        if folder_id:
            self._context.shared.find(folder_id)
        self._context.database.write("INSERT OR REPLACE INTO booru_favorites VALUES (1, ?)", folder_id)

    def state(self) -> dict[str, Any]:
        folder = self.folder()
        return {"on": self.on, "details": self.details, "folder": folder.name if folder else "", "chosen": bool(self._chosen()),
                "inside": INSIDE, "folders": [one.public() for one in self._context.shared.all()]}  # fmt: skip

    def needed(self) -> SharedFolder:
        folder = self.folder()
        if folder is None:
            raise Problem("Choose a folder for your favorites first.", code="no_folder")
        return folder


def there(target: Path, post: str) -> bool:
    """Whether a folder has the file of a post already, whatever it is called behind the number."""
    return any(
        path.name.startswith(f"{post} ") and path.suffix != ".json" and not path.name.startswith(".")
        for path in target.iterdir()
    )


def write_details(target: Path, name: str, definition: SourceDefinition, post: dict[str, Any]) -> None:
    """Put what the site says about a post beside its file, for other programs and for later."""
    number = str(post.get("id") or "").removeprefix("p")
    about = {
        "source": definition.alias, "id": number, "page": definition.post_url(number) if number.isdigit() else "",
        "file": post["url"], "tags": post.get("tags") or [],
    }  # fmt: skip
    data = json.dumps(about, ensure_ascii=False, indent=2).encode("utf-8", "replace")
    save_new(target, f"{name}.json", lambda out: out.write(data), lambda path: True)


def wanted(posts: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{name: post[name] for name in ("id", "url", "tags") if name in post} for post in posts]
