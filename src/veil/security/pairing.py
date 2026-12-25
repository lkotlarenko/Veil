# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""One-time codes that log in another device without the password."""

from __future__ import annotations

import hashlib
import secrets
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

LIFETIME = 120.0
MAX_WRONG = 5


@dataclass(frozen=True)
class Pairing:
    """The token is for the QR code, the code for typing. Either works once."""

    token: str
    code: str


def _hash(value: str) -> bytes:
    return hashlib.sha256(value.encode("utf-8", "surrogatepass")).digest()


@dataclass
class _Open:
    token: bytes
    code: bytes
    until: float
    wrong: int = 0


class PairingStore:
    """Holds at most one pairing for each profile, which a logged-in device of this profile asked for."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._open: dict[str, _Open] = {}

    def create(self, profile: str) -> Pairing:
        """Start a pairing for a profile. Its earlier one stops working."""
        with self._lock:
            self._open.pop(profile, None)
            taken = {pairing.code for pairing in self._open.values()}
            while _hash(code := f"{secrets.randbelow(10**6):06}") in taken:
                continue
            pairing = Pairing(secrets.token_urlsafe(24), code)
            self._open[profile] = _Open(_hash(pairing.token), _hash(code), self._clock() + LIFETIME)
        return pairing

    def cancel(self, profile: str | None = None) -> None:
        """End the pairing of a profile, or of all."""
        with self._lock:
            if profile is None:
                self._open.clear()
            else:
                self._open.pop(profile, None)

    def redeem(self, value: str) -> str | None:
        """Use the token or code, and return whose device this is now. A few wrong guesses end all pairings."""
        given = _hash(value.strip().replace(" ", ""))
        with self._lock:
            now = self._clock()
            self._open = {name: item for name, item in self._open.items() if now < item.until}
            found = None
            for name, item in self._open.items():
                if secrets.compare_digest(given, item.token) | secrets.compare_digest(given, item.code):
                    found = name
            if found is not None:
                del self._open[found]
                return found
            for item in self._open.values():
                item.wrong += 1
            self._open = {name: item for name, item in self._open.items() if item.wrong < MAX_WRONG}
            return None
