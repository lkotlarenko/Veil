# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""An icon that does not exist is shown as a plain one, so nobody would notice it at once."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "src" / "veil"
ICONS = SOURCE / "web" / "static" / "kit" / "icons.js"
NAME = r"([a-z][a-z0-9]*(?:-[a-z0-9]+)*)"
USES = {
    ".js": re.compile(rf"""\bicon(?:: |\(| = )['"]{NAME}['"]"""),
    ".py": re.compile(rf"""\bicon="{NAME}\""""),
    ".json": re.compile(rf"""\"icon": "{NAME}\""""),
}


def test_every_icon_exists() -> None:
    known = set(re.findall(rf'^  "{NAME}": ', ICONS.read_text(encoding="utf-8"), re.MULTILINE))
    used = {
        (name, path.relative_to(ROOT).as_posix())
        for path in SOURCE.rglob("*")
        if path.suffix in USES and path != ICONS
        for name in USES[path.suffix].findall(path.read_text(encoding="utf-8"))
    }
    assert len({name for name, _ in used}) > 100
    assert sorted(use for use in used if use[0] not in known) == []
