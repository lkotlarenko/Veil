# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What Veil knows about this addon before somebody opens it."""

from __future__ import annotations

from typing import TYPE_CHECKING

from veil.core.described import Described

if TYPE_CHECKING:
    from veil.core.contract import Addon


class AboutDownloader(Described):
    @classmethod
    def load(cls) -> type[Addon]:
        from veil.addons.downloader.addon import DownloaderAddon

        return DownloaderAddon
