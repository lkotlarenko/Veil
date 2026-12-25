# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Unpacks archives that come from anywhere, such as from the internet.

Only plain files and folders come out, only below the folder that was made for them, and only as many and as large as
allowed. Whatever an archive says about itself counts for nothing: the bytes are counted while they are written. Links,
devices, passwords, rights and owners are never taken over. If anything is wrong, nothing of it stays.
"""

from __future__ import annotations

import bz2
import lzma
import os
import shutil
import stat
import struct
import tarfile
import unicodedata
import zipfile
import zlib
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import IO, Any, Protocol

from veil.core.errors import Problem
from veil.core.filing import has_room
from veil.core.i18n import number_text, t
from veil.core.zipping import safe_name
from veil.security.paths import new_file_flags

CHUNK = 256 * 1024
MAX_FILES = 20_000
MAX_DEPTH = 24
MAX_BYTES = 200 * 1024**3
RATIO = 200  # Honest files are rarely packed more than this. Small ones may be, see FREE.
FREE = 200 * 1000**2
MAX_LIST = 16 * 1024**2  # The table of contents of a ZIP file, which Python loads completely.
MAX_NOTE = 1024**2  # A note in a TAR file, such as a long name.
XZ_MEMORY = 128 * 1024**2
SPACE_CHECK = 32 * 1024**2
ENDINGS = (".zip", ".tar", ".tar.gz", ".tgz", ".tar.bz2", ".tbz2", ".tar.xz", ".txz")
_NOTES = {
    tarfile.XHDTYPE, tarfile.XGLTYPE, tarfile.SOLARIS_XHDTYPE, tarfile.GNUTYPE_LONGNAME, tarfile.GNUTYPE_LONGLINK,
}  # fmt: skip


class Unsafe(Problem):
    """The archive does something that no honest one does."""


@dataclass(frozen=True)
class Unpacked:
    files: int
    size: int


def archive_ending(name: str) -> str:
    """The ending of an archive that can be unpacked, or an empty text."""
    return max((ending for ending in ENDINGS if name.lower().endswith(ending)), key=len, default="")


def unpack(path: Path, target: Path, *, check: Callable[[], None], tell: Callable[[float], None]) -> Unpacked:
    """Unpack into ``target``, which must not exist yet. ``check`` may raise to stop. Nothing stays after an error."""
    target.mkdir()
    try:
        writer = _Writer(target, path.stat().st_size, check)
        with path.open("rb") as file:
            (_unzip if archive_ending(path.name) == ".zip" or _is_zip(file) else _untar)(file, writer, tell)
        if not writer.files:
            raise Problem("There are no files in this archive.")
        return Unpacked(writer.files, writer.size)
    except Problem:
        shutil.rmtree(target, ignore_errors=True)
        raise
    except (zipfile.BadZipFile, tarfile.TarError, lzma.LZMAError, zlib.error, EOFError, struct.error, ValueError,
            NotImplementedError, OverflowError, RecursionError) as exc:  # fmt: skip
        shutil.rmtree(target, ignore_errors=True)
        raise Problem("This archive is damaged, or of a kind that Veil cannot unpack.") from exc
    except BaseException:
        shutil.rmtree(target, ignore_errors=True)
        raise


def _is_zip(file: IO[bytes]) -> bool:
    start = file.read(4)
    file.seek(0)
    return start == b"PK\3\4"


class _Writer:
    """Creates the files and counts what really comes out."""

    def __init__(self, target: Path, packed: int, check: Callable[[], None]) -> None:
        self._target = target.resolve(strict=True)
        self._most = min(MAX_BYTES, max(FREE, packed * RATIO))
        self._check = check
        self._names: set[str] = set()
        self.files = 0
        self.size = 0

    def _place(self, name: str) -> tuple[str, ...]:
        """The parts of a name, or an error if it leads anywhere else. Names are changed so that every system takes them."""
        if "\0" in name or "\\" in name or name.startswith("/") or ":" in name.split("/", 1)[0][:2]:
            raise Unsafe("This archive wants to write outside of its folder. Veil did not unpack it.")
        parts = [part for part in PurePosixPath(name).parts if part != "."]
        if ".." in parts or len(parts) > MAX_DEPTH:
            raise Unsafe("This archive wants to write outside of its folder. Veil did not unpack it.")
        return tuple(
            safe_name(unicodedata.normalize("NFC", part), "file").lstrip(".") or "file" for part in parts
        )

    def _count(self) -> None:
        self._check()
        if len(self._names) >= MAX_FILES:
            raise Unsafe(
                t(
                    "There are more than {most} files in this archive. Veil did not unpack it.",
                    most=number_text(MAX_FILES),
                )
            )

    def folder(self, name: str) -> None:
        self._count()
        self._make(self._place(name))

    def _make(self, parts: tuple[str, ...]) -> Path:
        """All folders are new and were made here, so there are no links among them."""
        path = self._target
        for number, part in enumerate(parts, 1):
            path = path / part
            key = "/".join(parts[:number]).casefold()
            if key not in self._names:
                self._names.add(key)
                path.mkdir()
            elif not path.is_dir() or path.is_symlink():
                raise Unsafe("Two entries of this archive have the same name. Veil did not unpack it.")
        return path

    def file(self, name: str, read: Callable[[int], bytes]) -> None:
        self._count()
        parts = self._place(name)
        if not parts:
            raise Unsafe("This archive is damaged, or of a kind that Veil cannot unpack.")
        folder = self._make(parts[:-1])
        key = "/".join(parts).casefold()
        if key in self._names:
            raise Unsafe("Two entries of this archive have the same name. Veil did not unpack it.")
        self._names.add(key)
        with os.fdopen(os.open(folder / parts[-1], new_file_flags(), 0o644), "wb") as output:
            while data := read(CHUNK):
                self._check()
                before, self.size = self.size, self.size + len(data)
                if self.size > self._most:
                    raise Unsafe("This archive becomes much larger than it should. Veil did not unpack it.")
                crossed = not before or before // SPACE_CHECK != self.size // SPACE_CHECK
                if crossed and not has_room(self._target, SPACE_CHECK):
                    raise Problem("There is not enough free disk space to unpack this archive.")
                output.write(data)
        self.files += 1


# --- ZIP ---


def _unzip(file: IO[bytes], writer: _Writer, tell: Callable[[float], None]) -> None:
    _check_table(file)
    with zipfile.ZipFile(file) as archive:
        entries = archive.infolist()
        for number, entry in enumerate(entries):
            kind = stat.S_IFMT(entry.external_attr >> 16)
            if entry.flag_bits & 0x1:
                raise Problem("This archive has a password. Veil cannot unpack it.")
            if entry.is_dir():
                writer.folder(entry.filename)
            elif kind not in {0, stat.S_IFREG}:
                raise Unsafe("There are links or devices in this archive. Veil did not unpack it.")
            else:
                with archive.open(entry) as source:
                    writer.file(entry.filename, source.read)
            tell((number + 1) / len(entries))


def _check_table(file: IO[bytes]) -> None:
    """Look at the size of the table of contents before Python loads all of it into the memory."""
    size = file.seek(0, os.SEEK_END)
    start = max(0, size - 65_557 - 76)
    file.seek(start)
    end = file.read()
    at = end.rfind(b"PK\5\6")
    if at < 0 or len(end) - at < 22:
        raise zipfile.BadZipFile
    count, length = struct.unpack("<HL", end[at + 10 : at + 16])
    if count == 0xFFFF or length == 0xFFFFFFFF:
        large = end.rfind(b"PK\6\6", 0, at)
        if large < 0 or at - large < 56:
            raise zipfile.BadZipFile
        count, length = struct.unpack("<QQ", end[large + 32 : large + 48])
    if count > MAX_FILES or length > MAX_LIST:
        raise Unsafe(
            t(
                "There are more than {most} files in this archive. Veil did not unpack it.",
                most=number_text(MAX_FILES),
            )
        )
    file.seek(0)


# --- TAR ---


class _Decoder(Protocol):
    @property
    def eof(self) -> bool: ...
    def decompress(self, data: bytes, max_length: int, /) -> bytes: ...


class _Gzip:
    """Gives the decoder of zlib the same manners as the others."""

    def __init__(self) -> None:
        self._decoder = zlib.decompressobj(31)

    @property
    def eof(self) -> bool:
        return self._decoder.eof

    @property
    def needs_input(self) -> bool:
        return not self._decoder.unconsumed_tail

    @property
    def unused_data(self) -> bytes:
        return self._decoder.unused_data

    def decompress(self, data: bytes, max_length: int) -> bytes:
        return self._decoder.decompress(self._decoder.unconsumed_tail + data, max_length)


def _decoder(start: bytes) -> Any:
    if start.startswith(b"\x1f\x8b"):
        return _Gzip
    if start.startswith(b"BZh"):
        return bz2.BZ2Decompressor
    if start.startswith(b"\xfd7zXZ\0"):
        return lambda: lzma.LZMADecompressor(lzma.FORMAT_XZ, memlimit=XZ_MEMORY)
    return None


class _Stream:
    """Reads a packed file in pieces of bounded size, however strongly it is packed."""

    def __init__(self, file: IO[bytes], tell: Callable[[float], None]) -> None:
        self._total = max(1, file.seek(0, os.SEEK_END))
        file.seek(0)
        make = _decoder(file.read(6))
        file.seek(0)
        self._file = file
        self._tell = tell
        self._pieces = self._decoded(make) if make else iter(lambda: file.read(CHUNK), b"")
        self._rest = b""

    def _decoded(self, make: Callable[[], Any]) -> Iterator[bytes]:
        decoder, data = make(), b""
        while True:
            if decoder.eof:  # Another packed part may follow.
                data = decoder.unused_data or self._file.read(CHUNK)
                if not data.strip(b"\0"):
                    return
                decoder = make()
            elif decoder.needs_input:
                data = self._file.read(CHUNK)
                if not data:
                    raise EOFError
            else:
                data = b""
            if piece := decoder.decompress(data, CHUNK):
                yield piece

    def read(self, size: int) -> bytes:
        while len(self._rest) < size and (piece := next(self._pieces, b"")):
            self._rest += piece
        data, self._rest = self._rest[:size], self._rest[size:]
        self._tell(min(1.0, self._file.tell() / self._total))
        return data


class _Entry(tarfile.TarInfo):
    """An entry whose notes are small. Python would load a note of any size into the memory."""

    def _proc_member(self, archive: tarfile.TarFile) -> tarfile.TarInfo:
        if self.type in _NOTES and self.size > MAX_NOTE:
            raise Unsafe("This archive is damaged, or of a kind that Veil cannot unpack.")
        return super()._proc_member(archive)  # type: ignore[misc, no-any-return]


def _untar(file: IO[bytes], writer: _Writer, tell: Callable[[float], None]) -> None:
    stream: Any = _Stream(file, tell)
    with tarfile.open(fileobj=stream, mode="r|", tarinfo=_Entry, bufsize=CHUNK) as archive:
        for entry in archive:
            vars(archive)["members"] = []  # Python would remember every entry.
            if entry.issparse() or not (entry.isreg() or entry.isdir()):
                raise Unsafe("There are links or devices in this archive. Veil did not unpack it.")
            if entry.isdir():
                writer.folder(entry.name)
            else:
                source = archive.extractfile(entry)
                if source is None:
                    raise tarfile.ReadError
                writer.file(entry.name, source.read)
