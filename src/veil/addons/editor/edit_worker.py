# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Draws edited pictures in a separate process. See core/workers.py for the protocol.

Pictures can be broken or made to attack the program that opens them, so the page
and the rest of Veil never open one. Paths come from Veil, never from a browser.
"""

from __future__ import annotations

import json
import sys
from collections import OrderedDict
from pathlib import Path
from typing import Any

# This file is started alone, without anything of Veil. Let it find the rest of the source.
sys.path.append(str(Path(__file__).resolve().parents[3]))

from PIL import Image

from veil.addons.editor.draw import render
from veil.addons.editor.fonts import MissingLetters
from veil.addons.editor.recipe import PLAIN
from veil.core.media.picture_details import inspect, notes_for, opened, relabel, save_options
from veil.core.media.picture_worker import WRITERS, Refused, encode, on_paper, open_upright, serve

COPIES = (512, 1600, 3200)  # Longer sides of the copies that previews are made from.
KEPT_COPIES = 6
STAMP_EDGE = 3000

_Copy = tuple[Image.Image, tuple[int, int], dict[str, Any]]
_copies: OrderedDict[tuple[Any, ...], _Copy] = OrderedDict()


def small_copy(path: str, edge: int) -> _Copy:
    """Open a smaller copy and remember it, because the next change follows soon."""
    state = Path(path).stat()
    key = (path, state.st_mtime_ns, state.st_size, edge)
    if key not in _copies:
        _copies[key] = open_upright(path, edge)
    _copies.move_to_end(key)
    while len(_copies) > KEPT_COPIES:
        _copies.popitem(last=False)
    return _copies[key]


def copy_edge(recipe: dict[str, Any], edge: int) -> int:
    """Return how large the copy must be, so that a cropped part is still sharp."""
    part = min(recipe["crop"][2:]) if recipe["crop"] else 0.7 if recipe["ratio"] or recipe["angle"] else 1.0
    return next((size for size in COPIES if size * part >= edge), COPIES[-1])


def preview(task: dict[str, Any], recipe: dict[str, Any], stamp: Image.Image | None) -> bytes:
    edge = int(task["edge"])
    picture, full, extra = small_copy(task["path"], copy_edge(recipe, edge))
    result = render(picture, full, recipe, stamp, edge)
    if not WRITERS[task["format"]][1]:
        result = on_paper(result)
    if result.mode == "RGBA":
        return encode(result, "WEBP", 88, dict(extra))
    return encode(result, "JPEG", 90, dict(extra))


def export(task: dict[str, Any], recipe: dict[str, Any], stamp: Image.Image | None) -> bytes:
    form, may_see_through, longest = WRITERS[task["format"]]
    picture, full, extra = open_upright(task["path"])
    keep, tags = bool(task["details"]), task["tags"]
    if keep or tags:
        with opened(task["path"]) as original:
            extra |= save_options(notes_for(original, form, keep, tags), form)
    result = render(picture, full, recipe, stamp)
    del picture
    if max(result.size) > longest:
        raise Refused("large")
    return encode(result if may_see_through else on_paper(result), form, int(task["quality"]), extra)


def change_details(task: dict[str, Any]) -> bytes:
    """Return the same picture with other details. The first byte tells whether it was encoded again."""
    try:
        return b"=" + relabel(task["path"], bool(task["details"]), task["tags"])
    except Refused as exc:
        if str(exc) != "again":
            raise
    return b"+" + export(task, dict(PLAIN), None)


def do(task: dict[str, Any]) -> bytes:
    if task["do"] == "inspect":
        return inspect(task["path"])
    if task["do"] == "relabel":
        return change_details(task)
    if task["do"] == "measure":
        _picture, full, _extra = small_copy(task["path"], COPIES[1])
        return json.dumps(full).encode()
    recipe = {**PLAIN, **task["recipe"]}
    try:
        stamp = small_copy(task["stamp"], STAMP_EDGE)[0] if task["stamp"] else None
    except Refused:
        raise
    except Exception:
        raise Refused("stamp") from None
    try:
        return preview(task, recipe, stamp) if task["do"] == "preview" else export(task, recipe, stamp)
    except MissingLetters:
        raise Refused("letters") from None


if __name__ == "__main__":
    serve(do)
