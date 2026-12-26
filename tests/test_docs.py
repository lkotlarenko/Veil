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


# Files that Veil makes itself, and those of versions before 0.11.0.
MADE_BY_VEIL = {"SHA256SUMS.txt", "veil-release.json", "auth.json", "start.json", "sources.json"}
NAMED = re.compile(r"`([\w/.-]+\.(?:py|js|css|json|yml|toml|txt|html|md|iss))`")


@pytest.mark.parametrize("document", DOCUMENTS, ids=lambda path: path.name)
def test_documents_only_name_files_that_exist(document: Path) -> None:
    """Files get other names and parts, and a guide to a file that is gone helps nobody."""
    skipped = {".git", ".venv", "node_modules", "__pycache__"}
    files = {path.relative_to(ROOT).as_posix() for path in ROOT.rglob("*") if not skipped & set(path.parts)}
    text = document.read_text(encoding="utf-8")
    if document.name in {"CHANGELOG.md", "ROADMAP.md"}:
        return  # They tell what was there at the time.
    missing = [
        name for name in NAMED.findall(text)
        if name not in MADE_BY_VEIL and not any(f"/{file}".endswith(f"/{name}") for file in files)
    ]  # fmt: skip
    assert missing == []


def test_the_root_folder_holds_only_what_belongs_there() -> None:
    known = {
        "ARCHITECTURE.md", "CHANGELOG.md", "CLAUDE.md", "CODE_OF_CONDUCT.md", "CONTRIBUTING.md", "LICENSE", "PRIVACY.md", "README.md", "SECURITY.md",
        "THIRD_PARTY_NOTICES.md", "pyproject.toml",
    }  # fmt: skip
    folders = {"docs", "packaging", "scripts", "src", "tests"}
    found = {path.name for path in ROOT.iterdir() if not path.name.startswith(".")}
    extra = {
        name for name in found - known - folders if not re.fullmatch(r"requirements[\w-]*\.(txt|in)", name)
    }
    # What tools and somebody's own Veil leave behind is not part of the project. Git ignores it.
    ignored = (ROOT / ".gitignore").read_text(encoding="utf-8")
    assert [name for name in extra if name not in ignored] == []
