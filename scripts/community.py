# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""For the community list in docs/community: propose an addon, check proposals, and write the list that Veil loads.

    python scripts/community.py add https://github.com/name/repository/raw/main/my-addon-1.0.0.veiladdon
    python scripts/community.py check
    python scripts/community.py build

``add`` loads the package from its public address and writes its entry. ``check`` compares entries with their packages. With
``--before``, it only looks at what is different from an older folder, which is how GitHub checks a proposal. It never runs anything
of a package. ``build`` writes ``addons.json`` out of all entries, and with ``--test`` it only says whether that is necessary.
docs/community/README.md explains the rest.
"""

from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from veil.app import ADDONS  # noqa: E402 - needs the path above
from veil.core.community.catalog import (  # noqa: E402
    check_address,
    check_all,
    check_entry,
    entry_of,
    entry_text,
    list_text,
    read_entries,
)
from veil.core.community.tables import MAX_PACKAGE  # noqa: E402
from veil.core.errors import Problem  # noqa: E402
from veil.core.fetch import fetch_small  # noqa: E402
from veil.security.outbound import OutboundClient  # noqa: E402

FOLDER = ROOT / "docs" / "community"
TAKEN = [text for addon in ADDONS for text in (addon.id, addon.name)]


def fetch(address: str, target: Path) -> None:
    """Load a package like Veil does: only from public addresses, and never more than an addon may have."""
    data = fetch_small(OutboundClient(), address, limit=MAX_PACKAGE, allow=lambda _url: True)
    if data is None:
        raise Problem("There is no package at its address.")
    target.write_bytes(data)


def add(folder: Path, address: str) -> Path:
    with tempfile.TemporaryDirectory() as place:
        file = Path(place) / "package"
        fetch(check_address(address), file)
        entry = entry_of(file, Path(place) / "addon", address, TAKEN)
    target = folder / "addons" / f"{entry['id']}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(entry_text(entry), encoding="utf-8")
    return target


def check(folder: Path, before: Path | None, *, offline: bool) -> int:
    with tempfile.TemporaryDirectory() as place:
        good, wrong = check_all(
            folder / "addons", before and before / "addons", None if offline else fetch, Path(place), TAKEN
        )
    for line in good:
        print(f"Good: {line}")
    for line in wrong:
        print(f"Please change: {line}", file=sys.stderr)
    if not good and not wrong:
        print("No entry is different.")
    return 1 if wrong else 0


def build(folder: Path, *, test: bool) -> int:
    entries = read_entries(folder / "addons")
    for name, entry in entries.items():
        check_entry(name, entry, TAKEN)
    target, text = folder / "addons.json", list_text(entries)
    if target.is_file() and target.read_text(encoding="utf-8") == text:
        print("addons.json is up to date.")
        return 0
    if test:
        print("addons.json is old. Run: python scripts/community.py build", file=sys.stderr)
        return 1
    target.write_text(text, encoding="utf-8")
    print(f"Wrote addons.json with {len(entries)} {'addon' if len(entries) == 1 else 'addons'}.")
    return 0


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Work on the community list of addons.")
    parser.add_argument("--folder", type=Path, default=FOLDER, help="usually docs/community")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("add", help="write the entry of an addon").add_argument("address", help="where its package lies")  # fmt: skip
    look = commands.add_parser("check", help="compare entries with their packages")
    look.add_argument("--before", type=Path, help="an older folder, to look only at what is different")
    look.add_argument("--offline", action="store_true", help="do not load the packages")
    commands.add_parser("build", help="write addons.json").add_argument("--test", action="store_true", help="change nothing")  # fmt: skip
    given = parser.parse_args(arguments)
    try:
        if given.command == "add":
            print(f"Wrote {add(given.folder, given.address).name}. Now propose it on GitHub.")
            return 0
        if given.command == "check":
            return check(given.folder, given.before, offline=given.offline)
        return build(given.folder, test=given.test)
    except (Problem, OSError) as exc:
        print(exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
