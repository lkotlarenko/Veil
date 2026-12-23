# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Pictures that arrive in pieces."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from veil.core.errors import Problem
from veil.core.media import arriving
from veil.core.media.arriving import Arrivals


def test_only_a_complete_picture_counts(tmp_path: Path) -> None:
    seen: list[bytes] = []

    def done(path: Path) -> dict[str, Any]:
        seen.append(path.read_bytes())
        return {}

    arrivals = Arrivals(tmp_path / "arriving", 1)
    short = arrivals.receive(5, done)
    short.write(b"abc")
    with pytest.raises(Problem, match="completely"):
        short.finish()
    short.close()
    long = arrivals.receive(3, done)
    with pytest.raises(Problem, match="announced"):
        long.write(b"abcd")
    long.close()
    assert not seen
    right = arrivals.receive(3, done)
    with pytest.raises(Problem, match="busy"):
        arrivals.receive(3, done)
    right.write(b"abc")
    right.finish()
    right.close()
    assert seen == [b"abc"]
    assert not list((tmp_path / "arriving").iterdir())
    for size in (0, -1, arriving.MAX_PHOTO + 1):
        with pytest.raises(Problem):
            arrivals.receive(size, done)
