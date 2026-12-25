# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Asks the locked-in helper for everything that has to do with the inside of a PDF."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from veil.core.errors import Problem
from veil.core.i18n import N, t
from veil.core.inputs import InputFile
from veil.core.jobs import Job
from veil.core.media.cache import PictureCache
from veil.core.media.pictures import ask_for_picture
from veil.core.workers import WorkerPool
from veil.security.files import private_folder

SCRIPT = Path(__file__).resolve().with_name("pdf_worker.py")
MEMORY = 3 * 1024**3
MAX_FILE = 1024**3  # The same as in pdf_worker.py. Importing that would load its libraries here.
LOOK_TIMEOUT = 30.0
WORK_TIMEOUT = 300.0
MAX_CACHE = 256 * 1024**2
THUMB, LARGE = 320, 1600
ROOM = 64 * 1024**2
GROWTH = 6  # A PDF packs its descriptions. Unpacked, they are larger, but never by this much.
PROBLEMS = {
    b"": N("This PDF could not be opened. It may be damaged."),
    b"?broken": N("This file is damaged or no PDF."),
    b"?locked": N(
        "This PDF is protected with a password. Open it in your PDF reader and save a copy without one, if you may."
    ),
    b"?protected": N("The author of this PDF protected it against changes. Veil does not get around that."),
    b"?empty": N("There are no pages in this PDF."),
    b"?crowded": N("This PDF has more than 3,000 pages."),
    b"?large": N("This would become too large. Choose fewer pages or a smaller size."),
    b"?missing": N("This page does not exist."),
    b"?unclean": N("Veil could not take out all hidden details of this PDF, so it made no copy."),
    b"?moving": N("Moving pictures cannot become a page."),
}


@dataclass(frozen=True)
class Layout:
    """How a picture lies on its page. ``size`` is a paper or ``picture``, and the margin is in points."""

    size: str = "a4"
    margin: int = 0


def is_pdf(file: InputFile) -> bool:
    return Path(file.name).suffix.lower() == ".pdf"


class Papers:
    """Looking and long work have their own helpers, so that a task never blocks the page."""

    def __init__(self, folder: Path) -> None:
        self._folder = folder
        self._cache = PictureCache(folder / "pages", MAX_CACHE)
        self._looking = WorkerPool(SCRIPT, parallel=2, memory=MEMORY)
        self._working = WorkerPool(SCRIPT, parallel=2, memory=MEMORY)

    def close(self) -> None:
        self._looking.close()
        self._working.close()

    def _look(self, task: dict[str, Any]) -> bytes:
        return ask_for_picture(self._looking, task, None, LOOK_TIMEOUT, PROBLEMS)

    def _work(self, task: dict[str, Any], job: Job | None) -> bytes:
        return ask_for_picture(self._working, task, job, WORK_TIMEOUT, PROBLEMS)

    @staticmethod
    def check(file: InputFile) -> InputFile:
        if file.size > MAX_FILE:
            raise Problem(t("“{name}” is larger than 1 GB.", name=file.name), status=413)
        return file

    def look(self, file: InputFile) -> dict[str, Any]:
        return dict(json.loads(self._look({"do": "look", "path": str(self.check(file).path)})))

    def page(self, file: InputFile, at: int, large: bool) -> bytes:
        """Return a page as a WebP. Small ones are kept."""
        task = {"do": "draw", "path": str(self.check(file).path), "at": at, "edge": LARGE if large else THUMB,
                "form": "WEBP", "quality": 85 if large else 75, "dots": 0}  # fmt: skip
        if file.kind == "image":
            task["do"] = "small"
        if large:
            return self._look(task)
        info = file.path.stat()
        target = self._cache.place(f"{file.path}\0{info.st_size}\0{info.st_mtime_ns}\0{at}")
        if not target.is_file():
            data = self._look(task)
            self._cache.write(target, data)
            return data
        return target.read_bytes()

    def picture(self, job: Job, file: InputFile, at: int, form: str, dots: int) -> bytes:
        task = {"do": "draw", "path": str(file.path), "at": at, "edge": 0, "form": form, "quality": 92, "dots": dots}  # fmt: skip
        return self._work(task, job)

    def make(self, job: Job | None, folder: Path, files: Sequence[InputFile], pages: Sequence[Sequence[int]],
             layout: Layout, *, comments: bool = True, squeeze: tuple[int, int] | None = None,
             tell: Any = lambda part: None) -> tuple[Path, dict[str, int]]:  # fmt: skip
        """Write a new, clean PDF. Return it with what was taken out.

        A page is the number of its file, its place there and how far it is turned. With ``squeeze``, pictures
        get at most this long side and this quality.
        """
        raw, out = folder / "raw.pdf", folder / "clean.pdf"
        limit = min(MAX_FILE, sum(file.size for file in files) * GROWTH + ROOM)
        sources = [{"path": str(file.path), "kind": "pdf" if is_pdf(file) else "image"} for file in files]
        self._work({"do": "join", "out": str(raw), "sources": sources, "pages": [list(page) for page in pages],
                    "paper": {"size": layout.size, "margin": layout.margin}, "limit": limit}, job)  # fmt: skip
        used = raw.stat().st_size
        if job is not None:
            job.check(used)
        smaller: dict[str, str] = {}
        if squeeze is not None and job is not None:
            smaller, more = self._squeeze(job, raw, squeeze, tell)
            used += more
        answer = self._work({"do": "finish", "path": str(raw), "out": str(out), "comments": comments,
                             "smaller": smaller, "limit": limit}, job)  # fmt: skip
        if job is not None:
            job.check(out.stat().st_size)
            job.forget_bytes(used)  # They end with this folder.
        return out, {str(name): int(count) for name, count in json.loads(answer).items()}

    def _squeeze(
        self, job: Job, raw: Path, squeeze: tuple[int, int], tell: Any
    ) -> tuple[dict[str, str], int]:
        """Write smaller copies of the pictures, one after another. Return them and their size."""
        numbers = json.loads(self._work({"do": "pictures", "path": str(raw)}, job))
        smaller: dict[str, str] = {}
        size = 0
        for done, number in enumerate(numbers):
            tell(done / max(1, len(numbers)))
            data = self._work({"do": "shrink", "path": str(raw), "number": number, "edge": squeeze[0],
                               "quality": squeeze[1]}, job)  # fmt: skip
            if data == b"-":
                continue
            job.check(len(data))
            size += len(data)
            target = raw.with_name(f"{int(number)}.jpg")
            target.write_bytes(data)
            smaller[str(int(number))] = str(target)
        return smaller, size

    def inspect(self, file: InputFile, folder: Path) -> dict[str, int]:
        """Find out what is hidden in a PDF by cleaning a copy that nobody keeps."""
        pages = self.look(file)["pages"]
        return self.make(None, private_folder(folder), [file], [(0, at, 0) for at in range(pages)], Layout())[
            1
        ]
