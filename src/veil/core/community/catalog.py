# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""How an addon gets into the community list, see docs/community/README.md.

The list lives in the repository of Veil. Each addon has one file there, an *entry*. It is the description of the addon
together with the address, the size and the SHA-256 of its package. The studio in Veil writes such a file, and a check on GitHub
compares it with the real package. Nothing of a package ever runs for that.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from veil.core.capabilities import Manifest
from veil.core.community.packages import Package, open_package
from veil.core.community.sources import INDEX_VERSION, MAX_ADDRESS, check_stranger, read_offer
from veil.core.errors import Problem
from veil.core.i18n import t
from veil.core.manifest import version_number
from veil.security.outbound import OutboundError, page_address

NAME = "Community addons for Veil"
ENDING = ".veiladdon"
# Licences that let everybody read, change and pass on the source. All names come from the list of SPDX.
LICENCES = frozenset({
    "0BSD", "AGPL-3.0-only", "AGPL-3.0-or-later", "Apache-2.0", "Artistic-2.0", "BlueOak-1.0.0", "BSD-2-Clause", "BSD-3-Clause", "BSL-1.0",
    "CC0-1.0", "EPL-2.0", "EUPL-1.2", "GPL-2.0-only", "GPL-2.0-or-later", "GPL-3.0-only", "GPL-3.0-or-later", "ISC", "LGPL-2.1-only",
    "LGPL-2.1-or-later", "LGPL-3.0-only", "LGPL-3.0-or-later", "MIT", "MIT-0", "MPL-2.0", "Unlicense", "Zlib",
})  # fmt: skip
_LONGEST_LINE = 20_000  # Nobody can read a program in one endless line.
_CODE = (".js", ".mjs")
_HIDDEN = re.compile("[\u202a-\u202e\u2066-\u2069]")  # Signs that show a text in another order than it runs.


def is_open(licence: str) -> bool:
    """Whether a licence, or a simple combination such as ``MIT OR Apache-2.0``, is a free one."""
    return all(name in LICENCES for name in re.split(r" (?:OR|AND) ", licence))


def check_address(address: object) -> str:
    """An address from which everybody can load the package later."""
    try:
        if not isinstance(address, str) or len(address) > MAX_ADDRESS or address != address.strip():
            raise ValueError
        parts = urlsplit(address)
        host = page_address(address).host
        if host.rpartition(".")[2].isdecimal() or ":" in host:  # The number of a computer is no public place.
            raise ValueError
        if parts.scheme != "https" or parts.port not in {None, 443} or parts.query or parts.fragment or not parts.path.endswith(ENDING):  # fmt: skip
            raise ValueError
    except (OutboundError, ValueError) as exc:
        raise Problem(t("Enter the public address of the package. It begins with https:// and ends with {ending}", ending=ENDING)) from exc  # fmt: skip
    return address


def check_openness(manifest: Manifest) -> None:
    """Only addons whose source everybody can read are welcome."""
    if not is_open(manifest.license):
        raise Problem(t("“{licence}” is not in the list of open licences. Use a name such as MIT or AGPL-3.0-or-later.", licence=manifest.license[:60]))  # fmt: skip
    if urlsplit(manifest.homepage).scheme != "https":
        raise Problem("Write the address of the source code into “homepage” of the description. It begins with https://")  # fmt: skip


def check_code(package: Package) -> None:
    """Refuse what people could not read. This finds no clever attacker, and is no promise."""
    for name in package.files:
        if name.endswith((ENDING, ".zip", ".exe", ".dll", ".so", ".dylib", ".wasm")):
            raise Problem(t("“{name}” cannot be read by people. Leave it out.", name=name))
        if not name.endswith(_CODE):
            continue
        text = (package.read(name) or b"").decode("utf-8", "replace")
        if _HIDDEN.search(text):
            raise Problem(t("“{name}” has hidden signs that change the order of its text. Remove them.", name=name))  # fmt: skip
        if any(len(line) > _LONGEST_LINE for line in text.splitlines()):
            raise Problem(t("“{name}” has lines that are too long to read. Use the source, and no packed version of it.", name=name))  # fmt: skip


def entry_of(file: Path, folder: Path, address: object, taken: Iterable[str]) -> dict[str, Any]:
    """Read a package and return its entry. ``folder`` is a new place for its files."""
    address = check_address(address)
    package = open_package(file, folder)
    manifest = package.manifest
    check_stranger(manifest, taken)
    check_openness(manifest)
    check_code(package)
    data = file.read_bytes()
    return {**manifest.data, "package": address, "sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}  # fmt: skip


def check_entry(name: str, entry: object, taken: Iterable[str]) -> Manifest:
    """Check everything about an entry that does not need its package. ``name`` is that of its file."""
    offer = read_offer(entry, "https://example.org/", taken)
    if name != f"{offer.manifest.id}.json":
        raise Problem(f"The file has to be named {offer.manifest.id}.json.")
    if isinstance(entry, dict):
        check_address(entry.get("package"))
    check_openness(offer.manifest)
    return offer.manifest


def _place(entry: Mapping[str, Any]) -> tuple[str, str]:
    """Who publishes a package: the server, and the account on it."""
    parts = urlsplit(str(entry["package"]))
    return parts.netloc.lower(), parts.path.split("/")[1].lower()


def check_change(old: Mapping[str, Any], new: Mapping[str, Any]) -> None:
    """Nobody may take over the addon of somebody else, and a package never changes without a new version."""
    if _place(old) != _place(new):
        raise Problem("The package comes from another place than before. Only the author of an addon can change it. A maintainer has to look at this.")  # fmt: skip
    if version_number(new["version"]) <= version_number(old["version"]):
        raise Problem(f"Raise the version. The list already has {old['version']}.")


def read_entries(folder: Path) -> dict[str, Any]:
    """All entries by the names of their files. What cannot be read is None."""
    found: dict[str, Any] = {}
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else ():
        try:
            found[path.name] = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, RecursionError):
            found[path.name] = None
    return found


def entry_text(entry: Mapping[str, Any]) -> str:
    return json.dumps(entry, indent=2, ensure_ascii=False) + "\n"


def list_text(entries: Mapping[str, Any]) -> str:
    """The list that Veil loads, made of all entries."""
    return entry_text({"veil_addons": INDEX_VERSION, "name": NAME, "addons": [entries[name] for name in sorted(entries)]})  # fmt: skip


def check_all(folder: Path, before: Path | None, fetch: Callable[[str, Path], None] | None, place: Path,
              taken: Iterable[str]) -> tuple[list[str], list[str]]:  # fmt: skip
    """Check a proposal. Return what is good, and what is wrong.

    ``before`` is the folder as it was. Without it, everything counts as new. ``fetch`` loads a package into a file.
    """
    taken = list(taken)
    good: list[str] = []
    wrong: list[str] = []
    entries, known = read_entries(folder), read_entries(before) if before else {}
    wrong += [f"{path.name}: only files that end with .json belong here." for path in sorted(folder.iterdir()) if path.suffix != ".json"]  # fmt: skip
    wrong += [f"{name}: this entry was removed. A maintainer has to look at this." for name in known if name not in entries]  # fmt: skip
    for number, (name, entry) in enumerate(entries.items()):
        if name in known and known[name] == entry and entry is not None:
            continue
        try:
            manifest = check_entry(name, entry, taken)
            if old := known.get(name):
                check_change(old, entry)
            if fetch:
                file = place / f"{number}{ENDING}"
                fetch(entry["package"], file)
                if entry_of(file, place / str(number), entry["package"], taken) != entry:
                    raise Problem("The package is not what the entry says about it. Make the entry again with the final package.")  # fmt: skip
            good.append(
                f"{name}: {manifest.name} {manifest.version} by {manifest.author}, {manifest.license}"
            )
        except Problem as exc:
            wrong.append(f"{name}: {exc}")
    return good, wrong
