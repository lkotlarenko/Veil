# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Passwords, login limits and sessions."""

from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import json
import secrets
import threading
import time
import unicodedata
from collections import OrderedDict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Generic, TypeVar

from veil.core.errors import Problem
from veil.core.i18n import t
from veil.security.files import private_folder, write_private
from veil.security.passwords import is_easy

Clock = Callable[[], float]
T = TypeVar("T")

MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_BYTES = 4096
SCRYPT = {"n": 2**15, "r": 8, "p": 1}  # About 32 MiB and 0.1 s per guess.
SETUP_CODE_LIFETIME = 600.0
_CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # No characters that look alike.


def _password_bytes(password: str) -> bytes:
    # Devices may send "é" as one or two characters. Both must match.
    return unicodedata.normalize("NFC", password).encode("utf-8", "surrogatepass")


# Hashing needs much memory, so only one guess is checked at a time, for all people together.
_hashing = threading.Lock()


def _hash(password: bytes, salt: bytes, n: int, r: int, p: int) -> bytes:
    with _hashing:
        return hashlib.scrypt(password, salt=salt, n=n, r=r, p=p, maxmem=128 * n * r * 2, dklen=32)


def password_record(password: str) -> dict[str, Any]:
    """Return what may be saved of a password: how it was hashed, and the hash."""
    salt = secrets.token_bytes(16)
    digest = _hash(_password_bytes(password), salt, **SCRYPT)
    return {
        "scheme": "scrypt",
        **SCRYPT,
        "salt": base64.b64encode(salt).decode("ascii"),
        "hash": base64.b64encode(digest).decode("ascii"),
    }


def is_password_record(record: object) -> bool:
    return isinstance(record, dict) and {"n", "r", "p", "salt", "hash"} <= set(record)


# Somebody without a password is checked against this one, which nobody knows. So the answer takes just as long.
_NOBODY: dict[str, Any] = {"scheme": "scrypt", **SCRYPT, "salt": "AAAAAAAAAAAAAAAAAAAAAA==", "hash": ""}


def fits_password(record: dict[str, Any] | None, password: str) -> bool:
    candidate = _password_bytes(password)
    if len(candidate) > MAX_PASSWORD_BYTES:
        return False
    checked = record or _NOBODY
    digest = _hash(candidate, base64.b64decode(checked["salt"]), checked["n"], checked["r"], checked["p"])
    return hmac.compare_digest(digest, base64.b64decode(checked["hash"])) and record is not None


class OwnerPassword:
    """Stores the scrypt hash of the owner's password. The ones of other people are in the household's database."""

    def __init__(self, folder: Path, *, load: bool = True) -> None:
        self.path = folder / "auth.json"
        self._lock = threading.Lock()
        self._record: dict[str, Any] | None = None
        if load and self.path.exists():
            record = json.loads(self.path.read_text(encoding="utf-8"))
            if not is_password_record(record):
                raise Problem("The saved password is damaged. Set a new one.")
            self._record = record

    @property
    def is_set(self) -> bool:
        return self._record is not None

    def set(self, password: str) -> None:
        record = password_record(password)
        with self._lock:
            private_folder(self.path.parent)
            write_private(self.path, (json.dumps(record, indent=2) + "\n").encode("ascii"))
            self._record = record

    def verify(self, password: str) -> bool:
        return fits_password(self._record, password)


def check_new_password(password: str, names: Iterable[str] = ()) -> None:
    """``names`` are those of the person, which others would try first."""
    if len(password) < MIN_PASSWORD_LENGTH:
        raise Problem(t("Use at least {least} characters.", least=MIN_PASSWORD_LENGTH))
    if len(_password_bytes(password)) > MAX_PASSWORD_BYTES:
        raise Problem("The password is too long.")
    if is_easy(password, names):
        raise Problem("This password is easy to guess. Three or four words after each other are better, and easy to remember.", code="easy_password")  # fmt: skip


class SetupCode:
    """A one-time code that proves access to the computer.

    It is part of a link that Veil opens in the browser, or is shown in the
    terminal if Veil runs without a desktop.
    """

    def __init__(self, announce: Callable[[str], None], clock: Clock = time.monotonic) -> None:
        self._announce = announce
        self._clock = clock
        self._lock = threading.Lock()
        self._code = ""
        self._expires = 0.0

    def ensure(self) -> None:
        """Show a new code if there is none or the last one is too old."""
        with self._lock:
            if self._code and self._clock() < self._expires:
                return
            self._make()

    def renew(self) -> None:
        """Show a new code. The last one stops working."""
        with self._lock:
            self._make()

    def _make(self) -> None:
        self._code = "".join(secrets.choice(_CODE_ALPHABET) for _ in range(10))
        self._expires = self._clock() + SETUP_CODE_LIFETIME
        self._announce(f"{self._code[:5]}-{self._code[5:]}")

    def redeem(self, value: str) -> bool:
        """Accept the current code once."""
        given = "".join(ch for ch in value.upper() if ch.isalnum()).encode("utf-8", "replace")
        with self._lock:
            valid = bool(self._code) and self._clock() < self._expires
            if not hmac.compare_digest(given, self._code.encode("ascii")) or not valid:
                return False
            self._code = ""
            return True


def _network(address: str) -> str:
    """Group IPv6 addresses by network, because one device can have very many."""
    try:
        ip = ipaddress.ip_address(address.split("%", 1)[0])
    except ValueError:
        return address
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped:
            return str(ip.ipv4_mapped)
        if not ip.is_loopback:
            return str(ipaddress.ip_network((ip, 64), strict=False))
    return str(ip)


class LoginLimiter:
    """Slows down guessing for each address, for each person and for everyone together.

    Every wait is twice as long as the one before, up to a limit. Refused attempts do not
    count, so waiting always works and nobody can lock the owner out for good. The limits of a
    person and of everyone do not apply to this computer or to addresses from which that
    person logged in before. So somebody who guesses cannot keep anybody out of their own devices.

    ``who`` is the profile whose password is tried. Each one counts on its own, so
    nobody gets more guesses at the password of somebody else by logging in with the
    own one in between. It must be a name that exists.
    """

    FREE_PER_ADDRESS = 5
    FREE_PER_PERSON = 10
    FREE_IN_TOTAL = 20
    MAX_ADDRESS_DELAY = 300.0
    MAX_PERSON_DELAY = 900.0
    MAX_SHARED_DELAY = 30.0
    FORGET_AFTER = 1800.0
    CODES = "pair"  # Whoever has a code instead of a password. It is the id of nobody.
    MAX_ADDRESSES = 1024

    def __init__(self, clock: Clock = time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._failures: OrderedDict[tuple[str, str], tuple[int, float]] = OrderedDict()
        self._people: OrderedDict[str, tuple[int, float]] = OrderedDict()
        self._shared = (0, 0.0)
        self._known: OrderedDict[tuple[str, str], None] = OrderedDict()

    @staticmethod
    def _delay(count: int, free: int, maximum: float) -> float:
        return 0.0 if count < free else min(maximum, 2.0 ** min(count - free + 1, 16))

    def _current(self, entry: tuple[int, float], now: float) -> tuple[int, float]:
        return (0, 0.0) if now - entry[1] > self.FORGET_AFTER else entry

    def begin(self, address: str, who: str = "") -> float:
        """Return the seconds to wait, or 0 if one attempt may be made now.

        The attempt counts as failed until ``succeed`` is called, so parallel
        guesses cannot slip through.
        """
        key, now = _network(address), self._clock()
        with self._lock:
            count, last = self._current(self._failures.get((key, who), (0, 0.0)), now)
            wait = last + self._delay(count, self.FREE_PER_ADDRESS, self.MAX_ADDRESS_DELAY) - now
            shared_count, shared_last = self._current(self._shared, now)
            person_count, person_last = self._current(self._people.get(who, (0, 0.0)), now)
            exempt = (key, who) in self._known or key in {"127.0.0.1", "::1"}
            if who == self.CODES:
                person_count = (
                    0  # A code ends by itself after a few wrong guesses. Nobody shall wait for the next one.
                )
            if not exempt:
                wait = max(
                    wait,
                    person_last
                    + self._delay(person_count, self.FREE_PER_PERSON, self.MAX_PERSON_DELAY)
                    - now,
                    shared_last + self._delay(shared_count, self.FREE_IN_TOTAL, self.MAX_SHARED_DELAY) - now,
                )
            if wait > 0:
                return wait
            self._failures[key, who] = (count + 1, now)
            self._failures.move_to_end((key, who))
            while len(self._failures) > self.MAX_ADDRESSES:
                self._failures.popitem(last=False)
            if not exempt:
                self._shared = (shared_count + 1, now)
                self._people[who] = (person_count + 1, now)
                self._people.move_to_end(who)
                while len(self._people) > self.MAX_ADDRESSES:
                    self._people.popitem(last=False)
            return 0.0

    def succeed(self, address: str, who: str = "") -> None:
        key = _network(address)
        with self._lock:
            self._failures.pop((key, who), None)
            if (key, who) not in self._known and key not in {"127.0.0.1", "::1"}:
                self._shared = (max(0, self._shared[0] - 1), self._shared[1])
                # The right password takes back only its own attempt. The guesses of others still count.
                count, last = self._people.get(who, (0, 0.0))
                self._people[who] = (max(0, count - 1), last)
            self._known[key, who] = None
            self._known.move_to_end((key, who))
            while len(self._known) > 256:
                self._known.popitem(last=False)


@dataclass
class Session(Generic[T]):
    """One logged-in browser. ``data`` belongs to the web layer."""

    id: str
    profile: str  # Whose session this is. Nothing that a browser sends can change it.
    csrf: str
    address: str
    device: str
    data: T
    created: float
    last_seen: float
    key: str
    rotated: float
    next_key: str = ""
    old_key: str = ""
    old_until: float = 0.0
    started_at: float = field(default_factory=time.time)


class SessionStore(Generic[T]):
    """Sessions in memory. Only hashes of the cookies are kept."""

    IDLE_LIMIT = 12 * 3600.0
    AGE_LIMIT = 7 * 24 * 3600.0
    ROTATE_AFTER = 3600.0
    GRACE = 60.0  # Requests that were already on their way may use the old cookie.
    MAX_SESSIONS = 32  # Of one profile, so that nobody can push out the sessions of somebody else.

    def __init__(self, new_data: Callable[[], T], clock: Clock = time.monotonic) -> None:
        self._new_data = new_data
        self._clock = clock
        self._lock = threading.Lock()
        self._sessions: dict[str, Session[T]] = {}

    @staticmethod
    def _key(token: str) -> str:
        return hashlib.sha256(token.encode("utf-8", "surrogatepass")).hexdigest()

    def _drop_expired(self, now: float) -> None:
        for session in list(self._sessions.values()):
            if now - session.last_seen > self.IDLE_LIMIT or now - session.created > self.AGE_LIMIT:
                del self._sessions[session.id]

    def create(self, address: str, device: str, profile: str = "") -> tuple[str, Session[T]]:
        token, now = secrets.token_urlsafe(32), self._clock()
        session = Session(
            id=secrets.token_hex(8), profile=profile, csrf=secrets.token_urlsafe(32), address=address, device=device,
            data=self._new_data(), created=now, last_seen=now, key=self._key(token), rotated=now,
        )  # fmt: skip
        with self._lock:
            self._drop_expired(now)
            own = [item for item in self._sessions.values() if item.profile == profile]
            if len(own) >= self.MAX_SESSIONS:
                del self._sessions[min(own, key=lambda item: item.last_seen).id]
            self._sessions[session.id] = session
        return token, session

    def use(self, token: str) -> tuple[Session[T] | None, str]:
        """Return the session of a cookie, and a new cookie if it is time to rotate.

        The old cookie keeps working until the browser has shown the new one, so
        a lost response cannot log anybody out.
        """
        if not token:
            return None, ""
        key, now = self._key(token), self._clock()
        with self._lock:
            self._drop_expired(now)
            for session in self._sessions.values():
                if key == session.next_key:
                    session.old_key, session.old_until = session.key, now + self.GRACE
                    session.key, session.next_key = key, ""
                    break
                if key == session.key or (key == session.old_key and now < session.old_until):
                    break
            else:
                return None, ""
            session.last_seen = now
            if key != session.key or now - session.rotated < (
                self.GRACE if session.next_key else self.ROTATE_AFTER
            ):
                return session, ""
            fresh = secrets.token_urlsafe(32)
            session.next_key, session.rotated = self._key(fresh), now
            return session, fresh

    def end(self, session_id: str, profile: str | None = None) -> bool:
        """End one session. With ``profile``, those of other people do not exist."""
        with self._lock:
            session = self._sessions.get(session_id)
            if session is None or profile not in {None, session.profile}:
                return False
            del self._sessions[session_id]
            return True

    def is_open(self, session_id: str) -> bool:
        with self._lock:
            self._drop_expired(self._clock())
            return session_id in self._sessions

    def end_all(self, profile: str) -> None:
        with self._lock:
            self._sessions = {name: item for name, item in self._sessions.items() if item.profile != profile}

    def all(self, profile: str) -> list[Session[T]]:
        with self._lock:
            self._drop_expired(self._clock())
            own = [session for session in self._sessions.values() if session.profile == profile]
            return sorted(own, key=lambda session: session.created)
