# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Keys for tests. Each one exists only as long as its test."""

from __future__ import annotations

import base64
from datetime import UTC, datetime
from typing import Any

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from veil.security import updates
from veil.security.trusted_keys import RELEASES, TrustedKey, key_id
from veil.security.updates import read_manifest, signed_bytes

NOW = datetime(2027, 1, 15, 12, tzinfo=UTC)
BASE = "https://github.com/lkotlarenko/Veil/releases/download/v0.17.0/"
FILE = {
    "name": "Veil-0.17.0-linux-x64-update.zip",
    "url": f"{BASE}Veil-0.17.0-linux-x64-update.zip",
    "size": 1000,
    "sha256": "ab" * 32,
}


class Signer:
    """A key that exists only in this test."""

    def __init__(self) -> None:
        self._key = Ed25519PrivateKey.generate()
        raw = self._key.public_key().public_bytes_raw()
        self.id = key_id(raw)
        self.trusted = TrustedKey(base64.b64encode(raw).decode())
        self.keys = {self.id: self.trusted}

    def sign(self, data: bytes, domain: str = RELEASES) -> bytes:
        return base64.b64encode(self._key.sign(signed_bytes(domain, data))) + b"\n"

    def content(self, **changes: Any) -> dict[str, Any]:
        return {
            "schema_version": 1, "domain": RELEASES, "key_id": self.id, "version": "0.17.0", "sequence": 170000,
            "published_at": "2027-01-10T00:00:00Z", "expires_at": "2028-01-10T00:00:00Z", "launcher": 1,
            "files": {"linux-x64": FILE}, **changes,
        }  # fmt: skip

    def read(self, data: bytes, signature: bytes | None = None, **options: Any) -> updates.Manifest:
        options = {"now": NOW, "domain": RELEASES, "keys": self.keys, **options}
        return read_manifest(data, self.sign(data) if signature is None else signature, **options)
