# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Nobody may commit a private key, whatever its file is called."""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import keygen_signing
import pytest

ROOT = Path(__file__).resolve().parents[1]
GIT = shutil.which("git") or ""
# With its first line, or only the text of an Ed25519 key without it.
KEY = re.compile(
    rb"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----\s+[A-Za-z0-9+/=:, -]{16}|MC4CAQAwBQYDK2VwBCIE[A-Za-z0-9+/]{20}"
)

pytestmark = pytest.mark.skipif(not GIT or not (ROOT / ".git").exists(), reason="needs the repository")


def git(*options: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run([GIT, *options], cwd=ROOT, capture_output=True, check=False)


def test_a_new_signing_key_is_recognised(tmp_path: Path) -> None:
    content = keygen_signing.create(tmp_path / "keys")[0].read_bytes()
    assert KEY.search(content)
    assert KEY.search(content.splitlines()[1]), "also without its first line"


def test_no_file_that_git_would_take_holds_a_private_key() -> None:
    listed = git("ls-files", "-z", "--cached", "--others", "--exclude-standard").stdout.decode().split("\0")
    files = [ROOT / name for name in listed if name and (ROOT / name).is_file()]
    assert files
    # Only the names, so that no key ends up in the output.
    found = [str(file.relative_to(ROOT)) for file in files if KEY.search(file.read_bytes())]
    assert found == []


@pytest.mark.parametrize(
    "name",
    [
        "veil-0123456789abcdef.private.pem", "docs/copy.pem", "AuthKey_1.p8", "certificate.p12", "signing.key",
        "key.der", "veil-signing/anything.txt", "VEIL_SIGNING_KEY", "VEIL_SIGNING_KEY.txt", "private-key.txt",
        "private_key", "id_ed25519", "veil.private.txt",
    ],
)  # fmt: skip
def test_git_ignores_files_that_look_like_keys(name: str) -> None:
    assert git("check-ignore", "--no-index", "--quiet", name).returncode == 0
