# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""For people who write addons: start one, check it, and pack it for others.

    python scripts/addon.py new my-addon "My addon" --author "Your name"
    python scripts/addon.py check my-addon
    python scripts/addon.py pack my-addon

``pack`` writes the package and ``addons.json`` into the folder of the addon. Commit and push both, and its
repository can be installed with Veil. docs/ADDON_SDK.md explains the rest.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from veil.app import ADDONS  # noqa: E402 - needs the path above
from veil.core.community.packages import open_package  # noqa: E402
from veil.core.community.sources import INDEX, INDEX_VERSION, check_stranger  # noqa: E402
from veil.core.errors import Problem  # noqa: E402
from veil.core.manifest import FILE, SDK_VERSION, Manifest, check_manifest  # noqa: E402

ENDING = ".veiladdon"
# These stay at home. So does everything that begins with a dot.
LEFT_OUT = {INDEX, "node_modules", "package.json", "package-lock.json", "tsconfig.json"}
MOMENT = (2020, 1, 1, 0, 0, 0)  # The same files always make the same package.
PAGE = """// The page of the addon. ``host`` is its only connection to Veil.

export default function start(host) {
  const { h, fill, button, toast } = host;
  return {
    show() {
      fill(host.root, h('div', { class: 'stack fill' },
        h('h1', { tabIndex: -1 }, host.addon.name),
        h('p', { class: 'soft' }, host.addon.description),
        h('div', {}, button({ label: 'Say hello', kind: 'primary', first: true, onClick: () => toast('Hello!') }))));
    },
  };
}
"""


def files_of(folder: Path) -> list[Path]:
    """Return what belongs into the package, in a stable order."""
    found = []
    for path in sorted(folder.rglob("*")):
        parts = path.relative_to(folder).parts
        if path.is_file() and parts[0] not in LEFT_OUT and path.suffix != ENDING and not any(part.startswith(".") for part in parts):  # fmt: skip
            if path.is_symlink():
                raise Problem(f"{path.name} is a link. Use the file itself.")
            found.append(path)
    return found


def write_package(folder: Path, target: Path) -> Manifest:
    """Pack the folder, and open the package exactly like Veil does before it installs one."""
    if not (folder / FILE).is_file():
        raise Problem(f"There is no {FILE} in {folder.name}.")
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in files_of(folder):
            entry = zipfile.ZipInfo(path.relative_to(folder).as_posix(), MOMENT)
            entry.compress_type, entry.external_attr = zipfile.ZIP_DEFLATED, 0o644 << 16
            archive.writestr(entry, path.read_bytes())
    with tempfile.TemporaryDirectory() as place:
        manifest = open_package(target, Path(place) / "addon").manifest
    check_stranger(manifest, [text for addon in ADDONS for text in (addon.id, addon.name)])
    return manifest


def check(folder: Path) -> Manifest:
    with tempfile.TemporaryDirectory() as place:
        return write_package(folder, Path(place) / f"check{ENDING}")


def pack(folder: Path) -> Path:
    manifest = check(folder)
    target = folder / f"{manifest.id}-{manifest.version}{ENDING}"
    write_package(folder, target)
    data = target.read_bytes()
    entry = {**manifest.data, "package": target.name, "sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}  # fmt: skip
    index = {"veil_addons": INDEX_VERSION, "name": manifest.name, "addons": [entry]}
    (folder / INDEX).write_text(json.dumps(index, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return target


def new(folder: Path, name: str, author: str, license_: str) -> None:
    if folder.exists():
        raise Problem(f"{folder.name} exists already.")
    manifest = {
        "sdk_version": SDK_VERSION, "id": folder.name.lower(), "name": name, "version": "0.1.0", "author": author,
        "license": license_, "description": "Says what the addon does, in one sentence.", "category": "more",
        "icon": "blocks", "permissions": {}, "entry_frontend": "ui/index.js",
    }  # fmt: skip
    check_manifest(manifest)
    (folder / "ui").mkdir(parents=True)
    (folder / FILE).write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (folder / "ui" / "index.js").write_text(PAGE, encoding="utf-8")
    check(folder)


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Start, check and pack addons for Veil.")
    commands = parser.add_subparsers(dest="command", required=True)
    start = commands.add_parser("new", help="make the folder of a new addon, named like its id")
    start.add_argument("folder", type=Path)
    start.add_argument("name")
    start.add_argument("--author", required=True)
    start.add_argument("--license", default="AGPL-3.0-or-later", help="its SPDX name")
    for name, text in (("check", "look for mistakes"), ("pack", f"write the package and {INDEX}")):
        commands.add_parser(name, help=text).add_argument("folder", type=Path)
    given = parser.parse_args(arguments)
    folder = given.folder.resolve()
    try:
        if given.command == "new":
            new(folder, given.name, given.author, given.license)
            print(f"{folder.name} is ready. Edit ui/index.js, then run: python scripts/addon.py pack {given.folder}")  # fmt: skip
        elif given.command == "check":
            print(f"{check(folder).name} is fine.")
        else:
            print(f"Wrote {pack(folder).name} and {INDEX}.")
    except (Problem, OSError) as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
