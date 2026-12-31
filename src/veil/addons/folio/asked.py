# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Reads what a page of Folio asks for, and answers with a picture."""

from __future__ import annotations

import io
from collections.abc import Mapping
from typing import Any

from veil.addons.folio.schema import MAX_WORK_CHAPTERS
from veil.core.errors import Problem
from veil.core.routes import Call, StreamReply


def picture(data: bytes, media_type: str) -> StreamReply:
    file = io.BytesIO(data)
    return StreamReply(200, media_type, file.read, file.close, lambda: None, length=len(data), immutable=True)


def id_of(data: Mapping[str, Any], name: str = "id") -> int:
    """Read a number of the database. Anything else cannot exist."""
    value = data.get(name)
    if isinstance(value, str) and value.isascii() and value.isdigit() and len(value) < 16:
        return int(value)
    return value if type(value) is int and 0 < value < 10**15 else 0


def ids_of(call: Call) -> list[int]:
    ids = call.data.get("ids")
    if (
        not isinstance(ids, list)
        or not 1 <= len(ids) <= MAX_WORK_CHAPTERS
        or not all(type(i) is int for i in ids)
    ):
        raise Problem("Choose at least one chapter.")
    return ids
