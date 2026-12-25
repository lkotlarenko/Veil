#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Makes and checks the manifests of updates. The workflows for releases use it.

``release FOLDER`` describes the update files of this version, ``ytdlp FILE VERSION SEQUENCE``
one copy of yt-dlp. Both name the newest trusted key. ``check MANIFEST`` compares a manifest and the signature
next to it with the trusted keys. The signature itself is made without any code of Veil.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from veil import __version__  # noqa: E402 - needs the path above
from veil.core.versions import PROTOCOL  # noqa: E402
from veil.security import updates  # noqa: E402
from veil.security.trusted_keys import RELEASES, TRUSTED_KEYS, YT_DLP, TrustedKey  # noqa: E402

VALID = {RELEASES: timedelta(days=365), YT_DLP: timedelta(days=120)}
_UPDATE = re.compile(r"Veil-(?P<version>[\d.]+)-(?P<computer>[a-z]+-[a-z0-9]+)-update\.zip")


def release_sequence(version: str) -> int:
    """Return a number that grows with every version, without a list of numbers anywhere."""
    major, minor, patch = updates.version_numbers(version)
    return (major * 10_000 + minor) * 10_000 + patch


def describe(file: Path, address: str) -> dict[str, Any]:
    with file.open("rb") as content:
        digest = hashlib.file_digest(content, "sha256").hexdigest()
    return {"name": file.name, "url": address + file.name, "size": file.stat().st_size, "sha256": digest}


def manifest(
    domain: str,
    version: str,
    sequence: int,
    key: str,
    files: dict[str, Any],
    now: datetime | None = None,
    notes: updates.Notes | None = None,
) -> bytes:
    now = (now or datetime.now(UTC)).replace(microsecond=0)
    content = {
        "schema_version": updates.SCHEMA, "domain": domain, "key_id": key, "version": version, "sequence": sequence,
        "published_at": f"{now:%Y-%m-%dT%H:%M:%SZ}", "expires_at": f"{now + VALID[domain]:%Y-%m-%dT%H:%M:%SZ}",
        "launcher": PROTOCOL, "files": files, **({"notes": notes} if notes else {}),
    }  # fmt: skip
    return json.dumps(content, indent=2, ensure_ascii=False).encode() + b"\n"


def highlights(version: str) -> updates.Notes:
    """Return what the window for updates says about this version."""
    written = json.loads((ROOT / "src" / "veil" / "whats_new.json").read_text(encoding="utf-8"))
    if written["version"] != version:
        raise SystemExit(f"whats_new.json is about {written['version']}, not about {version}.")
    return updates.read_notes(written["notes"])


def for_release(
    folder: Path, key: str, version: str = __version__, notes: updates.Notes | None = None
) -> bytes:
    address, files = f"{updates.VEIL_DOWNLOADS}v{version}/", {}
    for file in sorted(folder.iterdir()):
        if match := _UPDATE.fullmatch(file.name):
            if match["version"] != version:
                raise SystemExit(f"{file.name} belongs to another version than {version}.")
            files[match["computer"]] = describe(file, address)
    if not files:
        raise SystemExit("There are no update files.")
    return manifest(RELEASES, version, release_sequence(version), key, files, notes=notes)


def for_ytdlp(file: Path, version: str, sequence: int, key: str) -> bytes:
    address = f"https://github.com/yt-dlp/yt-dlp/releases/download/{version}/"
    return manifest(YT_DLP, version, sequence, key, {"any": describe(file, address)})


def check(file: Path) -> updates.Manifest:
    """Read a signed manifest exactly like Veil does."""
    data, signature = file.read_bytes(), file.with_name(f"{file.name}.sig").read_bytes()
    domain = YT_DLP if "ytdlp" in file.name else RELEASES
    return updates.read_manifest(data, signature, domain, TRUSTED_KEYS, now=datetime.now(UTC))


def newest_key(domain: str, keys: Mapping[str, TrustedKey] = TRUSTED_KEYS) -> str:
    """Return the key to sign with: the last one in the list. The older ones are only still accepted."""
    usable = [name for name, key in keys.items() if domain in key.domains]
    if not usable:
        raise SystemExit(
            "There is no trusted key, so nobody could install this. See docs/SIGNING_AND_RELEASES.md."
        )
    return usable[-1]


def main(arguments: list[str]) -> None:
    match arguments:
        case ["release", folder]:
            sys.stdout.buffer.write(
                for_release(Path(folder), newest_key(RELEASES), notes=highlights(__version__))
            )
        case ["ytdlp", file, version, sequence]:
            content = for_ytdlp(Path(file), version, int(sequence), newest_key(YT_DLP))
            sys.stdout.buffer.write(content)
        case ["check", file]:
            found = check(Path(file))
            print(f"{found.domain}: {found.version}, number {found.sequence}, signed by {found.key_id}")
        case _:
            raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
