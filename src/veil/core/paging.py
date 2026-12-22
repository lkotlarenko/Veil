# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A list that a page reads piece by piece, so that polling never repeats items."""

from __future__ import annotations

import secrets
from collections.abc import Iterable
from typing import Any

MAX_PAGE = 500


class Feed:
    """Items that are only ever added at the end.

    A cursor names the list and the next position. Another filter or search needs
    a new Feed. Then old cursors no longer match, and the page starts again.
    """

    def __init__(self, items: Iterable[dict[str, Any]] = ()) -> None:
        self.id = secrets.token_hex(6)
        self.items = list(items)

    def page(self, cursor: str, limit: int | None = None) -> dict[str, Any]:
        """Return the items after ``cursor``. ``reset`` means: forget all earlier items."""
        name, _, number = cursor.partition(".")
        known = name == self.id and number.isascii() and number.isdigit() and len(number) < 12
        start = min(int(number), len(self.items)) if known else 0
        end = len(self.items) if limit is None else min(start + max(1, min(limit, MAX_PAGE)), len(self.items))
        return {
            "items": self.items[start:end],
            "cursor": f"{self.id}.{end}",
            "reset": not known,
            "more": end < len(self.items),
        }
