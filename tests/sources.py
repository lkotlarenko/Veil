# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The parts of an addon with files that most tests do not need."""

from __future__ import annotations

from typing import Any

from veil.core.inputs import FilePage


class SingleFiles:
    """Offers no whole folders, and no way to change anything."""

    def find_files(self, *_: Any) -> FilePage:
        return FilePage([], 0)

    def add_beside(self, *_: Any) -> str:
        raise NotImplementedError

    def offered_folders(self) -> list[Any]:
        return []

    def offered_folder(self, folder_id: str) -> None:
        return None

    def files_below(self, *_: Any) -> FilePage:
        return FilePage([], 0)

    def swap_file(self, *_: Any) -> str:
        raise NotImplementedError
