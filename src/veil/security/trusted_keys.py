# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The public keys whose signatures Veil accepts. docs/SIGNING_AND_RELEASES.md explains them.

The name of a key comes from the key itself, see ``key_id``. To change keys, first release a
version that knows both, sign with the new one from then on, and remove the old one later.
"""

from __future__ import annotations

import base64
import hashlib
from collections.abc import Mapping
from dataclasses import dataclass

RELEASES = "veil-release-manifest-v1"
YT_DLP = "veil-ytdlp-manifest-v1"
DOMAINS = (RELEASES, YT_DLP)


@dataclass(frozen=True)
class TrustedKey:
    """An Ed25519 key, written as base64, and what it may sign."""

    public: str
    domains: tuple[str, ...] = DOMAINS

    @property
    def raw(self) -> bytes:
        return base64.b64decode(self.public, validate=True)


def key_id(raw: bytes) -> str:
    """Return the name of a public key."""
    return f"veil-{hashlib.sha256(raw).hexdigest()[:16]}"


# Printed by scripts/keygen_signing.py. Without a key, Veil installs no updates by itself.
TRUSTED_KEYS: Mapping[str, TrustedKey] = {
    "veil-174628ff31882ae4": TrustedKey("OWi5O+EUcj8qlA3WnSGYzJJ8p03i1ZD3/rewzZIXjoA="),
}
