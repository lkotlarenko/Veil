# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Asks the helper processes for previews and finished pictures."""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from types import MappingProxyType
from typing import Any

from veil.addons.editor.recipe import PLAIN
from veil.addons.editor.shape import result_size
from veil.core.errors import Problem
from veil.core.i18n import N
from veil.core.inputs import InputFiles
from veil.core.jobs import Job
from veil.core.media.metadata import Details
from veil.core.media.pictures import PICTURE_FORMATS, ask_for_picture, picture_workers

SCRIPT = Path(__file__).resolve().with_name("edit_worker.py")
EDGES = (240, 800, 1600, 2400)  # Longer sides of previews.
PREVIEW_TIMEOUT = 45.0
PREVIEW_MEMORY = 2 * 1024**3
SAME = "same"
_OWN_FORMATS = {".png": "png", ".webp": "webp", ".avif": "avif"}
PROBLEMS = {
    b"?stamp": N("The picture for the watermark could not be read. Choose another one."),
    b"?details": N("These details are too long for a picture. Please make the texts shorter."),
    b"?letters": N("This computer has no font with all letters of your watermark. Please change the text."),
}


def form_for(name: str, chosen: str) -> str:
    """Return the ending of the result. Photos of phones and old formats become JPG."""
    if chosen == SAME:
        return _OWN_FORMATS.get(Path(name).suffix.lower(), "jpg")
    if chosen not in PICTURE_FORMATS:
        raise Problem("Choose a format.")
    return chosen


class Engine:
    """Previews and exports have their own helpers, so that a long export never blocks the page."""

    def __init__(self, inputs: InputFiles) -> None:
        self._inputs = inputs
        self._previews = picture_workers(2, PREVIEW_MEMORY, SCRIPT)
        self._exports = picture_workers(2, script=SCRIPT)

    def _task(self, kind: str, path: Path, recipe: dict[str, Any], **more: Any) -> dict[str, Any]:
        mark = recipe.get("mark")
        stamp = self.stamp(mark["ref"]) if mark and mark["kind"] == "picture" else ""
        return {"do": kind, "path": str(path), "recipe": recipe, "stamp": str(stamp), **more}

    def stamp(self, ref: str) -> Path:
        """Find the picture of a watermark. Like every file, it is checked again each time."""
        try:
            file = self._inputs.open(ref)
        except Problem:
            file = None
        if file is None or file.kind != "image":
            raise Problem("The picture for the watermark is not there any more. Choose it again.")
        return file.path

    def measure(self, path: Path, recipe: dict[str, Any]) -> tuple[int, int]:
        """Return width and height of the finished picture."""
        data = ask_for_picture(self._previews, {"do": "measure", "path": str(path)}, timeout=PREVIEW_TIMEOUT)
        width, height = json.loads(data)
        return result_size(int(width), int(height), {**PLAIN, **recipe})

    def preview(self, path: Path, recipe: dict[str, Any], edge: int, form: str) -> tuple[bytes, str]:
        """Return a small version of the result and its media type."""
        task = self._task("preview", path, recipe, edge=edge, format=form)
        data = ask_for_picture(self._previews, task, timeout=PREVIEW_TIMEOUT, problems=PROBLEMS)
        return data, "image/webp" if data[:4] == b"RIFF" else "image/jpeg"

    def export(self, job: Job, path: Path, recipe: dict[str, Any], form: str, keep: bool,
               tags: Mapping[str, str] = MappingProxyType({})) -> bytes:  # fmt: skip
        """Return the finished picture. ``keep`` carries its details over, and ``tags`` are written then."""
        task = self._task(
            "export", path, recipe, format=form, quality=PICTURE_FORMATS[form].quality, details=keep,
            tags=dict(tags),
        )  # fmt: skip
        return ask_for_picture(self._exports, task, job, problems=PROBLEMS)

    def inspect(self, path: Path) -> dict[str, Any]:
        """Return what a picture says about itself."""
        data = ask_for_picture(self._previews, {"do": "inspect", "path": str(path)}, timeout=PREVIEW_TIMEOUT)
        return dict(json.loads(data))

    def relabel(self, job: Job, path: Path, form: str, details: Details) -> tuple[bytes, bool]:
        """Return the same picture with other details, and whether it had to be encoded again, as ``form``."""
        task = {
            "do": "relabel", "path": str(path), "format": form, "quality": PICTURE_FORMATS[form].quality,
            "details": details.keep, "tags": dict(details.fields),
        }  # fmt: skip
        data = ask_for_picture(self._exports, task, job, problems=PROBLEMS)
        return data[1:], data[:1] != b"="

    def close(self) -> None:
        self._previews.close()
        self._exports.close()
