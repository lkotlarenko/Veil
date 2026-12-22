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


class PairingStore:
    """Holds at most one pairing, which a logged-in owner asked for."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._token = self._code = b""
        self._until = 0.0
        self._wrong = 0

    def create(self) -> Pairing:
        """Start a pairing. An earlier one stops working."""
        pairing = Pairing(secrets.token_urlsafe(24), f"{secrets.randbelow(10**6):06}")
        with self._lock:
            self._token, self._code = _hash(pairing.token), _hash(pairing.code)
            self._until, self._wrong = self._clock() + LIFETIME, 0
        return pairing

    def cancel(self) -> None:
        with self._lock:
            self._token = self._code = b""

    def redeem(self, value: str) -> bool:
        """Use the token or code. A few wrong guesses end the pairing."""
        given = _hash(value.strip().replace(" ", ""))
        with self._lock:
            if not self._token or self._clock() >= self._until:
                return False
            right = secrets.compare_digest(given, self._token) | secrets.compare_digest(given, self._code)
            self._wrong += not right
            if right or self._wrong >= MAX_WRONG:
                self._token = self._code = b""
            return right
