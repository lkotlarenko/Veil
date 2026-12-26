# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Which authorities Veil trusts when it talks to websites.

The system decides. But an installed Veil brings its own OpenSSL, which only knows the folder of the computer it was
built on: ``/usr/lib/ssl`` of Ubuntu, for example, does not exist on Arch or Fedora. Without a second look, Veil would
trust nobody there and call every website wrong. Nothing here switches off a check.
"""

from __future__ import annotations

import ssl
import sys
from pathlib import Path

# Where systems keep the list of the authorities they trust: Debian, Arch and Alpine; Fedora; openSUSE; macOS and BSD.
SYSTEM_FILES = (
    "/etc/ssl/certs/ca-certificates.crt",
    "/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem",
    "/etc/pki/tls/certs/ca-bundle.crt",
    "/etc/ssl/ca-bundle.pem",
    "/etc/ssl/cert.pem",
)


def _bundled() -> Path:
    """The list of Mozilla, which comes with Veil."""
    import certifi

    return Path(certifi.where())


def _usable(file: Path) -> bool:
    try:
        ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT).load_verify_locations(file)
    except (OSError, ValueError):  # Missing, not readable, or without any certificate.
        return False
    return True


def authority_file() -> Path:
    """Return one file with trusted authorities, for programs that can only be given a file."""
    if sys.platform == "win32":
        return _bundled()  # Windows has no such file.
    chosen = ssl.get_default_verify_paths().cafile
    for name in (chosen, *SYSTEM_FILES):
        if name and _usable(file := Path(name)):
            return file
    return _bundled()


def client_context() -> ssl.SSLContext:
    """Return the settings for connections to websites: certificate and name are always checked."""
    context = ssl.create_default_context()
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    if sys.platform in {"win32", "darwin"}:
        # Windows only fetches an authority when one of its own programs needs it, and Python cannot ask macOS.
        context.load_verify_locations(_bundled())
    elif not context.get_ca_certs():
        context.load_verify_locations(authority_file())
    return context
