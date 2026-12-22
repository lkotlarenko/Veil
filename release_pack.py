#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Build the Veil release archive from an explicit allowlist.

A file is packaged only if it is listed here. New private files are therefore
left out by default instead of having to be remembered and excluded.
"""

from __future__ import annotations

import gzip
import hashlib
import io
import re
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent

ALLOWED_FILES = (
    ".gitattributes",
    ".gitignore",
    "ARCHITECTURE.md",
    "CHANGELOG.md",
    "CLAUDE.md",
    "CODE_OF_CONDUCT.md",
    "CONTRIBUTING.md",
    "LICENSE",
    "PRIVACY.md",
    "README.md",
    "SECURITY.md",
    "THIRD_PARTY_NOTICES.md",
    "app.py",
    "bootstrap.py",
    "debug.sh",
    "doctor.sh",
    "install.sh",
    "pyproject.toml",
    "release_pack.py",
    "requirements-dev.txt",
    "requirements-ui.txt",
    "requirements.txt",
    "run.bat",
    "run.ps1",
    "run.sh",
    "setup.bat",
    "setup.ps1",
)
# Folder -> file types that may be packaged from it, including subfolders.
ALLOWED_TREES = {
    ".github": {".md", ".yml"},
    "docs": {".md"},
    "src": {".css", ".html", ".js", ".py", ".svg", ".webmanifest"},
    "tests": {".json", ".py"},
}
EXECUTABLE_SUFFIXES = {".sh"}

sys.path.insert(0, str(ROOT / "src"))
from veil import __version__  # noqa: E402 - needs the path above

# Second line of defence, in case someone adds a private file to the lists above.
FORBIDDEN_NAME = re.compile(
    r"^(\.env.*|sources\.json.*|auth\.json.*|local\.(path|password)|.*\.(pem|key|p12|pfx|log|tmp|db|db-wal|db-shm))$",
    re.IGNORECASE,
)


def release_files(root: Path) -> list[Path]:
    """Return the relative paths to package, in a stable order."""
    selected = [Path(name) for name in ALLOWED_FILES]
    missing = [str(name) for name in selected if not (root / name).is_file()]
    if missing:
        raise SystemExit(f"Missing release files: {', '.join(missing)}")
    for folder, suffixes in ALLOWED_TREES.items():
        for path in (root / folder).rglob("*"):
            relative = path.relative_to(root)
            if path.suffix in suffixes and path.is_file() and "__pycache__" not in relative.parts:
                selected.append(relative)
    for relative in selected:
        if FORBIDDEN_NAME.match(relative.name) or ".git" in relative.parts:
            raise SystemExit(f"Refusing to package a private file: {relative}")
        if any((root / part).is_symlink() for part in (relative, *relative.parents)):
            raise SystemExit(f"Refusing to package a symbolic link: {relative}")
    return sorted(selected, key=lambda item: item.as_posix())


def build(root: Path, out_dir: Path) -> tuple[Path, Path]:
    """Write the archive and its checksum. The same input gives the same bytes."""
    top = f"veil-media-v{__version__}"
    out_dir.mkdir(parents=True, exist_ok=True)
    archive = out_dir / f"{top}.tar.gz"
    checksum = out_dir / f"{top}.tar.gz.sha256"
    buffer = io.BytesIO()
    with (
        gzip.GzipFile(filename="", mode="wb", fileobj=buffer, mtime=0) as zipped,
        tarfile.open(fileobj=zipped, mode="w", format=tarfile.PAX_FORMAT) as tar,
    ):
        for relative in release_files(root):
            data = (root / relative).read_bytes()
            info = tarfile.TarInfo(f"{top}/{relative.as_posix()}")
            info.size = len(data)
            info.mode = 0o755 if relative.suffix in EXECUTABLE_SUFFIXES else 0o644
            tar.addfile(info, io.BytesIO(data))
    archive.write_bytes(buffer.getvalue())
    digest = hashlib.sha256(buffer.getvalue()).hexdigest()
    checksum.write_text(f"{digest}  {archive.name}\n", encoding="utf-8")
    return archive, checksum


if __name__ == "__main__":
    for output in build(ROOT, ROOT / "dist"):
        print(output)
