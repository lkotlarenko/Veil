# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What somebody looked for last, so that a long list can be sent in parts."""

from __future__ import annotations

import secrets
import threading
from array import array
from collections import OrderedDict

from veil.core.errors import Problem

MAX_LISTS = 3
MAX_PAGE = 200


class GalleryLists:
    """The newest results of one browser: only numbers, so that long lists stay small."""

    def __init__(self) -> None:
        self._lists: OrderedDict[str, array[int]] = OrderedDict()
        self._lock = threading.Lock()

    def add(self, ids: array[int]) -> str:
        name = secrets.token_hex(8)
        with self._lock:
            self._lists[name] = ids
            while len(self._lists) > MAX_LISTS:
                self._lists.popitem(last=False)
        return name

    def all(self, name: str) -> array[int]:
        with self._lock:
            ids = self._lists.get(name)
        if ids is None:
            raise Problem("This list is out of date.", status=409, code="list_gone")
        return ids

    def part(self, name: str, start: int, count: int) -> list[int]:
        ids = self.all(name)
        start = max(0, start)
        return ids[start : start + max(1, min(count, MAX_PAGE))].tolist()
