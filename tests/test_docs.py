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
    for target in re.findall(r"\]\(([^)#\s]+)(?:#[^)]*)?\)", document.read_text(encoding="utf-8")):
        if "://" not in target and not target.startswith("mailto:"):
            assert (document.parent / target).exists(), f"{document.name} links to missing {target}"


# Files from other projects keep their licence. THIRD_PARTY_NOTICES.md contains its text.
OTHER_LICENCES = {"icons.js": "ISC AND MIT"}


def test_source_files_state_their_licence() -> None:
    files = [*ROOT.glob("*.py"), *ROOT.glob("*.sh"), *ROOT.glob("*.ps1"), *ROOT.glob("*.bat")]
    for folder in ("src", "tests"):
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
