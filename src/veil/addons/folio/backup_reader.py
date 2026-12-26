# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Reads a backup of Folio or Aidoku in a process of its own. Somebody else could have made it.

It gets one line of JSON with the path, and writes one JSON object per line: ``{"shelves": [...], ...}``
first, then ``{"work": ...}`` for each work, and ``{"finished": true}`` or ``{"problem": ...}`` in the end.
Backups of Aidoku are translated into the format of Folio. Veil checks every value again, and this file
imports nothing of Veil.
"""

from __future__ import annotations

import json
import plistlib
import sys
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

MEMORY = 2 * 1024**3
MAX_FILE = 256 * 1024**2
FORMAT = "veil-folio"
STATES = {1: "ongoing", 2: "completed", 3: "cancelled", 4: "hiatus"}
MODES = {1: "rtl", 2: "ltr", 3: "strip", 4: "strip"}


class Unusable(Exception):
    """The text is a key of PROBLEMS in backup.py."""


def tell(**answer: Any) -> None:
    sys.stdout.write(json.dumps(answer) + "\n")


def limit_resources() -> None:
    """Let the system end this process if it needs too much. Windows does this from outside."""
    if sys.platform == "win32":
        return
    import resource

    for kind, value in ((resource.RLIMIT_AS, MEMORY), (resource.RLIMIT_FSIZE, 0), (resource.RLIMIT_CORE, 0)):
        try:
            resource.setrlimit(kind, (value, value))
        except (OSError, ValueError):
            pass  # macOS does not support every limit.


def rows(data: dict[str, Any], name: str) -> list[dict[str, Any]]:
    found = data.get(name)
    return [row for row in found if isinstance(row, dict)] if isinstance(found, list) else []


def moment(value: object) -> float:
    if isinstance(value, datetime):
        try:
            # Property lists have times without a zone, which always mean UTC.
            return max(0.0, (value if value.tzinfo else value.replace(tzinfo=UTC)).timestamp())
        except (OverflowError, OSError, ValueError):
            return 0.0
    return float(value) if isinstance(value, int | float) and 0 < value < 1e12 else 0.0


def show_own(data: dict[str, Any]) -> None:
    tell(**{name: data.get(name) for name in ("shelves", "feeds", "repositories")})
    for work in rows(data, "works"):
        tell(work=work)


def show_aidoku(data: dict[str, Any]) -> None:
    shelves = [
        item if isinstance(item, str) else item.get("title")
        for item in data.get("categories") or [] if isinstance(item, str | dict)
    ]  # fmt: skip
    tell(shelves=shelves, repositories=data.get("sourceLists") or [])
    kept = {(row.get("sourceId"), row.get("mangaId")): row for row in rows(data, "library")}
    chapters: dict[Any, list[dict[str, Any]]] = defaultdict(list)
    history: dict[Any, dict[Any, dict[str, Any]]] = defaultdict(dict)
    for row in rows(data, "chapters"):
        chapters[row.get("sourceId"), row.get("mangaId")].append(row)
    for row in rows(data, "history"):
        history[row.get("sourceId"), row.get("mangaId")][row.get("chapterId")] = row
    for manga in rows(data, "manga"):
        key = manga.get("sourceId"), manga.get("id")
        shelf, seen = kept.get(key), history.get(key, {})
        if shelf is None and not seen:
            continue
        # Aidoku has the newest chapter first.
        listed = sorted(chapters[key], key=lambda row: -int(row.get("sourceOrder") or 0))
        names = {row.get("id") for row in listed}
        listed += [{"id": name} for name in seen if name not in names]
        tell(work={
            "origin": f"ext:{key[0]}", "key": key[1], "title": manga.get("title"), "about": manga.get("desc"),
            "people": list(dict.fromkeys(name for name in (manga.get("author"), manga.get("artist")) if name)),
            "tags": manga.get("tags"), "cover": manga.get("cover"), "link": manga.get("url"),
            "state": STATES.get(manga.get("status") or 0, ""), "mode": MODES.get(manga.get("viewer") or 0, ""),
            "rating": int(manga.get("nsfw") or 0) + 1, "kept": shelf is not None,
            "added": moment((shelf or {}).get("dateAdded")), "opened": moment((shelf or {}).get("lastRead")),
            "shelves": (shelf or {}).get("categories") or [],
            "chapters": [describe(row, seen.get(row.get("id"), {})) for row in listed],
        })  # fmt: skip


def describe(row: dict[str, Any], seen: dict[str, Any]) -> dict[str, Any]:
    numbers = {
        name: value if isinstance(value := row.get(name), int | float) and value >= 0 else None
        for name in ("chapter", "volume")
    }
    return {
        "key": row.get("id"), "title": row.get("title"), "number": numbers["chapter"], "volume": numbers["volume"],
        "language": row.get("lang"), "team": row.get("scanlator"), "link": row.get("url"),
        "published": moment(row.get("dateUploaded")), "locked": bool(row.get("locked")),
        "read": bool(seen.get("completed")), "opened": moment(seen.get("dateRead")),
        "page": max(0, int(seen.get("progress") or 0) - 1), "pages": max(0, int(seen.get("total") or 0)),
    }  # fmt: skip


def main() -> None:
    limit_resources()
    task = json.loads(sys.stdin.buffer.readline())
    path = Path(task["path"])
    if path.stat().st_size > MAX_FILE:
        raise Unusable("large")
    raw = path.read_bytes()
    try:
        data = json.loads(raw) if raw.lstrip()[:1] == b"{" else plistlib.loads(raw)
    except Exception as exc:
        raise Unusable("damaged") from exc
    if not isinstance(data, dict):
        raise Unusable("other")
    if data.get("format") == FORMAT:
        if data.get("version") != 1:
            raise Unusable("newer")
        show_own(data)
    elif isinstance(data.get("library"), list) and isinstance(data.get("manga"), list):
        show_aidoku(data)
    else:
        raise Unusable("other")
    tell(finished=True)


if __name__ == "__main__":
    try:
        main()
    except Unusable as problem:
        tell(problem=str(problem))
    except (MemoryError, RecursionError):
        tell(problem="large")
    except (ValueError, TypeError, OverflowError, OSError, AttributeError):
        tell(problem="damaged")
