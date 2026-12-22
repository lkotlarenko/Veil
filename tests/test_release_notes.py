# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The text of a release on GitHub."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import release_notes

CHANGELOG = """# Changelog

## 1.2.0 — Next (in progress)

- Unfinished.

## 1.1.0 — Better pictures

An introduction that is
wrapped. Read [SECURITY.md](SECURITY.md#network) or [this](https://example.org/a).

### Added
- One entry that
  is wrapped.
- Another.

```bash
one
two
```

## 1.0.0

- First.
"""


def test_only_the_section_of_the_version_is_used() -> None:
    text = release_notes.notes(CHANGELOG, "v1.1.0")
    assert text.startswith("## What's Changed\n\n**Better pictures**\n\nAn introduction that is wrapped. ")
    assert "\n### Added\n- One entry that is wrapped.\n- Another.\n\n```bash\none\ntwo\n```\n" in text
    assert "Unfinished" not in text and "First" not in text
    assert "\n- First.\n" in release_notes.notes(CHANGELOG, "1.0.0")


def test_links_work_outside_the_repository() -> None:
    text = release_notes.notes(CHANGELOG, "v1.1.0")
    assert "(https://github.com/lkotlarenko/Veil/blob/v1.1.0/SECURITY.md#network)" in text
    assert "(https://example.org/a)" in text


@pytest.mark.parametrize(
    ("tag", "message"), [("v1.2.0", "in progress"), ("v9.9.9", "no notes"), ("main", "not a version")]
)
def test_a_release_without_finished_notes_is_refused(tag: str, message: str) -> None:
    with pytest.raises(SystemExit, match=message):
        release_notes.notes(CHANGELOG, tag)


def test_every_finished_version_has_notes() -> None:
    changelog = (Path(release_notes.ROOT) / "CHANGELOG.md").read_text(encoding="utf-8")
    versions = re.findall(r"^## (\d+\.\d+\.\d+)(?!.*in progress)", changelog, re.MULTILINE)
    assert "0.12.0" in versions
    for version in versions:
        text = release_notes.notes(changelog, version)
        assert len(text) > 200 and "/compare/" not in text
