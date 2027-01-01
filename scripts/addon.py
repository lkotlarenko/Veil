# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""For people who write addons: start one, check it, and pack it for others.

    python scripts/addon.py new my-addon "My addon" --author "Your name"
    python scripts/addon.py try my-addon
    python scripts/addon.py test my-addon
    python scripts/addon.py pack my-addon

``try`` opens the addon in a private Veil, and ``test`` asks its program the questions in ``.tests/questions.json``. Both
begin with ``check``, which looks for mistakes. ``pack`` writes the package and ``addons.json`` into the folder of the addon. Commit and push both, and its
repository can be installed with Veil. docs/ADDON_SDK.md explains the rest.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]
import addon_trial  # noqa: E402 - needs the path above

from veil.app import ADDONS  # noqa: E402 - needs the path above
from veil.core.capabilities import Manifest  # noqa: E402
from veil.core.community.packages import open_package  # noqa: E402
from veil.core.community.sources import INDEX, INDEX_VERSION, check_stranger  # noqa: E402
from veil.core.community.starter import starter  # noqa: E402
from veil.core.errors import Problem  # noqa: E402
from veil.core.folders import Folders  # noqa: E402
from veil.core.manifest import FILE, check_manifest  # noqa: E402

ENDING = ".veiladdon"
TRIAL = "addon-trial"  # Marks a folder that belongs to a private Veil.
# These stay at home. So does everything that begins with a dot.
LEFT_OUT = {INDEX, "node_modules", "package.json", "package-lock.json", "tsconfig.json"}
MOMENT = (2020, 1, 1, 0, 0, 0)  # The same files always make the same package.
# What the browser or Veil refuses later anyway. An author should learn that before anybody else does.
HINTS = (
    (r"\beval\s*\(|\bnew\s+Function\s*\(", "eval and new Function are blocked"),
    (r"<[a-z][^>`'\n]*\sstyle\s*=", "style=\"…\" in HTML is blocked, use ui/style.css"),
    (r"\b(?:import|from)\s*\(?\s*['\"]https?:", "nothing can be loaded from another website, bring it along"),
    (r"\b(?:localStorage|sessionStorage|indexedDB|document\.cookie)\b", "the browser keeps nothing for an addon, use host.store"),
    (r"(?<![.\w])(?:alert|confirm|prompt)\s*\(", "the usual dialogs of browsers are blocked, use toast, ask or askText"),
    (r"(?<![.\w])fetch\s*\(", "a request needs host.fetch or veil.fetch"),
)  # fmt: skip
USES = {
    "storage": r"\bstore\b", "network": r"\bfetch\b", "study_cards": r"\bcards\b", "database": r"\bdb\b", "library": r"\blibrary\b",
    "services": r"\bservice\b", "badge": r"\bbadge\b", "notifications": r"\b(?:notify|remind|reminders)\b", "dates": r"\bdates\b",
    "search": r"\bsearch\.set\b", "measures": r"\bmeasures\b", "sharing": r"\bsharing\b", "stay_awake": r"\bstayAwake\b",
    "language_models": r"\bmodels\b", "agent_tools": r"\btools\.(?:list|use)\b", "tools": r"\btools\s*:", "folders": r"\bfolders\b",
    "calendar_feeds": r"\bcalendar\b", "other_measures": r"\bstatistics\b", "captions": r"\bcaptionsOf\b", "speech": r"\bspeech\b",
    "read_text": r"\btexts\b", "own_times": r"\bwakeAt\b", "resolve_links": r"\blinks\s*:",
}  # fmt: skip
ICONS = ROOT / "src" / "veil" / "web" / "static" / "kit" / "icons.js"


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


def hints(folder: Path, manifest: Manifest) -> list[str]:
    """Return what will probably not work. This only looks at the text, so it may be wrong and never stops anybody."""
    found, everything = [], ""
    for path in files_of(folder):
        if path.suffix not in {".js", ".mjs"}:
            continue
        # A comment may mention anything.
        text = re.sub(r"/\*.*?\*/|(?<![:\"'`])//[^\n]*", lambda part: "\n" * part[0].count("\n"), path.read_text(encoding="utf-8", errors="replace"), flags=re.DOTALL)  # fmt: skip
        everything += text
        for pattern, advice in HINTS:
            if match := re.search(pattern, text):
                line = text.count("\n", 0, match.start()) + 1
                found.append(f"{path.relative_to(folder).as_posix()}, line {line}: {advice}.")
    known = set(re.findall(r'^  "([a-z0-9-]+)":', ICONS.read_text(encoding="utf-8"), re.MULTILINE))
    named = {manifest.icon, *re.findall(r"\bicon(?::\s*|\()['\"]([a-z0-9-]+)['\"]", everything)}
    for name in sorted(named - known):
        found.append(
            f"Veil has no icon “{name}”, so it shows a plain one. The names are in src/veil/web/static/kit/icons.js."
        )
    for right, pattern in USES.items():
        asked, used = bool(getattr(manifest.capabilities, right)), bool(re.search(pattern, everything))
        if asked and not used:
            found.append(f"{FILE}: the permission “{right}” does not seem to be used. People trust an addon more without it.")  # fmt: skip
        elif used and not asked and re.search(rf"\b(?:host|veil)\.{pattern[2:]}", everything):
            found.append(f"{FILE}: the permission “{right}” is missing.")
    return found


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
    manifest = {  # With the first version of the rules, it also works in older versions of Veil.
        "sdk_version": 1, "id": folder.name.lower(), "name": name, "version": "0.1.0", "author": author,
        "license": license_, "description": "Says what the addon does, in one sentence.", "category": "more",
        "icon": "blocks", "permissions": {}, "entry_frontend": "ui/index.js",
    }  # fmt: skip
    for path, text in starter(check_manifest(manifest)).items():
        file = folder / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text, encoding="utf-8")
    check(folder)


def _kept(folder: Path | None) -> Path | None:
    """The private Veil must never use the data of the one at home."""
    if folder is None:
        return None
    folder = folder.resolve()
    if folder == Folders.for_user().data.resolve():
        raise Problem("This is the folder of your own Veil. Choose another one.")
    if (folder / "veil.db").is_file() and not (folder / TRIAL).is_file():
        raise Problem("There is already a Veil in this folder. Choose an empty one.")
    folder.mkdir(parents=True, exist_ok=True)
    (folder / TRIAL).touch()
    return folder


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Start, check and pack addons for Veil.")
    commands = parser.add_subparsers(dest="command", required=True)
    start = commands.add_parser("new", help="make the folder of a new addon, named like its id")
    start.add_argument("folder", type=Path)
    start.add_argument("name")
    start.add_argument("--author", required=True)
    start.add_argument("--license", default="AGPL-3.0-or-later", help="its SPDX name")
    for name, text in (
        ("check", "look for mistakes"), ("pack", f"write the package and {INDEX}"),
        ("test", "ask its program the questions in .tests/questions.json"), ("try", "open it in a private Veil"),
    ):  # fmt: skip
        command = commands.add_parser(name, help=text)
        command.add_argument("folder", type=Path)
        if name in {"test", "try"}:
            command.add_argument("--keep", type=Path, metavar="FOLDER", help="keep the data of the private Veil there, such as its password and Deno")  # fmt: skip
        if name == "try":
            command.add_argument("--port", type=int, default=0)
            command.add_argument("--no-browser", action="store_true", help="only print the address")
    given = parser.parse_args(arguments)
    folder = given.folder.resolve()
    try:
        if given.command == "new":
            new(folder, given.name, given.author, given.license)
            print(f"{folder.name} is ready. Edit ui/index.js, and look at it with: python scripts/addon.py try {given.folder}")  # fmt: skip
            return 0
        manifest = check(folder)
        for hint in hints(folder, manifest):
            print(f"Look at this: {hint}")
        if given.command == "check":
            print(f"{manifest.name} is fine.")
        elif given.command == "try":
            addon_trial.show(
                write_package, folder, _kept(given.keep), given.port, browser=not given.no_browser
            )
        elif given.command == "test":
            with tempfile.TemporaryDirectory() as place:
                package = Path(place) / f"test{ENDING}"
                write_package(folder, package)
                return 1 if addon_trial.test(package, folder, _kept(given.keep)) else 0
        else:
            print(f"Wrote {pack(folder).name} and {INDEX}.")
    except (Problem, OSError) as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
