# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Newer versions of yt-dlp between two releases of Veil.

Websites change quickly, and yt-dlp follows them. A small signed manifest, published apart from
Veil, names exactly one newer version with its size and SHA-256. It can never point to
another program or another place, see security/updates.py. The manifest stays next to the
program, and its signature is checked again whenever Veil starts.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

from veil.core.binary_catalog import ANY, Package, Source
from veil.core.errors import Problem
from veil.core.i18n import t
from veil.security.files import private_folder, write_private
from veil.security.outbound import OutboundClient
from veil.security.trusted_keys import YT_DLP, TrustedKey
from veil.security.updates import (
    MAX_MANIFEST,
    MAX_SIGNATURE,
    VEIL_DOWNLOADS,
    Manifest,
    only,
    read_manifest,
    version_numbers,
)

MANIFEST, SIGNATURE = "manifest.json", "manifest.json.sig"
LIST = "https://api.github.com/repos/lkotlarenko/Veil/git/matching-refs/tags/ytdlp-"
MAX_LIST = 1024 * 1024
_TAG = re.compile(r"refs/tags/ytdlp-(\d{1,9})")


class SignedProgram:
    """One program that may be newer than in the catalogue. ``folder`` holds all programs."""

    def __init__(self, folder: Path, outbound: OutboundClient, package: Package, keys: Mapping[str, TrustedKey]) -> None:  # fmt: skip
        self.catalogue = package
        self._folder = folder
        self._outbound = outbound
        self._keys = keys
        self._offer: tuple[Package, bytes, bytes] | None = None

    def _describe(self, manifest: Manifest) -> Package:
        file = manifest.files[ANY]
        return replace(
            self.catalogue,
            version=manifest.version,
            sources={ANY: (Source(file.url, file.size, file.sha256),)},
        )

    def of_folder(self, folder: Path) -> Package:
        """Describe the copy in ``folder``: as its signed manifest says, or as in the catalogue."""
        try:
            data, signature = (folder / MANIFEST).read_bytes(), (folder / SIGNATURE).read_bytes()
            return self._describe(read_manifest(data, signature, YT_DLP, self._keys))
        except (OSError, Problem, KeyError):
            return self.catalogue

    @property
    def newest(self) -> Package:
        """Return the newest version that Veil knows about."""
        found = [self.catalogue, *([self._offer[0]] if self._offer else [])]
        return max(found, key=lambda package: version_numbers(package.version))

    # --- The highest number that was ever seen here ---

    @property
    def _memory(self) -> Path:
        return self._folder / f"{self.catalogue.id}.sequence"

    def _seen(self) -> int:
        try:
            return int(self._memory.read_text("ascii"))
        except (OSError, ValueError):
            return 0

    def look(self) -> None:
        """Ask GitHub for the newest signed manifest. Raises Problem if it cannot be trusted."""
        from veil.core.fetch import fetch_small

        listed = fetch_small(self._outbound, LIST, limit=MAX_LIST, allow=lambda url: url == LIST)
        try:
            names = [str(item["ref"]) for item in json.loads(listed or b"[]")]
        except (ValueError, TypeError, KeyError, RecursionError) as exc:
            raise Problem("The server sent an unexpected answer. Try again later.", status=502) from exc
        numbers = [int(match[1]) for name in names if (match := _TAG.fullmatch(name))]
        if not numbers:
            return  # Nothing was published since this version of Veil.
        address = t(
            "{veil_downloads}ytdlp-{numbers}/veil-ytdlp.json",
            veil_downloads=VEIL_DOWNLOADS,
            numbers=max(numbers),
        )
        proof = f"{address}.sig"
        data = fetch_small(self._outbound, address, limit=MAX_MANIFEST, allow=only(address))
        signature = fetch_small(self._outbound, proof, limit=MAX_SIGNATURE, allow=only(proof))
        if data is None or signature is None:
            raise Problem(
                "There is no information about new versions at the moment. Try again later.", status=502
            )
        manifest = read_manifest(data, signature, YT_DLP, self._keys, now=datetime.now(UTC))
        if manifest.sequence < self._seen() or ANY not in manifest.files:
            raise Problem(
                "The information about the update is older than what Veil already knows.", status=502
            )
        private_folder(self._folder)
        write_private(self._memory, str(manifest.sequence).encode())
        self._offer = self._describe(manifest), data, signature

    def write_proof(self, package: Package, folder: Path) -> None:
        """Keep the manifest next to the program, if it came with one."""
        if self._offer and package == self._offer[0]:
            write_private(folder / MANIFEST, self._offer[1])
            write_private(folder / SIGNATURE, self._offer[2])
