# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Decides which new versions of Veil and yt-dlp may be installed.

A manifest is a small JSON file with a detached Ed25519 signature. What is signed are its exact
bytes after the name of its domain, so a signature for one purpose is worthless for the other.
Nothing in a manifest is read before one of the trusted keys has confirmed it.
"""

from __future__ import annotations

import base64
import binascii
import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from veil.core.errors import Problem
from veil.core.i18n import N, t
from veil.security.trusted_keys import RELEASES, YT_DLP, TrustedKey, key_id

SCHEMA = 1
MAX_MANIFEST = 64 * 1024
MAX_SIGNATURE = 200
MAX_FILE = 512 * 1024**2
MAX_FILES = 16
MAX_NOTES, MAX_NOTE, MAX_LANGUAGES = 10, 200, 40
# The clock of a computer may be wrong, for example after a change between two systems.
CLOCK_TOLERANCE = timedelta(days=1)

VEIL_DOWNLOADS = "https://github.com/lkotlarenko/Veil/releases/download/"
_DOWNLOADS = {
    RELEASES: (VEIL_DOWNLOADS + "v", re.compile(r"\d{1,4}\.\d{1,4}\.\d{1,4}")),
    YT_DLP: ("https://github.com/yt-dlp/yt-dlp/releases/download/", re.compile(r"\d{4}\.\d{2}\.\d{2}(\.\d{1,6})?")),
}  # fmt: skip
# GitHub sends every download on to one of these.
_STORAGE = ("https://release-assets.githubusercontent.com/", "https://objects.githubusercontent.com/")
_FILE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}")
_SHA256 = re.compile(r"[0-9a-f]{64}")
_COMPUTER = re.compile(r"[a-z0-9]{1,16}(-[a-z0-9]{1,16})?")
_LANGUAGE = re.compile(r"[a-z]{2,3}(-[A-Za-z0-9]{2,8})?")

Notes = Mapping[str, tuple[str, ...]]  # What is new, as short plain sentences in each language.


class UpdateRefused(Problem):
    """An update that must not be installed. ``code`` names the check that failed."""


@dataclass(frozen=True)
class UpdateFile:
    name: str
    url: str
    size: int
    sha256: str


@dataclass(frozen=True)
class Manifest:
    """What a trusted key has confirmed. ``files`` has an entry for each kind of computer."""

    domain: str
    key_id: str
    version: str
    sequence: int
    published_at: datetime
    expires_at: datetime
    files: Mapping[str, UpdateFile]
    launcher: int  # The oldest launcher that can start this version.
    notes: Notes = field(default_factory=dict)


def version_numbers(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def signed_bytes(domain: str, data: bytes) -> bytes:
    """Return what the signature of a manifest covers."""
    return f"{domain}\n".encode() + data


def _refuse(code: str, message: str = "") -> UpdateRefused:
    text = message or t("The information about the update is not genuine, so Veil did not use it.")
    return UpdateRefused(text, status=502, code=code)


def _signer(data: bytes, signature: bytes, domain: str, keys: Mapping[str, TrustedKey]) -> str:
    """Return the name of the trusted key that signed the bytes for this domain."""
    # Only loaded when there is something to check, because it takes several MB of memory.
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    if len(data) > MAX_MANIFEST or len(signature) > MAX_SIGNATURE:
        raise _refuse("format")
    try:
        raw = base64.b64decode(signature.strip(), validate=True)
    except (binascii.Error, ValueError):
        raise _refuse("signature") from None
    for name, key in keys.items():
        if domain not in key.domains or name != key_id(key.raw):
            continue
        try:
            Ed25519PublicKey.from_public_bytes(key.raw).verify(raw, signed_bytes(domain, data))
            return name
        except InvalidSignature:
            continue
    raise _refuse("signature")


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    if len({name for name, _ in pairs}) != len(pairs):
        raise ValueError("A name appears twice.")
    return dict(pairs)


def _time(value: object) -> datetime:
    if not isinstance(value, str):
        raise ValueError("Not a time.")
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


def _file(entry: Any, start: str) -> UpdateFile:
    name, size, sha256 = entry["name"], entry["size"], entry["sha256"]
    if (
        not isinstance(name, str) or not _FILE_NAME.fullmatch(name)
        or type(size) is not int or not 0 < size <= MAX_FILE
        or not isinstance(sha256, str) or not _SHA256.fullmatch(sha256)
    ):  # fmt: skip
        raise ValueError("Not a file.")
    if entry["url"] != start + name:
        raise _refuse("address")
    return UpdateFile(name, start + name, size, sha256)


def read_notes(value: object) -> Notes:
    """Check what a version says about itself. It is only shown as text, never as anything else."""
    if not isinstance(value, dict) or len(value) > MAX_LANGUAGES:
        raise ValueError("Not notes.")
    for language, notes in value.items():
        if not _LANGUAGE.fullmatch(language) or not isinstance(notes, list) or len(notes) > MAX_NOTES:
            raise ValueError("Not notes.")
        if not all(
            isinstance(note, str) and 0 < len(note) <= MAX_NOTE and note.isprintable() for note in notes
        ):
            raise ValueError("Not a note.")
    return {language: tuple(notes) for language, notes in value.items()}


def notes_in(notes: Notes, language: str) -> list[str]:
    """Return the notes for somebody who reads this language, or else in English."""
    return list(notes.get(language) or notes.get(language.split("-")[0]) or notes.get("en") or ())


def read_manifest(
    data: bytes, signature: bytes, domain: str, keys: Mapping[str, TrustedKey], *, now: datetime | None = None
) -> Manifest:
    """Check a manifest completely, except for how new it is. ``now`` None skips its last day.

    That is for files that were installed while the manifest was still valid.
    """
    signer = _signer(data, signature, domain, keys)
    try:
        content = json.loads(data.decode("utf-8"), object_pairs_hook=_unique)
        if content["domain"] != domain or content["schema_version"] != SCHEMA or content["key_id"] != signer:
            raise _refuse("domain")
        version, sequence, launcher = content["version"], content["sequence"], content.get("launcher", 1)
        start, pattern = _DOWNLOADS[domain]
        if not isinstance(version, str) or not pattern.fullmatch(version):
            raise ValueError("Not a version.")
        if type(sequence) is not int or not 0 < sequence < 2**53 or type(launcher) is not int:
            raise ValueError("Not a number.")
        published, expires = _time(content["published_at"]), _time(content["expires_at"])
        entries = content["files"]
        if not isinstance(entries, dict) or not 0 < len(entries) <= MAX_FILES or published >= expires:
            raise ValueError("Not complete.")
        if not all(_COMPUTER.fullmatch(computer) for computer in entries):
            raise ValueError("Not a kind of computer.")
        files = {computer: _file(entry, f"{start}{version}/") for computer, entry in entries.items()}
        notes = read_notes(content.get("notes", {}))
    except (KeyError, TypeError, ValueError, RecursionError) as exc:
        if isinstance(exc, UpdateRefused):
            raise
        raise _refuse("format") from None
    if now is not None:
        if now > expires + CLOCK_TOLERANCE:
            raise _refuse(
                "expired",
                N(
                    "The information about updates is too old to be trusted. Check the date of this computer, or try again in a few days."
                ),
            )
        if now < published - CLOCK_TOLERANCE:
            raise _refuse(
                "future", N("The date of this computer seems to be wrong. Correct it and try again.")
            )
    return Manifest(domain, signer, version, sequence, published, expires, files, launcher, notes)


def require_newer(manifest: Manifest, version: str, sequence: int) -> None:
    """Refuse everything that is not newer than what this computer already had."""
    if (
        version_numbers(manifest.version) <= version_numbers(version)
        or manifest.sequence <= sequence
    ):  # fmt: skip
        raise _refuse("old", N("This version is not newer than the one you have."))


def only(*addresses: str) -> Callable[[str], bool]:
    """Allow exactly these addresses, and the storage of GitHub to which they lead."""
    return lambda url: url in addresses or url.startswith(_STORAGE)


def newest_release(address: str) -> Callable[[str], bool]:
    """Allow an address that leads to the same file of the newest release of Veil."""
    name = re.escape(address.rsplit("/", 1)[-1])
    version = _DOWNLOADS[RELEASES][1].pattern
    file = re.compile(rf"{re.escape(VEIL_DOWNLOADS)}v{version}/{name}")
    return lambda url: url == address or bool(file.fullmatch(url)) or url.startswith(_STORAGE)
