# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""For people who make an addon inside Veil: checks it, packs it, and lets them try it before anybody installs it.

A draft is a real addon by somebody else: the same package, the same frame, the same process without permissions, the same
limits. It only has an id that no installed addon can have, so it never reaches the data of one. Nothing else in Veil
knows it, and what it saves is deleted when somebody ends it, and at the latest when Veil starts again.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import secrets
import shutil
import threading
from collections.abc import Callable, Collection, Iterable, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

from veil.core.capabilities import Manifest
from veil.core.community.hints import Hint, hints
from veil.core.community.packages import Package, open_package
from veil.core.community.sources import check_stranger
from veil.core.community.tables import MAX_PACKAGE, MAX_UNPACKED
from veil.core.errors import Problem
from veil.core.i18n import languages, t
from veil.core.manifest import FILE, MAX_MANIFEST, parse_manifest
from veil.core.permissions import describe
from veil.security.files import private_folder

if TYPE_CHECKING:
    from collections.abc import Iterator

    from veil.core.community.guests import Guests

DRAFT = "-try"  # Addons by others begin with a letter, so none can have this id.
MAX_FILES = 300
Files = Mapping[str, str | bytes]


@dataclass(frozen=True)
class House:
    """What a workshop needs to know about the Veil around it."""

    allowed: Callable[[], bool]  # Whether the owner allows addons by other people at all.
    taken: Callable[[], Iterable[str]]
    facts: Callable[[Manifest], dict[str, Any]]


class Workshop:
    """For one person. All methods may be called by any thread."""

    def __init__(self, house: House, guests: Guests, folder: Path) -> None:
        self._house = house
        self._guests = guests
        self._folder = folder  # Only for the time of a question, and for the files of the draft.
        self._lock = threading.Lock()

    @property
    def allowed(self) -> bool:
        return self._house.allowed()

    @staticmethod
    def pack(files: Files) -> bytes:
        """The package. The same files always make the same one. Names that begin with a dot stay at home."""
        from veil.core.community.starter import pack

        kept = {name: text for name, text in sorted(files.items()) if not name.startswith(".")}
        if len(kept) > MAX_FILES:
            raise Problem(t("An addon can have up to {most} files.", most=MAX_FILES))
        if sum(len(text) for text in kept.values()) > MAX_UNPACKED:
            raise Problem("This addon is too large.", status=413)
        return pack(kept)

    @contextmanager
    def _opened(self, data: bytes) -> Iterator[tuple[Path, Package]]:
        """Open a package in a place that is gone afterwards."""
        if len(data) > MAX_PACKAGE:
            raise Problem("This addon is too large.", status=413)
        place = private_folder(self._folder) / secrets.token_hex(8)
        place.mkdir(mode=0o700)
        try:
            file = place / "package"
            file.write_bytes(data)
            yield file, open_package(file, place / "addon")
        finally:
            shutil.rmtree(place, ignore_errors=True)

    def check(
        self, files: Files, icons: Iterable[str], written: Collection[str] = (), used: Collection[str] = ()
    ) -> dict[str, Any]:
        """Say what is wrong, what could be better, and what people read before they install it.

        A tool wrote the files in ``written``, so nobody needs advice about them, and it knows that the permissions in ``used`` are used.
        """
        wrong, better, facts = [], [], None
        wrong += _unreadable(files)
        if not wrong:
            data = b""
            try:
                data = self.pack(files)
                with self._opened(data) as (_, package):
                    facts = self._facts(package, data)
                    check_stranger(package.manifest, self._house.taken())
                    self._try_steps(package)
                    better += hints(
                        {name: text for name, text in _texts(files).items() if name not in written},
                        package.manifest,
                        set(icons),
                        used,
                    )
            except Problem as exc:
                wrong.append(Hint(str(exc), FILE if facts is None else ""))
        return {
            "wrong": [vars(hint) for hint in wrong],
            "better": [vars(hint) for hint in better],
            "addon": facts,
        }

    def _facts(self, package: Package, data: bytes) -> dict[str, Any]:
        return {
            **self._house.facts(package.manifest), "sha256": hashlib.sha256(data).hexdigest(), "size": len(data),
            "state": "new", "repository": "", "address": "", "listed": False, "before": "", "trust": trust_of(package.manifest),
        }  # fmt: skip

    def _try_steps(self, package: Package) -> None:
        from veil.core.community.guest import read_steps

        if steps := read_steps(package):
            self._guests.places.databases.check(f"{DRAFT}-check", steps, package.folder.parent)

    def entry(self, files: Files, address: object) -> dict[str, str]:
        """The file with which somebody proposes the addon for the community list."""
        from veil.core.community.catalog import entry_of, entry_text

        with self._opened(self.pack(files)) as (file, _):
            entry = entry_of(file, file.parent / "again", address, self._house.taken())
        return {"name": f"{entry['id']}.json", "text": entry_text(entry), "title": f"{entry['name']} {entry['version']}"}  # fmt: skip

    # --- Trying it ---

    def begin(self, files: Files, agreed: str) -> dict[str, Any]:
        """Start the draft and return how a page can open it. ``agreed`` is the ``trust`` that somebody has read and confirmed.

        What an earlier draft of the same addon saved stays, as long as its tables only got new steps.
        """
        from veil.core.community.guest import PREFIX, read_steps

        if not self.allowed:
            raise Problem("The owner of this Veil has to allow addons by other people first, in the settings under Addons.", status=403, code="not_allowed")  # fmt: skip
        data = self.pack(files)
        with self._lock, self._opened(data) as (_, package):
            check_stranger(package.manifest, self._house.taken())
            if needs_trust(package.manifest) and agreed != trust_of(package.manifest):
                raise Problem("Look at what the addon may do first.", status=409, code="ask")
            addon_id, steps = PREFIX + DRAFT, read_steps(package)
            home = private_folder(self._folder) / "draft"
            known = self._guests.draft_of(addon_id)
            self._guests.end_draft(addon_id)
            mark = json.dumps([package.manifest.id, [hashlib.sha256(step.encode()).hexdigest() for step in steps]])  # fmt: skip
            if known and not _continues(known, mark):
                self._guests.forget(addon_id)
            if steps:
                self._guests.places.databases.check(addon_id, steps, package.folder.parent)
            shutil.rmtree(home, ignore_errors=True)
            shutil.move(package.folder, home)
            manifest = replace(package.manifest, id=DRAFT)
            self._guests.try_out(addon_id, replace(package, folder=home, manifest=manifest), mark)
            return self._guests.describe_draft(addon_id)

    def end(self) -> None:
        """Nobody tries the draft any more. Everything that it saved is deleted."""
        from veil.core.community.guest import PREFIX

        with self._lock:
            self._guests.end_draft(PREFIX + DRAFT)
            self._guests.forget(PREFIX + DRAFT)
            shutil.rmtree(self._folder / "draft", ignore_errors=True)


def _continues(before: str, now: str) -> bool:
    """Whether tables that were made by the old steps can go on with the new ones."""
    try:
        (old, steps), (new, more) = json.loads(before), json.loads(now)
        return bool(old == new and more[: len(steps)] == steps)
    except (ValueError, TypeError):
        return False


def needs_trust(manifest: Manifest) -> bool:
    """Whether a draft could do anything outside of itself. It may have come from somebody else, as a file."""
    return any(want["permission"] not in {"storage", "database", "library"} for want in describe(manifest))


def trust_of(manifest: Manifest) -> str:
    """Stands for everything that somebody read about the permissions. It changes with each of them."""
    wants = sorted((want["permission"], want["title"], want["text"]) for want in describe(manifest))
    return hashlib.sha256(json.dumps([manifest.id, bool(manifest.entry_backend), wants]).encode()).hexdigest()


def _texts(files: Files) -> dict[str, str]:
    return {name: text for name, text in files.items() if isinstance(text, str)}


def _unreadable(files: Files) -> list[Hint]:
    """Mistakes in files that are lists, with the line. The rest of Veil only says that they cannot be read."""
    found = []
    if FILE not in files:
        return [Hint(t("The description is missing."), FILE)]
    for name, text in _texts(files).items():
        if not name.endswith(".json") or name.startswith("."):
            continue
        try:
            json.loads(text)
        except json.JSONDecodeError as exc:
            found.append(
                Hint(
                    t("Something is wrong here, such as a missing comma or quotation mark."), name, exc.lineno
                )
            )
        except RecursionError:
            found.append(Hint(t("This has too many brackets in each other."), name))
    if not found:
        content = files[FILE]
        raw = content.encode() if isinstance(content, str) else content
        try:
            if len(raw) > MAX_MANIFEST:
                raise Problem("The description of this addon is too large.")
            parse_manifest(raw)
        except Problem as exc:
            found.append(Hint(str(exc), FILE, _line_of(str(exc), raw.decode("utf-8", "replace"))))
    return found


def _line_of(problem: str, text: str) -> int:
    """The line with the field that a problem is about, if it names one."""
    for number, line in enumerate(text.splitlines(), 1):
        name = line.strip().partition(":")[0].strip('" ')
        if name and name != "{" and (f"“{name}”" in problem or f"{name}:" in problem):
            return number
    return 0


def read_files(data: object) -> dict[str, str | bytes]:
    """Read the files that a page sends: texts, and others as ``{"base64": …}``."""
    if not isinstance(data, dict) or not 0 < len(data) <= MAX_FILES + 50:
        raise Problem("Veil could not read this request.")
    found: dict[str, str | bytes] = {}
    for name, content in data.items():
        if isinstance(content, str):
            found[name] = content
            continue
        try:
            found[name] = base64.b64decode(content["base64"], validate=True)
        except (binascii.Error, ValueError, TypeError, KeyError) as exc:
            raise Problem("Veil could not read this request.") from exc
    return found


def known_languages() -> list[str]:
    return [language for language in languages() if language != "en"]
