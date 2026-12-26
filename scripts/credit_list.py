# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Write the list of libraries for the page "Credits & About" out of THIRD_PARTY_NOTICES.md.

    python scripts/credit_list.py
    python scripts/credit_list.py --test

With ``--test``, it only says whether that is necessary. People are in ``credits.json`` next to the list, which is written by hand.
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NOTICES = ROOT / "THIRD_PARTY_NOTICES.md"
TARGET = ROOT / "src" / "veil" / "web" / "static" / "shell" / "licences.js"
# The headings that matter, and what the page calls them.
GROUPS = {"Included in Veil": "included", "Added to the installers": "installers",
          "Programs that Veil fetches on request": "fetched", "Runtime packages": "packages"}  # fmt: skip
_LINK = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")
_CODE = re.compile(r"```text\n(.*?)```", re.DOTALL)
_LICENCE = re.compile(r"(?m)^Licence: (.+)$")
_USE = re.compile(r"(?m)^Used for: (.+)$")
_HEAD = """/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What Veil is made with. scripts/credit_list.py writes this file out of THIRD_PARTY_NOTICES.md, so nobody edits it.

import { t } from '../kit/i18n.js';

/** ``full`` is the text of the licence, if the part is a piece of the source code. */
/** @typedef {{ group: string, name: string, licence: string, link: string, text: string, full?: string }} Library */

/** @type {Library[]} */
export const LIBRARIES = [
"""


def _plain(text: str) -> str:
    return " ".join(_LINK.sub(r"\1", text).replace("`", "").replace("**", "").split())


def _address(text: str) -> str:
    return next((address for _, address in _LINK.findall(text) if address.startswith("https://")), "")


def _table(group: str, text: str) -> list[dict[str, str]]:
    """The first column is the name, the second one the licence, and the last one says what it is for. Its first sentence is enough."""
    rows = [[cell.strip() for cell in line.strip("|").split("|")] for line in text.splitlines() if line.startswith("|")]  # fmt: skip
    return [
        {"group": group, "name": _plain(row[0]), "licence": _plain(row[1]), "link": _address(" ".join([row[0], *reversed(row[2:])])), "text": _plain(row[-1]).split(". ")[0]}
        for row in rows[2:]
    ]  # fmt: skip


def _part(name: str, text: str) -> dict[str, str]:
    licence, use = _LICENCE.search(text), _USE.search(text)
    if licence is None or use is None:
        raise ValueError(f"The lines Licence: and Used for: are missing for {name}.")
    found = {"group": "included", "name": name, "licence": licence[1], "link": _address(text), "text": use[1]}
    full = "\n\n".join(block.strip() for block in _CODE.findall(text))
    return found | ({"full": full} if full else {})


def read(text: str) -> list[dict[str, str]]:
    found: list[dict[str, str]] = []
    group = ""
    for section in re.split(r"(?m)^(?=#{2,3} )", text)[1:]:
        heading, _, body = section.partition("\n")
        title = heading.lstrip("# ").strip()
        if heading.startswith("## ") or title in GROUPS:
            group = GROUPS.get(title, "")
            if group and group != "included":
                found += _table(group, body)
        elif group:
            found.append(_part(title, body))
    if {item["group"] for item in found} != set(GROUPS.values()):
        raise ValueError("A part of THIRD_PARTY_NOTICES.md is missing.")
    return found


def _quoted(text: str) -> str:
    return "'" + text.replace("\\", "\\\\").replace("'", "\\'").replace("\n", "\\n") + "'"


def written() -> str:
    lines = (
        ", ".join(f"{key}: " + (f"t({_quoted(value)})" if key == "text" else _quoted(value)) for key, value in item.items())
        for item in read(NOTICES.read_text(encoding="utf-8"))
    )  # fmt: skip
    return _HEAD + "".join(f"  {{ {line} }},\n" for line in lines) + "];\n"


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else "")
    parser.add_argument("--test", action="store_true", help="only say whether the list is up to date")
    text = written()
    if parser.parse_args(arguments).test:
        fresh = TARGET.is_file() and TARGET.read_text(encoding="utf-8") == text
        print("The list is up to date." if fresh else "Run: python scripts/credit_list.py")
        return 0 if fresh else 1
    TARGET.write_text(text, encoding="utf-8", newline="\n")
    print(f"Wrote {TARGET.name}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
