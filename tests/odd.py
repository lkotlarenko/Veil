# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Takes something that is right, and puts something wrong into each place of it, one after the other."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

ODD: tuple[Any, ...] = (
    None, True, 0, -1, 10**400, 0.5, "", "x", "\x00", "9" * 40, [], [[]], [None], ["x"], {}, {"x": {}}, [{"id": []}],
)  # fmt: skip


def odd_ones(value: Any) -> Iterator[Any]:
    """Yield copies of ``value`` in which one part is missing or something else."""
    yield from ODD
    if isinstance(value, dict):
        for key, part in value.items():
            yield {name: other for name, other in value.items() if name != key}
            yield from ({**value, key: odd} for odd in odd_ones(part))
    elif isinstance(value, list):
        for at, part in enumerate(value[:3]):
            yield from ([*value[:at], odd, *value[at + 1 :]] for odd in odd_ones(part))
