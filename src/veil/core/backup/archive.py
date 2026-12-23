# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The file of a backup: a ZIP file, which is encrypted as a whole if the owner wants that.

It holds ``veil.db``, files of addons as ``files/<addon>/<folder>/...``, the secrets if it is encrypted, and in the end
``manifest.json`` with the size and SHA-256 of all others. Whoever opens one treats it like a file of a stranger.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import struct
import time
import zipfile
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Any, BinaryIO

from veil import __version__
from veil.core.errors import Problem
from veil.security.paths import new_file_flags
from veil.security.sealed import SealedReader, SealedWriter, is_sealed

FORMAT = 1
ENDING = ".veilbackup"
DATABASE, SECRETS, MANIFEST = "veil.db", "secrets.json", "manifest.json"
MAX_FILES = 200_000
MAX_DATABASE = 8 * 1024**3
MAX_TEXT = 32 * 1024**2  # Of the secrets.
MAX_LIST = 96 * 1024**2  # Of the manifest, and of the table of contents of the ZIP file.
CHUNK = 1024 * 1024
_FILE = re.compile(r"files/([a-z][a-z0-9-]{1,30})/([a-z]+)((?:/[A-Za-z0-9][A-Za-z0-9._-]{0,99}){1,6})")
_VERSION = re.compile(r"\d{1,4}\.\d{1,4}\.\d{1,4}")


class Damaged(Problem):
    def __init__(self) -> None:
        super().__init__("This is not a backup of Veil, or it is damaged. Nothing was changed.")


@dataclass(frozen=True)
class About:
    """What a backup says about itself."""

    version: str
    created: float
    sealed: bool
    files: Mapping[str, tuple[int, str]]  # Size and SHA-256 by name.

    @property
    def size(self) -> int:
        return sum(size for size, _ in self.files.values())

    def public(self) -> dict[str, Any]:
        return {
            "version": self.version, "created": self.created, "encrypted": self.sealed, "size": self.size,
            "media": sum(name.startswith("files/") for name in self.files),
        }  # fmt: skip


def write(target: Path, database: Path, files: Iterable[tuple[str, Path]], *, secrets: Mapping[str, str] | None,
          passphrase: str, check: Callable[[int], None]) -> None:  # fmt: skip
    """Write a new backup. ``check`` learns about every piece and may raise to stop. Secrets need a passphrase."""
    if secrets is not None and not passphrase:
        raise ValueError("Secrets never go into a file that is not encrypted.")
    listed: dict[str, list[Any]] = {}
    with os.fdopen(os.open(target, new_file_flags(), 0o600), "wb") as raw:
        out = SealedWriter(raw, passphrase) if passphrase else raw
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:

            def put(name: str, source: IO[bytes], packed: bool) -> None:
                entry = zipfile.ZipInfo(name, time.localtime()[:6])
                entry.compress_type = zipfile.ZIP_DEFLATED if packed else zipfile.ZIP_STORED
                entry.external_attr = 0o600 << 16
                digest, size = hashlib.sha256(), 0
                with archive.open(entry, "w", force_zip64=True) as inside:
                    while data := source.read(CHUNK):
                        check(len(data))
                        inside.write(data)
                        digest.update(data)
                        size += len(data)
                listed[name] = [size, digest.hexdigest()]

            with database.open("rb") as source:
                put(DATABASE, source, True)
            for name, path in files:
                try:
                    source = path.open("rb")
                except FileNotFoundError:
                    continue  # Somebody deleted it just now.
                with source:
                    put(name, source, False)  # Pictures and sounds do not get smaller.
            if secrets is not None:
                archive.writestr(SECRETS, data := json.dumps(dict(secrets)).encode())
                listed[SECRETS] = [len(data), hashlib.sha256(data).hexdigest()]
            about = {"veil_backup": FORMAT, "version": __version__, "created": time.time(), "files": listed}
            archive.writestr(MANIFEST, json.dumps(about))
        if isinstance(out, SealedWriter):
            out.finish()
        raw.flush()
        os.fsync(raw.fileno())


class Archive:
    """An opened backup whose table of contents was checked."""

    def __init__(self, path: Path, passphrase: str = "") -> None:
        self.sealed = is_sealed(path)
        if self.sealed and not passphrase:
            raise Problem("This backup is encrypted. Enter its passphrase.", code="passphrase")
        self._file: BinaryIO = SealedReader(path, passphrase) if self.sealed else path.open("rb")  # type: ignore[assignment]
        try:
            self._zip = self._open()
            self.about = self._read_about()
        except BaseException:
            self._file.close()
            raise

    def _open(self) -> zipfile.ZipFile:
        _check_end(self._file)
        try:
            archive = zipfile.ZipFile(self._file)
        except (zipfile.BadZipFile, OSError, ValueError, NotImplementedError) as exc:
            raise Damaged from exc
        seen = set()
        for entry in archive.infolist():
            name = entry.orig_filename
            kind = entry.external_attr >> 16 & 0o170000
            if (
                name.casefold() in seen or not (name in {DATABASE, SECRETS, MANIFEST} or (_FILE.fullmatch(name) and ".." not in name))
                or entry.flag_bits & 0x1 or kind not in {0, 0o100000}
                or entry.compress_type not in {zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED}
            ):  # fmt: skip
                raise Damaged
            seen.add(name.casefold())
        return archive

    def _small(self, name: str, most: int) -> Any:
        try:
            entry = self._zip.getinfo(name)
            if entry.file_size > most:
                raise Damaged
            with self._zip.open(entry) as file:
                data = file.read(most + 1)
            return json.loads(data) if len(data) <= most else None
        except (
            KeyError,
            ValueError,
            RecursionError,
            zipfile.BadZipFile,
            OSError,
            EOFError,
            NotImplementedError,
        ) as exc:
            if isinstance(exc, Problem):
                raise
            raise Damaged from exc

    def _read_about(self) -> About:
        said = self._small(MANIFEST, MAX_LIST)
        if not isinstance(said, dict) or type(said.get("veil_backup")) is not int:
            raise Damaged
        if said["veil_backup"] > FORMAT:
            raise Problem("This backup was made by a newer version of Veil. Update Veil first.")
        version, created, files = said.get("version"), said.get("created"), said.get("files")
        if (
            not isinstance(version, str) or not _VERSION.fullmatch(version)
            or not isinstance(created, int | float) or not 0 <= created < 1e11 or not isinstance(files, dict)
        ):  # fmt: skip
            raise Damaged
        entries = {entry.orig_filename: entry.file_size for entry in self._zip.infolist()}
        listed: dict[str, tuple[int, str]] = {}
        for name, value in files.items():
            if (
                not isinstance(value, list) or len(value) != 2 or type(value[0]) is not int
                or not isinstance(value[1], str) or entries.get(name) != value[0]
            ):  # fmt: skip
                raise Damaged
            listed[name] = (value[0], value[1])
        if (
            set(entries) - {MANIFEST} != set(listed)
            or DATABASE not in listed
            or listed[DATABASE][0] > MAX_DATABASE
        ):
            raise Damaged
        return About(version, float(created), self.sealed, listed)

    def secrets(self) -> dict[str, str]:
        """Return the secrets. A file that is not encrypted has none, and Veil believes none in it."""
        if not self.sealed or SECRETS not in self.about.files:
            return {}
        found = self._small(SECRETS, MAX_TEXT)
        if not isinstance(found, dict) or not all(isinstance(value, str) for value in found.values()):
            raise Damaged
        return found

    def media(self) -> list[tuple[str, str, str]]:
        """Return the files of addons: name, addon and folder."""
        found = ((name, _FILE.fullmatch(name)) for name in self.about.files)
        return [(name, match[1], match[2]) for name, match in found if match]

    def unpack(self, name: str, target: Path, check: Callable[[int], None]) -> None:
        """Write one file and compare it with what the manifest says."""
        size, wanted = self.about.files[name]
        digest, written = hashlib.sha256(), 0
        try:
            with (
                self._zip.open(name) as packed,
                os.fdopen(os.open(target, new_file_flags(), 0o600), "wb") as out,
            ):
                while data := packed.read(CHUNK):
                    written += len(data)
                    if written > size:
                        raise Damaged
                    check(len(data))
                    digest.update(data)
                    out.write(data)
        except (zipfile.BadZipFile, EOFError, RuntimeError, NotImplementedError, struct.error) as exc:
            raise Damaged from exc
        if written != size or digest.hexdigest() != wanted:
            raise Damaged

    def close(self) -> None:
        self._zip.close()
        self._file.close()

    def __enter__(self) -> Archive:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


def _check_end(file: BinaryIO) -> None:
    """Look at the end of a ZIP file before Python loads its whole table of contents into the memory."""
    size = file.seek(0, os.SEEK_END)
    file.seek(max(0, size - 98))
    end = file.read(98)
    if len(end) < 22 or end[-22:-18] != b"PK\5\6":
        raise Damaged
    count, length, start = struct.unpack("<HLL", end[-12:-2])
    if count == 0xFFFF or 0xFFFFFFFF in {length, start}:
        if len(end) < 98 or end[:4] != b"PK\6\6":
            raise Damaged
        count, length = struct.unpack("<QQ", end[32:48])
    if count > MAX_FILES + 3 or length > MAX_LIST:
        raise Damaged
    file.seek(0)
