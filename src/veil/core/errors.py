# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Errors that are written for the user."""

from __future__ import annotations

from veil.core.i18n import t


class Problem(ValueError):
    """Something the user can read: what happened and what to do next.

    Every other exception is reported as an unexpected error, without its text.
    """

    status = 400
    code = ""

    def __init__(self, message: str, *, status: int = 0, code: str = "", retry_after: float = 0) -> None:
        super().__init__(message)
        self.status = status or self.status
        self.code = code or self.code
        self.retry_after = retry_after

    def __str__(self) -> str:
        return t(self.args[0])
