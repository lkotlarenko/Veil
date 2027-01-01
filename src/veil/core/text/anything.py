# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The words of every file that has some: texts, documents, PDFs, subtitles and tables."""

from __future__ import annotations

from veil.core.errors import Problem
from veil.core.i18n import t
from veil.core.inputs import InputFile
from veil.core.job import Job
from veil.core.sheets.reading import SheetReader
from veil.core.text.wording import WordReader, Words

KINDS = ("text", "code", "document", "table", "subtitle", "book")
ENDINGS = (".pdf",)  # Of the books, only these. Comics have no words.
MAX_FILE = 256 * 1024**2


def has_words(name: str, kind: str) -> bool:
    return kind in KINDS and (kind != "book" or name.lower().endswith(ENDINGS))


class FileWords:
    """Its helpers only start when there is something for them."""

    def __init__(self) -> None:
        self._words = WordReader()
        self._tables = SheetReader()

    def __enter__(self) -> FileWords:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def read(self, job: Job, file: InputFile, most: int) -> Words:
        if file.size > MAX_FILE:
            raise Problem(t("“{name}” is too large to read.", name=file.name), status=413)
        if file.kind == "table":
            tables = self._tables.read(file.path, job)
            text = "\n\n".join(
                "\n".join([*([table.name] if len(tables) > 1 else []), *(" | ".join(row) for row in table.rows)]) for table in tables
            )  # fmt: skip
            found = Words(text[:most], len(text))
        else:
            found = self._words.read(file.path, file.name, most, job)
        if not found.text.strip():
            raise Problem(t("There are no words in “{name}”. If it only has pictures of pages, let Scan read them first.", name=file.name))  # fmt: skip
        return found

    def close(self) -> None:
        self._words.close()
        self._tables.close()
