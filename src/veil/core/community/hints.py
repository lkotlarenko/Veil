# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Looks through the files of an addon for what will probably not work.

This only reads the text, so it may be wrong, and it never stops anybody. An author learns here what the browser or Veil
would refuse later anyway.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Mapping
from dataclasses import dataclass

from veil.core.capabilities import Manifest
from veil.core.i18n import N, t
from veil.core.manifest import FILE

_ADVICE = (
    (r"\beval\s*\(|\bnew\s+Function\s*\(", N("eval and new Function are blocked")),
    (r"<[a-z][^>`'\n]*\sstyle\s*=", N("style=\"…\" in HTML is blocked, use ui/style.css")),
    (r"\b(?:import|from)\s*\(?\s*['\"]https?:", N("nothing can be loaded from another website, bring it along")),
    (r"\b(?:localStorage|sessionStorage|indexedDB|document\.cookie)\b", N("the browser keeps nothing for an addon, use host.store")),
    (r"(?<![.\w])(?:alert|confirm|prompt)\s*\(", N("the usual dialogs of browsers are blocked, use toast, ask or askText")),
    (r"(?<![.\w])fetch\s*\(", N("a request needs host.fetch or veil.fetch")),
)  # fmt: skip
USES = {
    "storage": r"\bstore\b", "network": r"\bfetch\b", "study_cards": r"\bcards\b", "database": r"\bdb\b", "library": r"\blibrary\b",
    "services": r"\bservice\b", "badge": r"\bbadge\b", "notifications": r"\b(?:notify|remind|reminders)\b", "dates": r"\bdates\b",
    "search": r"\bsearch\.set\b", "measures": r"\bmeasures\b", "sharing": r"\bsharing\b", "stay_awake": r"\bstayAwake\b",
    "language_models": r"\bmodels\b", "agent_tools": r"\btools\.(?:list|use)\b", "tools": r"\btools\s*:", "folders": r"\bfolders\b",
    "calendar_feeds": r"\bcalendar\b", "other_measures": r"\bstatistics\b", "captions": r"\bcaptionsOf\b", "speech": r"\bspeech\b",
    "read_text": r"\btexts\b", "voice_input": r"\b(?:listen|speakButton)\b", "own_times": r"\bwakeAt\b", "resolve_links": r"\blinks\s*:",
}  # fmt: skip
_COMMENT = re.compile(r"/\*.*?\*/|(?<![:\"'`])//[^\n]*", re.DOTALL)


@dataclass(frozen=True)
class Hint:
    text: str
    file: str = ""
    line: int = 0


def hints(
    files: Mapping[str, str], manifest: Manifest, icons: Collection[str], used_rights: Collection[str] = ()
) -> list[Hint]:
    """``files`` are the texts of the addon by their paths, ``icons`` the names that Veil knows, and ``used_rights`` what is used for sure."""
    found, everything = [], ""
    for name, text in files.items():
        if not name.endswith((".js", ".mjs")):
            continue
        # A comment may mention anything.
        code = _COMMENT.sub(lambda part: "\n" * part[0].count("\n"), text)
        everything += code
        for pattern, advice in _ADVICE:
            if match := re.search(pattern, code):
                found.append(Hint(t(advice), name, code.count("\n", 0, match.start()) + 1))
    named = {manifest.icon, *re.findall(r"\bicon(?::\s*|\()['\"]([a-z0-9-]+)['\"]", everything)}
    found += [
        Hint(t("Veil has no icon “{name}”, so it shows a plain one.", name=name))
        for name in sorted(named - set(icons))
    ]
    for right, pattern in USES.items():
        asked, used = bool(getattr(manifest.capabilities, right)), bool(re.search(pattern, everything))
        if asked and not used and right not in used_rights:
            found.append(Hint(t("the permission “{right}” does not seem to be used. People trust an addon more without it.", right=right), FILE))  # fmt: skip
        elif used and not asked and re.search(rf"\b(?:host|veil)\.{pattern[2:]}", everything):
            found.append(Hint(t("the permission “{right}” is missing.", right=right), FILE))
    return found
