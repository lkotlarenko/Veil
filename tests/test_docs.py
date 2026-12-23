# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DOCUMENTS = sorted([*ROOT.glob("*.md"), *(ROOT / "docs").glob("*.md"), *(ROOT / ".github").rglob("*.md")])


@pytest.mark.parametrize("document", DOCUMENTS, ids=lambda path: path.name)
def test_relative_links_point_to_real_files(document: Path) -> None:
    text = document.read_text(encoding="utf-8")
    # Also pictures that need HTML, for example one for each theme.
    targets = re.findall(r"\]\(([^)#\s]+)(?:#[^)]*)?\)", text) + re.findall(
        r'<[^>]* (?:src|srcset)="([^"]+)"', text
    )
    for target in targets:
        if "://" not in target and not target.startswith("mailto:"):
            assert (document.parent / target).exists(), f"{document.name} links to missing {target}"


# Files from other projects keep their licence. THIRD_PARTY_NOTICES.md contains its text.
OTHER_LICENCES = {
    "icons.js": "ISC AND MIT",
    "parse5.js": "MIT AND BSD-2-Clause",
    "strokes.js": "CC-BY-SA-4.0",
}


def test_source_files_state_their_licence() -> None:
    files: list[Path] = []
    for folder in ("scripts", "src", "tests"):
        files += [
            path
            for path in (ROOT / folder).rglob("*")
            if path.suffix in {".py", ".js", ".css", ".html", ".svg"}
        ]
    missing = [
        str(path)
        for path in files
        if f"SPDX-License-Identifier: {OTHER_LICENCES.get(path.name, 'AGPL-3.0-or-later')}"
        not in path.read_text(encoding="utf-8")
    ]
    assert missing == []


def test_the_root_folder_holds_no_scripts() -> None:
    """Scripts belong into the folder scripts. See section 8 of CLAUDE.md."""
    scripts = {".bat", ".cmd", ".command", ".js", ".ps1", ".py", ".sh"}
    assert [path.name for path in ROOT.iterdir() if path.suffix in scripts] == []
