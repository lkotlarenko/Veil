# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stores secrets encrypted. The key is kept by the operating system."""

from __future__ import annotations

import base64
import binascii
import logging
import os
import secrets
import sys
import threading
from pathlib import Path
from typing import Protocol

from veil.core.database import Database, Migration
from veil.core.errors import Problem
from veil.core.process import ProcessError, find_binary, run
from veil.security.files import write_private

log = logging.getLogger("veil")

MIGRATIONS: tuple[Migration, ...] = (
    ("CREATE TABLE secrets (name TEXT PRIMARY KEY, sealed BLOB NOT NULL) WITHOUT ROWID",
     "CREATE TABLE vault (id TEXT PRIMARY KEY, keeper TEXT NOT NULL, sealed BLOB NOT NULL)"),
)  # fmt: skip
KEY_BYTES = 32
NONCE_BYTES = 12
# Long enough to type a password if the system asks for one.
KEEPER_TIMEOUT = 45.0
_SERVICE = "Veil"


class SecretsLocked(Problem):
    status = 503
    code = "secrets_locked"


class KeyKeeper(Protocol):
    """A place of the operating system that keeps one key."""

    name: str

    def keep(self, vault: str, key: bytes) -> bytes:
        """Store the key. The result is saved in the database and must not reveal it."""

    def fetch(self, vault: str, sealed: bytes) -> bytes:
        """Return the key or raise OSError."""

    def forget(self, vault: str) -> None:
        """Delete the key, or raise OSError."""


class WindowsKeeper:
    """DPAPI: only the same Windows user can decrypt the key."""

    name = "windows"

    def keep(self, vault: str, key: bytes) -> bytes:
        if sys.platform != "win32":
            raise OSError("Only on Windows.")
        from veil.core import windows

        return windows.protect(key, vault.encode("ascii"))

    def fetch(self, vault: str, sealed: bytes) -> bytes:
        if sys.platform != "win32":
            raise OSError("Only on Windows.")
        from veil.core import windows

        return windows.unprotect(sealed, vault.encode("ascii"))

    def forget(self, vault: str) -> None:
        """Windows keeps nothing: the encrypted key is only in the database."""


class MacKeeper:
    """The login keychain. The key is passed on standard input, never as an argument."""

    name = "macos"
    _tool = Path("/usr/bin/security")

    def __init__(self, keychain: str = "") -> None:
        self._keychain = keychain

    def keep(self, vault: str, key: bytes) -> bytes:
        command = f'add-generic-password -U -a {vault} -s {_SERVICE} -w {key.hex()} "{self._keychain}"'
        self._run(["-i"], command.removesuffix(' ""').encode() + b"\n")
        if self.fetch(vault, b"") != key:
            raise OSError("The keychain did not store the key.")
        return b""

    def fetch(self, vault: str, sealed: bytes) -> bytes:
        options = ["find-generic-password", "-a", vault, "-s", _SERVICE, "-w"]
        answer = self._run([*options, *([self._keychain] if self._keychain else [])])
        return _key_from_text(answer)

    def forget(self, vault: str) -> None:
        options = ["delete-generic-password", "-a", vault, "-s", _SERVICE]
        self._run([*options, *([self._keychain] if self._keychain else [])])

    def _run(self, options: list[str], data: bytes | None = None) -> bytes:
        return _ask(self._tool, options, data, {})


class LinuxKeeper:
    """The Secret Service of GNOME, KDE and others, through ``secret-tool``."""

    name = "linux"

    def _run(self, options: list[str], data: bytes | None = None) -> bytes:
        tool = find_binary("secret-tool")
        address = os.environ.get("DBUS_SESSION_BUS_ADDRESS")
        if tool is None or not address:
            raise OSError("There is no Secret Service.")
        passed = {"DBUS_SESSION_BUS_ADDRESS": address}
        for name in ("XDG_RUNTIME_DIR", "DISPLAY", "WAYLAND_DISPLAY"):
            if name in os.environ:
                passed[name] = os.environ[name]
        return _ask(tool, options, data, passed)

    def keep(self, vault: str, key: bytes) -> bytes:
        self._run(["store", "--label=Veil", "application", _SERVICE, "vault", vault], key.hex().encode())
        if self.fetch(vault, b"") != key:
            raise OSError("The Secret Service did not store the key.")
        return b""

    def fetch(self, vault: str, sealed: bytes) -> bytes:
        return _key_from_text(self._run(["lookup", "application", _SERVICE, "vault", vault]))

    def forget(self, vault: str) -> None:
        self._run(["clear", "application", _SERVICE, "vault", vault])


class FileKeeper:
    """An owner-only file, for systems without a key store.

    This does not protect against someone who can read all files of the user. It
    keeps secrets out of copies of the database.
    """

    name = "file"

    def __init__(self, folder: Path) -> None:
        self._path = folder / "vault.key"

    def keep(self, vault: str, key: bytes) -> bytes:
        write_private(self._path, base64.b64encode(key) + b"\n")
        return b""

    def fetch(self, vault: str, sealed: bytes) -> bytes:
        return _checked(base64.b64decode(self._path.read_bytes()))

    def forget(self, vault: str) -> None:
        self._path.unlink(missing_ok=True)


def _checked(key: bytes) -> bytes:
    if len(key) != KEY_BYTES:
        raise OSError("The key is missing or damaged.")
    return key


def _key_from_text(text: bytes) -> bytes:
    try:
        return _checked(bytes.fromhex(text.decode("ascii").strip()))
    except ValueError as exc:
        raise OSError("The key is missing or damaged.") from exc


def _ask(tool: Path, options: list[str], data: bytes | None, environment: dict[str, str]) -> bytes:
    try:
        result = run(tool, options, timeout=KEEPER_TIMEOUT, data=data, environment=environment)
    except ProcessError as exc:
        raise OSError(str(exc)) from exc
    if result.code != 0:
        raise OSError("The key store refused the request.")
    return result.output


def system_keepers(folder: Path) -> list[KeyKeeper]:
    """Return the key stores to try, best first. VEIL_KEY_STORE=file skips the system's own."""
    file = FileKeeper(folder)
    if os.environ.get("VEIL_KEY_STORE") == "file":
        return [file]
    if sys.platform == "win32":
        return [WindowsKeeper()]
    return [MacKeeper() if sys.platform == "darwin" else LinuxKeeper(), file]


class SecretStore:
    """Named secrets, each encrypted with AES-256-GCM and bound to its name.

    The key is fetched when the first secret is used, because the system may ask
    the user to unlock the key store. What belongs to the computer lies in another database than what belongs to its
    owner, but both use the same key: ``other`` is the store that has it.
    """

    def __init__(
        self, database: Database, keepers: list[KeyKeeper], other: SecretStore | None = None
    ) -> None:
        self._database = database
        self._keepers = keepers
        self._other = other
        self._lock = threading.RLock()
        self._key: bytes | None = None

    def _new_key(self) -> bytes:
        key, vault = secrets.token_bytes(KEY_BYTES), secrets.token_hex(16)
        for keeper in self._keepers:
            try:
                sealed = keeper.keep(vault, key)
            except OSError as exc:
                log.debug("Key store %s is not available: %s", keeper.name, exc)
                continue
            self._database.write("INSERT INTO vault VALUES (?, ?, ?)", vault, keeper.name, sealed)
            return key
        raise SecretsLocked("Veil could not store its key on this computer. Restart Veil and try again.")

    def _load_key(self) -> bytes:
        if self._other is not None:
            return self._other._load_key()
        with self._lock:
            if self._key is None:
                rows = self._database.read("SELECT id, keeper, sealed FROM vault")
                if not rows:
                    self._key = self._new_key()
                    return self._key
                keeper = next((item for item in self._keepers if item.name == rows[0]["keeper"]), None)
                try:
                    if keeper is None:
                        raise OSError("This key store is not available here.")
                    self._key = keeper.fetch(rows[0]["id"], rows[0]["sealed"])
                except (OSError, binascii.Error) as exc:
                    log.debug("The key could not be read: %s", exc)
                    # Never make a new key here: that would destroy all stored secrets.
                    raise SecretsLocked(
                        "Veil could not open its saved passwords and keys. Unlock the password store"
                        " (keyring) of this computer, then try again."
                    ) from exc
            return self._key

    def get(self, name: str) -> str | None:
        rows = self._database.read("SELECT sealed FROM secrets WHERE name = ?", name)
        if not rows:
            return None
        from cryptography.exceptions import InvalidTag
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        sealed = bytes(rows[0]["sealed"])
        try:
            plain = AESGCM(self._load_key()).decrypt(
                sealed[:NONCE_BYTES], sealed[NONCE_BYTES:], name.encode()
            )
        except InvalidTag as exc:
            raise SecretsLocked("A saved password or key is damaged. Please enter it again.") from exc
        return plain.decode("utf-8")

    def set(self, name: str, value: str) -> None:
        """Store a secret. An empty value deletes it."""
        if not value:
            self._database.write("DELETE FROM secrets WHERE name = ?", name)
            return
        self._database.write(
            "INSERT INTO secrets VALUES (?, ?) ON CONFLICT DO UPDATE SET sealed = excluded.sealed",
            name,
            self.seal(name, value),
        )

    def seal(self, name: str, value: str) -> bytes:
        """Return a secret as it is stored. Only this name can open it again."""
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        nonce = secrets.token_bytes(NONCE_BYTES)
        return nonce + AESGCM(self._load_key()).encrypt(nonce, value.encode("utf-8"), name.encode())

    def names(self) -> list[str]:
        return [str(row["name"]) for row in self._database.read("SELECT name FROM secrets ORDER BY name")]

    def forget(self, start: str) -> None:
        """Delete all secrets whose names begin like this."""
        self._database.write("DELETE FROM secrets WHERE substr(name, 1, ?) = ?", len(start), start)

    def has(self, name: str) -> bool:
        return bool(self._database.read("SELECT 1 FROM secrets WHERE name = ?", name))

    @property
    def keeper(self) -> str:
        """Name the key store in use, or return an empty text if there is no key yet."""
        if self._other is not None:
            return self._other.keeper
        rows = self._database.read("SELECT keeper FROM vault")
        return str(rows[0]["keeper"]) if rows else ""

    def destroy_key(self) -> None:
        """Take the key out of the key store, because everything that it opens is about to be deleted."""
        with self._lock:
            for row in self._database.read("SELECT id, keeper FROM vault"):
                keeper = next((item for item in self._keepers if item.name == row["keeper"]), None)
                try:
                    if keeper is not None:
                        keeper.forget(row["id"])
                except OSError as exc:  # Without the database, the key opens nothing.
                    log.debug("The key could not be deleted: %s", exc)
            self._key = None
