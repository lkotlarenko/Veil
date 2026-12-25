# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Small pictures of people. Veil writes every one of them anew, so nothing hidden in a photo stays in it."""

from __future__ import annotations

import tempfile
from contextlib import closing
from pathlib import Path

from veil.core.errors import Problem
from veil.security.files import private_folder

MAX_SENT = 2 * 1024 * 1024  # What a page may send. It cuts out a small square before.
MAX_KEPT = 128 * 1024
EDGE, LOOK = 256, 1024
_MEMORY = 1024**3


def _ask(path: Path, edge: int, *, square: bool) -> bytes:
    # This happens a few times in the life of a Veil, so nothing for it is loaded at the start, and no helper stays for the next time.
    from veil.core.media.pictures import ask_for_picture, picture_workers

    with closing(picture_workers(1, _MEMORY)) as workers:
        return ask_for_picture(workers, {"path": str(path), "edge": edge, "square": square}, timeout=60.0)


def look(path: Path) -> bytes:
    """The whole picture in a size that fits on a page."""
    return _ask(path, LOOK, square=False)


def portrait(data: bytes, folder: Path) -> bytes:
    if len(data) > MAX_SENT:
        raise Problem("This picture is too large.", status=413)
    with tempfile.TemporaryDirectory(dir=private_folder(folder), prefix="portrait-") as place:
        path = Path(place) / "picture"
        path.write_bytes(data)
        made = _ask(path, EDGE, square=True)
    if not is_portrait(made):
        raise Problem("This picture could not be read. It may be damaged.")
    return made


def is_portrait(data: bytes) -> bool:
    """Whether this can be one that Veil made. It is also asked about pictures from a backup."""
    return 12 < len(data) <= MAX_KEPT and data[:4] == b"RIFF" and data[8:12] == b"WEBP"
