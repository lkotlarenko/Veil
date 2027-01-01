# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What somebody attached to a question: plain copies of pictures, and the words of everything else."""

from __future__ import annotations

import secrets
import time
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
from typing import Any

from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.i18n import t
from veil.core.inputs import InputFile
from veil.core.job import Job
from veil.core.media.pictures import ask_for_picture, picture_workers
from veil.core.text.anything import KINDS as WITH_WORDS
from veil.core.text.anything import MAX_FILE, FileWords
from veil.security.files import private_folder

KINDS = ("image", *WITH_WORDS)
MAX_IN_MESSAGE = 10
MAX_WORDS = 400_000  # Characters of one file. That is more than nearly every model can remember.
EDGE = 1280  # Models look at less. More would only take longer.
MEMORY = 1024**3
LOOSE = 86400.0  # A file that was attached and never sent goes after a day.


class ChatFiles:
    """All methods may be called by any thread."""

    def __init__(self, database: Database, folder: Path) -> None:
        self._database = database
        self._folder = private_folder(folder)
        self.tidy()

    def path(self, file_id: str) -> Path:
        path = self._folder / f"{file_id}.jpg"
        if self.get([file_id])[0]["kind"] != "image" or not path.is_file():
            raise Problem("This picture is not there any more.", status=404)
        return path

    def get(self, ids: object) -> list[Any]:
        """Return what belongs to these ids, in the same order."""
        if not isinstance(ids, list) or len(ids) > MAX_IN_MESSAGE or any(not isinstance(one, str) for one in ids) or len(set(ids)) != len(ids):  # fmt: skip
            raise Problem(t("Attach up to {most} files to one question.", most=MAX_IN_MESSAGE))
        found = {row["id"]: row for one in ids for row in self._database.read("SELECT * FROM chat_files WHERE id = ?", one)}  # fmt: skip
        if len(found) != len(ids):
            raise Problem("One of the files is not there any more. Attach it again.", status=404)
        return [found[one] for one in ids]

    @staticmethod
    def shown(row: Any) -> dict[str, Any]:
        return {"id": row["id"], "name": row["name"], "kind": row["kind"], "size": row["size"], "cut": row["whole"] > len(row["text"]),
                "letters": row["whole"], "picture": f"/api/addons/chat/picture/{row['id']}" if row["kind"] == "image" else ""}  # fmt: skip

    def read(self, job: Job, files: Sequence[InputFile]) -> list[str]:
        """Take over files. Only what a model can use is kept, never the file itself."""
        made: list[str] = []
        with Readers() as readers:
            for number, file in enumerate(files):
                job.check()
                job.progress(done=number, current=file.name)
                made.append(self._keep(file, *readers.read(job, file)))
        job.progress(done=len(files))
        return made

    def _keep(self, file: InputFile, text: str, whole: int, picture: bytes) -> str:
        file_id = secrets.token_hex(16)
        if picture:
            (self._folder / f"{file_id}.jpg").write_bytes(picture)
        self._database.write(
            "INSERT INTO chat_files VALUES (?, ?, ?, ?, ?, ?, ?)", file_id, file.name[:200], "image" if picture else "text",
            len(picture) or file.size, text, whole, time.time(),
        )  # fmt: skip
        return file_id

    def tidy(self) -> None:
        """Delete what no message has any more."""
        with self._database.transaction():
            loose = [row["id"] for row in self._database.read(
                "SELECT id FROM chat_files WHERE created < ? AND NOT EXISTS (SELECT 1 FROM chat_attached WHERE file = chat_files.id)",
                time.time() - LOOSE,
            )]  # fmt: skip
            self._forget(loose)
        known = {row["id"] for row in self._database.read("SELECT id FROM chat_files WHERE kind = 'image'")}
        for path in self._folder.glob("*.jpg"):
            if path.stem not in known:
                path.unlink(missing_ok=True)

    def released(self, ids: Iterable[str]) -> None:
        """Messages with these files were deleted. Others may still have them."""
        with self._database.transaction():
            gone = [one for one in set(ids) if not self._database.read("SELECT 1 FROM chat_attached WHERE file = ? LIMIT 1", one)]  # fmt: skip
            self._forget(gone)
        for one in gone:
            (self._folder / f"{one}.jpg").unlink(missing_ok=True)

    def _forget(self, ids: Iterable[str]) -> None:
        for one in ids:
            self._database.write("DELETE FROM chat_files WHERE id = ?", one)


class Readers:
    """The helpers that open files. Each one only starts if there is something for it."""

    def __init__(self) -> None:
        self._words = FileWords()
        self._pictures = picture_workers(1, MEMORY)
        self._close: list[Callable[[], None]] = [self._words.close, self._pictures.close]

    def __enter__(self) -> Readers:
        return self

    def __exit__(self, *_: object) -> None:
        for close in self._close:
            close()

    def read(self, job: Job, file: InputFile) -> tuple[str, int, bytes]:
        """Return the words of a file with their number, or a plain JPG."""
        if file.kind != "image":
            found = self._words.read(job, file, MAX_WORDS)
            return found.text, found.whole, b""
        if file.size > MAX_FILE:
            raise Problem(t("“{name}” is too large to read.", name=file.name), status=413)
        return "", 0, ask_for_picture(self._pictures, {"do": "still", "path": str(file.path), "edge": EDGE}, job)  # fmt: skip
