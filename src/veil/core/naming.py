# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""How people expect names to be ordered."""

from __future__ import annotations

import re

_DIGITS = re.compile(r"\d+")


def natural(name: str) -> str:
    """Return a text to sort by, so that "picture 9" comes before "picture 10"."""
    return _DIGITS.sub(lambda match: match[0].lstrip("0").zfill(12), name.casefold())
