#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Makes the key that signs updates: ``python scripts/keygen_signing.py``.

Run it once, on your own computer. The private key goes into a file that only you can read,
outside every Git folder. Only the public key is printed. docs/SIGNING_AND_RELEASES.md
describes what to do with both.
"""

from __future__ import annotations

import argparse
import base64
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from cryptography.hazmat.primitives import serialization as form  # noqa: E402 - needs the path above
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402

from veil.security.trusted_keys import key_id  # noqa: E402


def outside_git(folder: Path) -> bool:
    return not any((parent / ".git").exists() for parent in (folder, *folder.parents))


def create(folder: Path) -> tuple[Path, str, str]:
    """Write a new private key. Return its file, its name and the public key."""
    folder = folder.expanduser().resolve()
    if not outside_git(folder) or folder.is_relative_to(ROOT):
        raise SystemExit("Choose a folder outside the repository, so that the key can never be committed.")
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    key = Ed25519PrivateKey.generate()
    raw = key.public_key().public_bytes(form.Encoding.Raw, form.PublicFormat.Raw)
    file = folder / f"{key_id(raw)}.private.pem"
    descriptor = os.open(file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "wb") as target:
        target.write(key.private_bytes(form.Encoding.PEM, form.PrivateFormat.PKCS8, form.NoEncryption()))
    return file, key_id(raw), base64.b64encode(raw).decode()


def main() -> None:
    parser = argparse.ArgumentParser(description="Make a new key for signing updates of Veil.")
    parser.add_argument(
        "--folder", type=Path, default=Path("~/veil-signing"), help="where the private key goes"
    )
    file, name, public = create(parser.parse_args().folder)
    print(
        f"Public key, for src/veil/security/trusted_keys.py. It is not secret:\n\n"
        f'    "{name}": TrustedKey("{public}"),\n\n'
        f"The private key is in this file. Never show it to anybody:\n\n    {file}\n\n"
        "Now copy that file to a USB stick or a password manager that is not on this computer.\n"
        "Without the copy, nobody can publish updates any more if the file is lost."
    )


if __name__ == "__main__":
    main()
