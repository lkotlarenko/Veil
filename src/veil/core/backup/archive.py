# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The file of a backup: a ZIP file, which is encrypted as a whole if the owner wants that.

It holds ``veil.db``, files of addons as ``files/<addon>/<folder>/...``, the secrets if it is encrypted, and in the end
``manifest.json`` with the size and SHA-256 of all others. If more people use Veil, the backup of the owner also has
``household.json``, which says who they are, and the same three things of everybody as ``people/<profile>/...``.
Whoever opens one treats it like a file of a stranger.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import struct
import time
import zipfile
import zlib
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO, Any, BinaryIO

from veil import __version__
from veil.core.backup.arriving import ENDING as ENDING
from veil.core.errors import Problem
from veil.core.i18n import N
from veil.security.paths import new_file_flags
from veil.security.sealed import SealedReader, SealedWriter, is_sealed

FORMAT = 2
ALONE = 1  # What a backup of one person says, so that versions before 1.6.0 know it.
DATABASE, SECRETS, MANIFEST, HOUSEHOLD = "veil.db", "secrets.json", "manifest.json", "household.json"
MAX_FILES = 200_000
MAX_DATABASE = 8 * 1024**3
MAX_TEXT = 32 * 1024**2  # Of the secrets.
MAX_LIST = 96 * 1024**2  # Of the manifest, and of the table of contents of the ZIP file.
CHUNK = 1024 * 1024
MAX_PEOPLE = 64
MAX_HOUSEHOLD = 4 * 1024**2  # Also with small pictures of everybody.
_PERSON = re.compile(r"people/([0-9a-f]{32})/(.+)")
_FILE = re.compile(r"files/([a-z][a-z0-9-]{1,30})/([a-z]+)((?:/[A-Za-z0-9][A-Za-z0-9._-]{0,99}){1,6})")
_VERSION = re.compile(r"\d{1,4}\.\d{1,4}\.\d{1,4}")


class Damaged(Problem):
    def __init__(self) -> None:
        super().__init__(N("This is not a backup of Veil, or it is damaged. Nothing was changed."))


@dataclass(frozen=True)
class About:
    """What a backup says about itself."""

    version: str
    created: float
    sealed: bool
    member: bool  # Whether somebody made it who is not the owner of a Veil. It says nothing about a computer then.
    files: Mapping[str, tuple[int, str]]  # Size and SHA-256 by name.

    @property
    def people(self) -> list[str]:
        """The profiles besides the one that the backup is about."""
        return sorted({match[1] for name in self.files if (match := _PERSON.fullmatch(name))})

    @property
    def size(self) -> int:
        return sum(size for size, _ in self.files.values())

    def public(self) -> dict[str, Any]:
        return {
            "version": self.version, "created": self.created, "encrypted": self.sealed, "size": self.size,
            "media": sum("files/" in name for name in self.files), "people": len(self.people), "member": self.member,
        }  # fmt: skip


@dataclass(frozen=True)
class Belongings:
    """What one person has: a database, files with their names in the backup, and secrets."""

    database: Path
    files: Iterable[tuple[str, Path]] = ()
    secrets: Mapping[str, str] | None = None


@dataclass(frozen=True)
class Others:
    """Everybody else in the household. ``about`` says who they are."""

    about: Mapping[str, Any] = field(default_factory=dict)
    people: Mapping[str, Belongings] = field(default_factory=dict)


def write(target: Path, own: Belongings, *, passphrase: str, check: Callable[[int], None],
          others: Others | None = None, member: bool = False) -> None:  # fmt: skip
    """Write a new backup. ``check`` learns about every piece and may raise to stop. Secrets need a passphrase."""
    people = {
        "": own,
        **{f"people/{name}/": having for name, having in (others.people if others else {}).items()},
    }
    if not passphrase and any(having.secrets is not None for having in people.values()):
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

            def put_text(name: str, value: Mapping[str, Any]) -> None:
                archive.writestr(name, data := json.dumps(dict(value)).encode())
                listed[name] = [len(data), hashlib.sha256(data).hexdigest()]

            for start, having in people.items():
                with having.database.open("rb") as source:
                    put(start + DATABASE, source, True)
                for name, path in having.files:
                    try:
                        source = path.open("rb")
                    except FileNotFoundError:
                        continue  # Somebody deleted it just now.
                    with source:
                        put(start + name, source, False)  # Pictures and sounds do not get smaller.
                if having.secrets is not None:
                    put_text(start + SECRETS, having.secrets)
            if others:
                put_text(HOUSEHOLD, others.about)
            about: dict[str, Any] = {
                "veil_backup": FORMAT if others else ALONE, "version": __version__, "created": time.time(),
                "files": listed, **({"member": True} if member else {}),
            }  # fmt: skip
            archive.writestr(MANIFEST, json.dumps(about))
        if isinstance(out, SealedWriter):
            out.finish()
        raw.flush()
        os.fsync(raw.fileno())


def _split(name: str) -> tuple[str, str]:
    """Return whose file this is, and its name there."""
    match = _PERSON.fullmatch(name)
    return (match[1], match[2]) if match else ("", name)


def _is_known(name: str) -> bool:
    person, inside = _split(name)
    if inside in ({DATABASE, SECRETS} if person else {DATABASE, SECRETS, MANIFEST, HOUSEHOLD}):
        return True
    return _FILE.fullmatch(inside) is not None and ".." not in inside


@dataclass(frozen=True)
class Media:
    """A file of an addon in a backup. ``path`` is its place in the folder of this kind."""

    name: str
    addon: str
    kind: str
    path: str

    @property
    def files(self) -> str:
        return f"{self.addon}/{self.kind}"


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
                name.casefold() in seen or not _is_known(name)
                or entry.header_offset < 0 or entry.flag_bits & 0x1 or kind not in {0, 0o100000}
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
            zlib.error,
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
        member = said.get("member", False)
        about = About(version, float(created), self.sealed, member is True, listed)
        starts = ["", *(f"people/{person}/" for person in about.people)]
        if (
            set(entries) - {MANIFEST} != set(listed) or not isinstance(member, bool)
            or any(listed.get(start + DATABASE, (MAX_DATABASE + 1,))[0] > MAX_DATABASE for start in starts)
            or len(about.people) > MAX_PEOPLE or (HOUSEHOLD in listed) != (said["veil_backup"] == FORMAT)
            or (about.people and HOUSEHOLD not in listed)
        ):  # fmt: skip
            raise Damaged
        return about

    def household(self) -> Any:
        """Return what the backup says about the people. Whoever uses it has to check all of it."""
        return self._small(HOUSEHOLD, MAX_HOUSEHOLD) if HOUSEHOLD in self.about.files else None

    def secrets(self, person: str = "") -> dict[str, str]:
        """Return the secrets. A file that is not encrypted has none, and Veil believes none in it."""
        name = f"people/{person}/{SECRETS}" if person else SECRETS
        if not self.sealed or name not in self.about.files:
            return {}
        found = self._small(name, MAX_TEXT)
        if not isinstance(found, dict) or not all(isinstance(value, str) for value in found.values()):
            raise Damaged
        return found

    def media(self, person: str = "") -> list[Media]:
        """Return the files of addons that belong to somebody."""
        found = ((name, *_split(name)) for name in self.about.files)
        return [
            Media(name, match[1], match[2], match[3].removeprefix("/"))
            for name, whose, inside in found if whose == person and (match := _FILE.fullmatch(inside))
        ]  # fmt: skip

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
        except (
            zipfile.BadZipFile,
            zlib.error,
            EOFError,
            RuntimeError,
            NotImplementedError,
            struct.error,
        ) as exc:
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
    if count > MAX_FILES + 3 + 2 * MAX_PEOPLE or length > MAX_LIST:
        raise Damaged
    file.seek(0)
