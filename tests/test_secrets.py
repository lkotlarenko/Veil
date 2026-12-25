# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from veil.core.database import Database
from veil.security import secrets
from veil.security.secrets import FileKeeper, KeyKeeper, MacKeeper, SecretsLocked, SecretStore, WindowsKeeper


class Locked:
    """A key store that does not answer, like a locked keyring."""

    name = "locked"

    def keep(self, vault: str, key: bytes) -> bytes:
        raise OSError("locked")

    def fetch(self, vault: str, sealed: bytes) -> bytes:
        raise OSError("locked")

    def forget(self, vault: str) -> None:
        raise OSError("locked")


def open_database(folder: Path) -> Database:
    database = Database(folder / "veil.db")
    database.migrate({"secrets": secrets.MIGRATIONS})
    return database


def everything_in(folder: Path) -> bytes:
    return b"".join(file.read_bytes() for file in folder.rglob("*") if file.is_file())


def test_secrets_survive_a_restart_and_are_encrypted(tmp_path: Path) -> None:
    database = open_database(tmp_path)
    store = SecretStore(database, [FileKeeper(tmp_path)])
    assert store.get("api") is None
    assert not (tmp_path / "vault.key").exists(), "no key is made before it is needed"
    store.set("api", "very-secret-ü")
    store.set("other", "very-secret-ü")
    sealed = [bytes(row["sealed"]) for row in database.read("SELECT sealed FROM secrets")]
    assert sealed[0] != sealed[1], "equal secrets must not look equal"
    database.close()
    assert "very-secret-ü".encode() not in everything_in(tmp_path)

    database = open_database(tmp_path)
    store = SecretStore(database, [FileKeeper(tmp_path)])
    assert store.get("api") == "very-secret-ü"
    store.set("api", "")
    assert not store.has("api")
    database.close()
    if os.name == "posix":
        assert (tmp_path / "vault.key").stat().st_mode & 0o077 == 0


def test_a_secret_cannot_be_moved_to_another_name(tmp_path: Path) -> None:
    database = open_database(tmp_path)
    store = SecretStore(database, [FileKeeper(tmp_path)])
    store.set("harmless", "a")
    store.set("tls/authority", "b")
    database.write("UPDATE secrets SET sealed = (SELECT sealed FROM secrets WHERE name = 'harmless')")
    assert store.get("harmless") == "a"
    with pytest.raises(SecretsLocked, match="damaged"):
        store.get("tls/authority")
    database.close()


def test_a_locked_key_store_never_costs_the_stored_secrets(tmp_path: Path) -> None:
    class Unlocked(FileKeeper):
        name = "locked"

    database = open_database(tmp_path)
    SecretStore(database, [Unlocked(tmp_path)]).set("api", "precious")
    locked: list[KeyKeeper] = [Locked(), FileKeeper(tmp_path)]
    store = SecretStore(database, locked)
    with pytest.raises(SecretsLocked, match="Unlock"):
        store.get("api")
    with pytest.raises(SecretsLocked):
        store.set("new", "value")
    assert SecretStore(database, [Unlocked(tmp_path)]).get("api") == "precious"
    database.close()


def test_without_a_system_key_store_an_owner_only_file_is_used(tmp_path: Path) -> None:
    database = open_database(tmp_path)
    store = SecretStore(database, [Locked(), FileKeeper(tmp_path)])
    store.set("api", "value")
    assert store.keeper == "file"
    database.close()


@pytest.mark.skipif(sys.platform != "win32", reason="needs Windows")
def test_windows_protects_the_key(tmp_path: Path) -> None:
    keeper = WindowsKeeper()
    sealed = keeper.keep("vault", b"k" * 32)
    assert b"k" * 32 not in sealed
    assert keeper.fetch("vault", sealed) == b"k" * 32
    with pytest.raises(OSError):
        keeper.fetch("another", sealed)


@pytest.mark.skipif(sys.platform != "darwin", reason="needs macOS")
def test_the_mac_keychain_keeps_the_key(tmp_path: Path) -> None:
    """Uses a keychain of its own, never the one of the person who runs the tests."""
    chain = str(tmp_path / "test.keychain-db")
    tool = "/usr/bin/security"
    subprocess.run([tool, "create-keychain", "-p", "test", chain], check=True)
    try:
        subprocess.run([tool, "unlock-keychain", "-p", "test", chain], check=True)
        keeper = MacKeeper(chain)
        assert keeper.keep("abc123", b"k" * 32) == b""
        assert keeper.fetch("abc123", b"") == b"k" * 32
        with pytest.raises(OSError):
            keeper.fetch("def456", b"")
    finally:
        subprocess.run([tool, "delete-keychain", chain], check=True)


@pytest.mark.skipif(sys.platform != "linux", reason="needs Linux")
def test_the_secret_service_receives_the_key_on_standard_input(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A stand-in for secret-tool. The real one would open the keyring of the user."""
    tool = tmp_path / "secret-tool"
    tool.write_text(
        '#!/bin/sh\necho "$@" >> "$0.log"\n'
        'case "$1" in store) /bin/cat > "$0.$6";; lookup) /bin/cat "$0.$5";; esac\n'
    )
    tool.chmod(0o700)
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", "unix:path=/nowhere")
    keeper = secrets.LinuxKeeper()
    assert keeper.keep("abc123", b"k" * 32) == b""
    assert keeper.fetch("abc123", b"") == b"k" * 32
    assert (b"k" * 32).hex() not in (tmp_path / "secret-tool.log").read_text()
    with pytest.raises(OSError):
        keeper.fetch("def456", b"")
    monkeypatch.delenv("DBUS_SESSION_BUS_ADDRESS")
    with pytest.raises(OSError):
        keeper.fetch("abc123", b"")
