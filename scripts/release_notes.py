#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Prints the notes of one release: ``python scripts/release_notes.py v0.13.0``.

They are the section of that version in CHANGELOG.md. GitHub shows every line
break of a release, so wrapped lines are joined.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = "https://github.com/lkotlarenko/Veil"
_VERSION = re.compile(r"v?(\d+\.\d+\.\d+)")
_BLOCK = re.compile(r"\s*([-*] |\d+\. |#|\||>|```)")
_RELATIVE_LINK = re.compile(r"\]\((?!https?://|#)([^)\s]+)\)")


def section(changelog: str, version: str) -> tuple[str, str]:
    """Return the headline and the text of one version."""
    pattern = rf"^## {re.escape(version)}(?: — (?P<title>[^\n]+))?\n(?P<text>.*?)(?=^## |\Z)"
    found = re.search(pattern, changelog, re.MULTILINE | re.DOTALL)
    if not found or not found["text"].strip():
        raise SystemExit(f"CHANGELOG.md has no notes for {version}.")
    title = found["title"] or ""
    if "in progress" in title:
        raise SystemExit(f"CHANGELOG.md says that {version} is still in progress.")
    return title, found["text"].strip()


def unwrap(text: str) -> str:
    """Join the lines of each paragraph and list entry."""
    lines: list[str] = []
    code = False
    for line in text.splitlines():
        joins = lines and lines[-1].strip() and line.strip() and not _BLOCK.match(line)
        if code or not joins or lines[-1].startswith(("#", "```")):
            lines.append(line.rstrip())
        else:
            lines[-1] += f" {line.strip()}"
        if line.startswith("```"):
            code = not code
    return "\n".join(lines)


def notes(changelog: str, tag: str) -> str:
    match = _VERSION.fullmatch(tag)
    if not match:
        raise SystemExit(f"{tag} is not a version like v1.2.3.")
    title, text = section(changelog, match[1])
    # The page of a release is outside the repository, so links need the full address.
    text = _RELATIVE_LINK.sub(rf"]({REPOSITORY}/blob/v{match[1]}/\1)", unwrap(text))
    headline = f"**{title}**\n\n" if title else ""
    return (
        f"## What's Changed\n\n{headline}{text}\n\n"
        "## Install\n\n"
        f"Choose the file for your system in [Install]({REPOSITORY}/blob/v{match[1]}/README.md#install). "
        "Veil itself uses the files that end with `update.zip` and `veil-release.json`. "
        "`SHA256SUMS.txt` holds the checksums of all files.\n"
    )


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Use: python scripts/release_notes.py v1.2.3")
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    sys.stdout.write(notes((ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), sys.argv[1]))
