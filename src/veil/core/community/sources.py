# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Lists of addons on the internet. Veil only opens one when the owner asks for it.

There are the repositories whose addresses somebody typed in, and the community list in the repository of Veil. The owner has to
switch that one on. Whether an addon comes from it is decided by its address alone, and never by what a list says about itself.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urljoin, urlsplit

from veil.core.capabilities import Manifest
from veil.core.community.tables import MAX_PACKAGE
from veil.core.errors import Problem
from veil.core.fetch import fetch_small
from veil.core.i18n import N, t
from veil.core.manifest import FILE, ManifestError, check_manifest, parse_json
from veil.security.outbound import OutboundClient, OutboundError, page_address

INDEX = "addons.json"
INDEX_VERSION = 1
MAX_INDEX = 1024**2
MAX_OFFERS = 200
# Everybody can propose something for this list, see docs/community/README.md.
CATALOG = "https://raw.githubusercontent.com/lkotlarenko/Veil/HEAD/docs/community/addons.json"
MAX_CATALOG = 4 * 1024**2
MAX_LISTED = 1000
MAX_ADDRESS = 500
MAX_ID = 28  # Veil puts two characters before it.
NOTHING_THERE = N("There are no addons for Veil at this address. Check it, or ask the author.")
WRONG_ADDRESS = "Enter the address of a repository. It begins with https://"
_GITHUB = re.compile(r"/([A-Za-z0-9-]{1,39})/([A-Za-z0-9._-]{1,100}?)(?:\.git)?(?:/tree/([A-Za-z0-9._-]{1,100})((?:/[A-Za-z0-9._-]{1,100}){0,8}))?/?")  # fmt: skip
_SHA256 = re.compile(r"[0-9a-f]{64}")
# Signs that look like others in most fonts.
_ALIKE = str.maketrans({"0": "o", "1": "l", "i": "l", "5": "s", "8": "b"})


@dataclass(frozen=True)
class Offer:
    """One addon in a list. ``package`` is the address of a file that must have this size and this SHA-256."""

    manifest: Manifest
    package: str
    sha256: str
    size: int


@dataclass(frozen=True)
class Index:
    url: str
    name: str
    offers: list[Offer] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)


def candidates(address: str) -> list[str]:
    """Return where the list can be. People usually only know the address of the repository."""
    address = address.strip()
    address = address if "://" in address else f"https://{address}"
    try:
        parts, host = urlsplit(address), page_address(address).host
    except (OutboundError, ValueError) as exc:
        raise Problem(WRONG_ADDRESS) from exc
    if parts.scheme != "https" or len(address) > MAX_ADDRESS or parts.port not in {None, 443}:
        raise Problem(WRONG_ADDRESS)
    if host in {"github.com", "www.github.com"}:
        found = _GITHUB.fullmatch(parts.path)
        if not found or ".." in parts.path:
            raise Problem("Enter the address of the main page of a repository, such as https://github.com/name/repository")  # fmt: skip
        owner, name, branch, folder = found.groups()
        base = f"https://raw.githubusercontent.com/{owner}/{name}/{branch or 'HEAD'}{folder or ''}/"
    elif parts.path.endswith(".json"):
        return [parts._replace(fragment="").geturl()]
    else:
        base = parts._replace(path=f"{parts.path.rstrip('/')}/", query="", fragment="").geturl()
    return [f"{base}{INDEX}", f"{base}{FILE}"]


def _simple(name: str) -> str:
    """Bring a name into a form in which similar ones are the same."""
    letters = unicodedata.normalize("NFKD", name).casefold()
    return "".join(letter for letter in letters if letter.isalnum()).translate(_ALIKE)


def check_stranger(manifest: Manifest, taken: Iterable[str]) -> None:
    """Refuse an addon that looks like a part of Veil. ``taken`` are the names and ids of those."""
    known = {_simple(name) for name in (*taken, "Veil", "Veil Official", "Veil Settings", "Settings", "Home")}
    if len(manifest.id) > MAX_ID or manifest.id.startswith("x-"):
        raise ManifestError(t("The id of the addon must have up to {most} characters and must not begin with x-.", most=MAX_ID))  # fmt: skip
    if used := next((name for name in (manifest.name, manifest.id) if _simple(name) in known), ""):
        raise ManifestError(t("This addon calls itself “{used}”, like a part of Veil. Veil does not install it.", used=used))  # fmt: skip
    alphabets = {unicodedata.name(letter, "").split(" ")[0] for letter in manifest.name if letter.isalpha()}
    if "LATIN" in alphabets and alphabets & {"CYRILLIC", "GREEK", "ARMENIAN", "CHEROKEE", "COPTIC"}:
        raise ManifestError("The name of this addon mixes letters of different alphabets that look alike. Veil does not install it.")  # fmt: skip


def read_offer(entry: object, url: str, taken: Iterable[str]) -> Offer:
    if not isinstance(entry, dict):
        raise ManifestError("One of the entries is not an addon.")
    manifest = check_manifest({key: value for key, value in entry.items() if key not in {"package", "sha256", "size"}})  # fmt: skip
    check_stranger(manifest, taken)
    package, sha256, size = entry.get("package"), entry.get("sha256"), entry.get("size")
    if not isinstance(package, str) or not package or len(package) > MAX_ADDRESS:
        raise ManifestError(t("“{name}” has no address of its package.", name=manifest.name))
    if not isinstance(sha256, str) or not _SHA256.fullmatch(sha256):
        raise ManifestError(t("“{name}” has no SHA-256 of its package.", name=manifest.name))
    if type(size) is not int or not 0 < size <= MAX_PACKAGE:
        raise ManifestError(
            t("The package of “{name}” is too large, or its size is missing.", name=manifest.name)
        )
    return Offer(manifest, urljoin(url, package), sha256, size)


def read_index(data: bytes, url: str, taken: Iterable[str]) -> Index:
    """Read a list, or the description of a single addon. A wrong entry does not hide the others."""
    taken = list(taken)
    listed = url == CATALOG
    found = parse_json(data, MAX_CATALOG if listed else MAX_INDEX)
    name = urlsplit(url).hostname or ""
    if isinstance(found, dict) and "veil_addons" in found:
        if found["veil_addons"] != INDEX_VERSION or not isinstance(found.get("addons"), list):
            raise ManifestError("This list needs a newer version of Veil, or it is damaged.")
        given = found.get("name")
        if isinstance(given, str) and given.strip() and given.isprintable():
            name = given.strip()[:80]
        entries: list[Any] = found["addons"][: MAX_LISTED if listed else MAX_OFFERS]
    elif isinstance(found, dict) and "sdk_version" in found:
        entries = [found]
    else:
        raise Problem(NOTHING_THERE)
    offers: dict[str, Offer] = {}
    problems = []
    for entry in entries:
        try:
            offer = read_offer(entry, url, taken)
            if offer.manifest.id in offers:
                raise ManifestError(t("“{name}” is in the list twice.", name=offer.manifest.name))
            offers[offer.manifest.id] = offer
        except Problem as exc:
            problems.append(str(exc))
    return Index(url, name, list(offers.values()), problems[:10])


def find_index(outbound: OutboundClient, address: str, taken: Iterable[str]) -> Index:
    """Open the list at an address that somebody typed or that was found before."""
    for url in candidates(address):
        most = MAX_CATALOG if url == CATALOG else MAX_INDEX
        data = fetch_small(outbound, url, limit=most, allow=lambda _url: True)
        if data is not None:
            return read_index(data, url, taken)
    raise Problem(NOTHING_THERE, status=404)
