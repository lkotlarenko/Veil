# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Opens comics and books in a separate process. See core/workers.py for the protocol, and core/media/page_books.py for the files."""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path
from typing import Any

# This file is started alone, without anything of Veil. Let it find the rest of the source.
sys.path.append(str(Path(__file__).resolve().parents[3]))

from veil.addons.folio.drawing import draw
from veil.addons.folio.drawing import measure as measure_picture
from veil.core.media.page_books import COVER, MAX_PAGE, cover, fit, look, open_pages, page
from veil.core.media.picture_worker import open_plain, serve, shrink


def do(task: dict[str, Any]) -> bytes:
    if task["do"] == "shrink":  # A picture from the internet that was already saved.
        with open_plain(task["path"]) as file:
            return shrink(file, COVER, True)
    if task["do"] == "measure":  # Pictures that an extension works with.
        return json.dumps(measure_picture(task["path"])).encode()
    if task["do"] == "draw":
        return draw(int(task["width"]), int(task["height"]), task["steps"], task["paths"], bool(task["last"]))
    if task.get("kind") == "picture":  # A page from the internet.
        with open_plain(task["path"]) as file:
            return fit(io.BytesIO(file.read(MAX_PAGE)), int(task["edge"]))
    book = open_pages(task["kind"], task["path"])
    try:
        if task["do"] == "look":
            return look(book, bool(task["sizes"]))
        return (
            page(book, int(task["at"]), int(task["edge"]))
            if task["do"] == "page"
            else cover(book, int(task["at"]))
        )
    finally:
        book.close()


if __name__ == "__main__":
    serve(do)
