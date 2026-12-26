# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Archives whose list of files is fine, but whose content is torn. Every reader says so, and none ends in an internal error."""

from __future__ import annotations

import io
import zipfile
from collections.abc import Callable
from pathlib import Path

import pytest

from tests.cards import write_package
from tests.test_cards_packages import NOTES, cards, refused
from veil.addons.books.formats.epub import Epub
from veil.addons.books.formats.fb2 import unpacked
from veil.addons.cards.addon import CardsAddon
from veil.addons.health import export_worker
from veil.core.media.picture_worker import Refused
from veil.core.packed import Packed
from veil.security.unpack import BadArchive, unpack_zip

__all__ = ["cards"]


def tear(data: bytes, *names: str) -> bytes:
    """Give files in an archive a beginning that no program for packing writes."""
    torn = bytearray(data)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for entry in archive.infolist():
            if names and entry.filename not in names:
                continue
            assert entry.compress_type == zipfile.ZIP_DEFLATED
            at = entry.header_offset
            start = at + 30 + int.from_bytes(data[at + 26 : at + 28], "little") + int.from_bytes(data[at + 28 : at + 30], "little")  # fmt: skip
            torn[start] = 0x07
    return bytes(torn)


def packed(name: str) -> bytes:
    file = io.BytesIO()
    with zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(name, b"some words that are packed, " * 50)
    return tear(file.getvalue())


def of_health(file: Path) -> object:
    return export_worker.do({"path": str(file), "folder": str(file.parent)})


READERS: dict[str, tuple[str, Callable[[Path], object]]] = {
    "document": ("word/document.xml", lambda file: Packed(io.BytesIO(file.read_bytes())).read("word/document.xml")),
    "epub": ("META-INF/container.xml", lambda file: Epub(io.BytesIO(file.read_bytes())).part("META-INF/container.xml")),
    "fb2": ("book.fb2", lambda file: unpacked(io.BytesIO(file.read_bytes()))),
    "health of an iPhone": ("export.xml", of_health),
    "health of Android": ("health_connect_export.db", of_health),
}  # fmt: skip


@pytest.mark.parametrize("kind", READERS)
def test_a_torn_file_is_called_broken(tmp_path: Path, kind: str) -> None:
    name, read = READERS[kind]
    file = tmp_path / "torn.zip"
    file.write_bytes(packed(name))
    with pytest.raises(Refused, match="broken"):
        read(file)


def test_a_torn_update_or_package_is_refused(tmp_path: Path) -> None:
    file = tmp_path / "torn.zip"
    file.write_bytes(packed("a.txt"))
    with pytest.raises(BadArchive):
        unpack_zip(file, tmp_path / "out")


def test_a_torn_package_of_cards_is_called_damaged(cards: CardsAddon, tmp_path: Path) -> None:
    file = write_package(tmp_path / "a.apkg", NOTES)
    with zipfile.ZipFile(file) as archive:
        parts = {name: archive.read(name) for name in archive.namelist()}
    whole = io.BytesIO()
    with zipfile.ZipFile(whole, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in parts.items():
            archive.writestr(name, data)
    file.write_bytes(tear(whole.getvalue()))
    refused(cards, file, "damaged")
