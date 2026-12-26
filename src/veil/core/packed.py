# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Files that are a ZIP file with XML inside, such as those of Word, OpenDocument and Excel. Nothing in them is trusted."""

from __future__ import annotations

import zipfile
import zlib
from typing import BinaryIO
from xml.etree.ElementTree import Element

from veil.core.media.picture_worker import Refused
from veil.core.xml import BadXml, read_xml

MAX_ENTRIES = 10_000
MAX_PART = 64 * 1024**2
MAX_TEXT = 128 * 1024**2  # Bytes of all texts of a file, unpacked.


class Packed:
    """A document that is a ZIP file. Nothing is unpacked to the disk, and names inside of it are only texts."""

    def __init__(self, file: BinaryIO) -> None:
        try:
            self._archive = zipfile.ZipFile(file)
        except (zipfile.BadZipFile, ValueError) as exc:
            file.seek(0)
            # Word locks a file with a password by putting it into an older kind of container.
            raise Refused(
                "locked" if file.read(8) == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" else "broken"
            ) from exc
        entries = self._archive.infolist()
        if len(entries) > MAX_ENTRIES:
            raise Refused("large")
        self._entries = {entry.filename.replace("\\", "/").lstrip("/"): entry for entry in entries}
        self._left = MAX_TEXT

    def read(self, name: str, most: int = MAX_PART) -> bytes | None:
        """Read one part. What it announces about its size is not trusted."""
        entry = self._entries.get(name)
        if entry is None:
            return None
        if entry.flag_bits & 1:
            raise Refused("locked")
        if entry.compress_type not in {zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED}:
            raise Refused("broken")
        try:
            with self._archive.open(entry) as part:
                data = part.read(most + 1)
        except (zipfile.BadZipFile, zlib.error, EOFError, OSError, ValueError) as exc:
            raise Refused("broken") from exc
        if len(data) > most:
            raise Refused("large")
        return data

    def tree(self, name: str) -> Element | None:
        data = self.read(name, min(MAX_PART, max(0, self._left)))
        if data is None:
            return None
        self._left -= len(data)
        try:
            return read_xml(data)
        except BadXml as exc:
            raise Refused("broken") from exc
