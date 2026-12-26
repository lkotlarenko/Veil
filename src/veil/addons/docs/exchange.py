# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Asks the locked-in helper to open files of other programs, and to write documents and PDFs."""

from __future__ import annotations

import json
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from veil.addons.docs.pictures import PictureStore, shown_in
from veil.core.errors import Problem
from veil.core.i18n import N, language
from veil.core.jobs import Job
from veil.core.media.pictures import ask_for_picture
from veil.core.pdf.paper import PROBLEMS as PDF_PROBLEMS
from veil.core.text.blocks import Block, walk
from veil.core.workers import WorkerPool
from veil.security.files import private_folder, write_private

SCRIPT = Path(__file__).resolve().with_name("docs_worker.py")
MEMORY = 3 * 1024**3
QUICK, WORK = 60.0, 600.0
MAX_FILE = 256 * 1024**2
MAX_PASTE = 8 * 1024**2
ROOM = 128 * 1024**2
READS = {
    ".docx": "docx",
    ".odt": "odt",
    ".html": "html",
    ".htm": "html",
    ".md": "md",
    ".txt": "txt",
    ".log": "txt",
}
WRITES = {
    "docx": N("Word document"), "odt": N("OpenDocument text"), "pdf": "PDF", "html": N("Web page"), "md": "Markdown", "txt": N("Plain text"),
}  # fmt: skip
_BROKEN = N("This file could not be read. It may be damaged, or be something else than its name says.")
PROBLEMS = {
    b"": _BROKEN, b"?broken": _BROKEN,
    b"?locked": N("This file is protected with a password. Open it in its own program and save a copy without one."),
    b"?large": N("This file is too large for Docs."),
    b"?picture": N("This picture could not be read. It may be damaged."),
    b"?crowded": N("This document has more than 3,000 pages. Split it into two."),
}  # fmt: skip
_PAPER = {**PDF_PROBLEMS, b"?large": N("This PDF would become too large.")}


class Exchange:
    """Looking and long work have their own helpers, so that a task never blocks the page."""

    def __init__(self, pictures: PictureStore, cache: Path) -> None:
        self._pictures = pictures
        self._cache = private_folder(cache)
        self._quick = WorkerPool(SCRIPT, parallel=1, memory=MEMORY)
        self._work = WorkerPool(SCRIPT, parallel=1, memory=MEMORY)

    def close(self) -> None:
        self._quick.close()
        self._work.close()

    # --- Reading ---

    def picture(self, path: Path) -> dict[str, Any]:
        """Keep a picture. Return its key and size."""
        about, (data,) = _unpacked(ask_for_picture(self._quick, {"do": "picture", "path": str(path)}, None, QUICK, PROBLEMS))  # fmt: skip
        kept = self._pictures.add(about, data)
        return {"id": kept.id, "w": kept.width, "h": kept.height}

    def read(self, job: Job, path: Path, name: str) -> dict[str, Any]:
        """The title, look and blocks of a file. Its pictures are kept already."""
        kind = READS.get(Path(name).suffix.lower())
        if kind is None:
            raise Problem("Docs does not know this kind of file.")
        if path.stat().st_size > MAX_FILE:
            raise Problem(PROBLEMS[b"?large"], status=413)
        return self._taken(ask_for_picture(self._work, {"do": "read", "path": str(path), "kind": kind}, job, WORK, PROBLEMS))  # fmt: skip

    def paste(self, html: str) -> dict[str, Any]:
        with tempfile.TemporaryDirectory(dir=self._cache) as folder:
            place = Path(folder) / "paste"
            place.write_bytes(html.encode("utf-8", "replace"))
            return self._taken(
                ask_for_picture(self._quick, {"do": "paste", "path": str(place)}, None, QUICK, PROBLEMS)
            )

    def _taken(self, answer: bytes) -> dict[str, Any]:
        """Give the pictures of a file keys of Veil. The blocks are checked when the document is saved."""
        about, parts = _unpacked(answer)
        keys = {
            key: self._pictures.add(found, parts[found["part"]]).id
            for key, found in about["pictures"].items()
        }
        for block in walk(about["blocks"]):
            if block["t"] == "img":
                block["src"] = keys.get(block["src"], "")
        return {"title": about["title"], "look": about["look"], "blocks": about["blocks"]}

    # --- Writing ---

    def write(self, job: Job, folder: Path, title: str, blocks: list[Block], look: Mapping[str, Any], form: str) -> tuple[Path, int]:  # fmt: skip
        """Write a document as a file. The second value is how many letters no font of this computer has."""
        places, size = self._places(shown_in(blocks))
        source, out = folder / "document.json", folder / f"made.{form}"
        write_private(source, json.dumps({"title": title, "blocks": blocks, "look": dict(look), "language": language()}).encode())  # fmt: skip
        task = {"do": "write", "source": str(source), "out": str(out), "form": form, "pictures": places, "limit": min(1024**3, 3 * size + ROOM)}  # fmt: skip
        answer = json.loads(ask_for_picture(self._work, task, job, WORK, PROBLEMS))
        job.check(out.stat().st_size)
        return out, int(answer["missing"])

    def _places(self, keys: set[str]) -> tuple[dict[str, str], int]:
        found = [kept for key in keys if (kept := self._pictures.find(key))]
        return {kept.id: str(self._pictures.file(kept)) for kept in found}, sum(kept.size for kept in found)

    def fields(self, path: Path) -> list[dict[str, Any]]:
        """The fields of a form."""
        return list(
            json.loads(ask_for_picture(self._quick, {"do": "fields", "path": str(path)}, None, QUICK, _PAPER))
        )

    def paper(
        self, job: Job, folder: Path, paper: Mapping[str, Any], places: Mapping[str, Path]
    ) -> tuple[Path, int]:
        """Write the PDF of a project. ``places`` has the files of its sources."""
        used = list(dict.fromkeys(page["s"] for page in paper["pages"] if page["s"]))
        plan = {
            "sources": [{"path": str(places[source]), "values": paper["values"].get(source, {})} for source in used],
            "pages": [
                {"source": used.index(page["s"]) if page["s"] else None, "at": page["at"], "turn": page["turn"], "size": page.get("size"), "items": page["items"]}
                for page in paper["pages"]
            ],
        }  # fmt: skip
        pictures, size = self._places({item["src"] for page in paper["pages"] for item in page["items"] if item["k"] == "image"})  # fmt: skip
        size += sum(places[source].stat().st_size for source in used)
        source, out = folder / "plan.json", folder / "made.pdf"
        write_private(source, json.dumps(plan).encode())
        task = {"do": "paper", "plan": str(source), "out": str(out), "pictures": pictures, "limit": min(1024**3, 6 * size + ROOM)}  # fmt: skip
        answer = json.loads(ask_for_picture(self._work, task, job, WORK, _PAPER))
        job.check(out.stat().st_size)
        return out, int(answer["missing"])


def _unpacked(answer: bytes) -> tuple[dict[str, Any], list[bytes]]:
    """The counterpart of ``packed`` in docs_worker.py."""
    end = 4 + int.from_bytes(answer[:4], "big")
    about = json.loads(answer[4:end])
    parts = []
    for size in about.pop("sizes"):
        parts.append(answer[end : end + size])
        end += size
    return about, parts
