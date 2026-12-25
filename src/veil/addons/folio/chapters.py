# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A chapter: as a source describes it, and as the page gets it."""

from __future__ import annotations

import zlib
from dataclasses import dataclass
from typing import Any

from veil.core.i18n import t


@dataclass(frozen=True)
class Chapter:
    """A chapter as a source describes it. ``extra`` is only for the source itself."""

    key: str
    title: str = ""
    number: float | None = None
    volume: float | None = None
    language: str = ""
    team: str = ""
    published: float = 0.0
    link: str = ""
    locked: bool = False
    pages: int = 0
    extra: str = ""


def hash_of(text: str) -> int:
    """Return a short number that changes with the text, and is the same after a restart."""
    return zlib.crc32(text.encode())


def chapter_name(row: Any, *, short: bool = False) -> str:
    """Name a chapter for people. The same as chapterName in ui/parts.js."""
    parts = [
        f"{word} {row[name]:g}"
        for name, word in (("volume", t("Volume")), ("number", t("Chapter")))
        if row[name] is not None
    ]
    return " – ".join(filter(None, (", ".join(parts), row["title"]))) or ("" if short else t("All pages"))


def entry(row: Any) -> dict[str, Any]:
    return {
        "chapter": public_chapter(row), "work": row["work"], "title": row["work_title"], "opened": row["opened"],
        "cover": f"/api/addons/folio/cover/{row['work']}?v={int(row['modified'])}-{hash_of(row['cover'])}",
    }  # fmt: skip


def public_chapter(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"], "work": row["work"], "title": row["title"], "number": row["number"], "volume": row["volume"],
        "language": row["language"], "team": row["team"], "published": row["published"], "locked": bool(row["locked"]),
        "pages": row["pages"], "page": row["page"], "read": bool(row["read"]), "problem": row["problem"],
        "opened": row["opened"], "online": row["kind"] == "online", "here": row["kind"] != "online" or bool(row["file"]),
    }  # fmt: skip
