# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Writes subtitles for a video that was just downloaded. They belong to its content, so every tool of Veil finds them."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from veil.core.captions.making import SILENT, Making, Wish
from veil.core.captions.store import fingerprint
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.i18n import t
from veil.core.job import Job


class Subtitles:
    """``wish`` is what the job remembers, or None if nobody wants them."""

    def __init__(self, context: AddonContext, wish: dict[str, Any] | None) -> None:
        self._making = Making(context) if wish else None
        self._wish = Wish(**wish) if wish else None

    def make(self, job: Job, video: Path) -> str:
        """Return what is worth knowing. A video without subtitles is still a good video."""
        if self._making is None or self._wish is None:
            return ""
        try:
            made = self._making.make(job, fingerprint(video), video, self._wish)
        except Problem as problem:
            job.check()
            return t("Without subtitles: {why}", why=str(problem))
        return t("No one speaks in this video.") if made == SILENT else t("With subtitles from Veil.")
