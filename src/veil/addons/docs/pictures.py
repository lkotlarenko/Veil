# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Pictures in documents and on pages of PDFs.

Nothing that a browser or a file sends is kept as it is. A separate process reads every picture and writes it again, so
that only the picture itself is left. A picture that nothing shows any more goes away after a day.
"""

from __future__ import annotations

import json
import re
import secrets
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.filing import has_room
from veil.core.text.blocks import Block, walk
from veil.security.files import private_folder, write_private

MAX_PICTURES = 5000
MAX_ALL = 4 * 1024**3
LOOSE = 24 * 3600.0  # So long somebody can take back that a picture was deleted.
KEY = re.compile(r"[0-9a-f]{32}")
KINDS = {"png": "image/png", "jpg": "image/jpeg"}
_FORGET = (
    "DELETE FROM docs_pictures WHERE created < ? AND id NOT IN (SELECT picture FROM docs_shown)"
    " AND id NOT IN (SELECT picture FROM docs_placed)"
)


@dataclass(frozen=True)
class Kept:
    id: str
    kind: str
    size: int
    width: int
    height: int

    @property
    def media_type(self) -> str:
        return KINDS[self.kind]


def shown_in(blocks: list[Block]) -> set[str]:
    return {block["src"] for block in walk(blocks) if block["t"] == "img"}


class PictureStore:
    def __init__(self, database: Database, folder: Path) -> None:
        self._database = database
        self._folder = private_folder(folder)

    def find(self, key: object) -> Kept | None:
        if not isinstance(key, str) or not KEY.fullmatch(key):
            return None
        rows = self._database.read(
            "SELECT id, kind, size, width, height FROM docs_pictures WHERE id = ?", key
        )
        return Kept(**dict(rows[0])) if rows else None

    def file(self, picture: Kept) -> Path:
        return self._folder / f"{picture.id}.{picture.kind}"

    def add(self, about: dict[str, Any], data: bytes) -> Kept:
        """Keep a picture that the helper has written again."""
        self.tidy()
        used = self._database.read("SELECT COUNT(*) AS n, COALESCE(SUM(size), 0) AS size FROM docs_pictures")[
            0
        ]
        if used["n"] >= MAX_PICTURES or used["size"] + len(data) > MAX_ALL:
            raise Problem(
                "There is no more room for pictures in Docs. Delete some documents first.", status=507
            )
        if not has_room(self._folder, 2 * len(data)):
            raise Problem("There is not enough free disk space.", status=507)
        kept = Kept(
            secrets.token_hex(16), about["kind"], len(data), int(about["width"]), int(about["height"])
        )
        if kept.kind not in KINDS:
            raise Problem("This picture could not be read. It may be damaged.")
        write_private(self.file(kept), data)
        self._database.write(
            "INSERT INTO docs_pictures (id, kind, size, width, height, created) VALUES (?, ?, ?, ?, ?, ?)",
            kept.id, kept.kind, kept.size, kept.width, kept.height, time.time(),
        )  # fmt: skip
        return kept

    def tidy(self) -> None:
        """Forget pictures that nothing shows, and files that belong to none."""
        self._database.write(_FORGET, time.time() - LOOSE)
        known = {row["id"] for row in self._database.read("SELECT id FROM docs_pictures")}
        for file in self._folder.iterdir():
            if file.stem not in known and time.time() - file.stat().st_mtime > LOOSE:
                file.unlink(missing_ok=True)

    def about(self, keys: set[str]) -> dict[str, dict[str, int]]:
        """The sizes, so that the page can keep the room free."""
        return {key: {"w": kept.width, "h": kept.height} for key in sorted(keys) if (kept := self.find(key))}

    def restored(self) -> None:
        """After a backup came back: forget those without a file."""
        for row in self._database.read("SELECT id, kind FROM docs_pictures"):
            if not (self._folder / f"{row['id']}.{row['kind']}").is_file():
                self._database.write("DELETE FROM docs_pictures WHERE id = ?", row["id"])


def dumped(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
