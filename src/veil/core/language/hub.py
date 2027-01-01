# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Looks at a page of Hugging Face, or at the address of one file, and says which models somebody could download from it.

Nothing is asked before somebody enters an address and presses a button.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote, unquote, urlsplit

from veil.core.errors import Problem
from veil.core.fetch import HEADERS
from veil.core.i18n import N, t
from veil.core.letters import visible
from veil.security.outbound import OutboundClient, OutboundError

HUB = "huggingface.co"
MAX_ADDRESS = 2000
MAX_LISTED = 8 * 1024**2
MAX_FILES = 300
MAX_PARTS = 64
MAX_SIZE = 400 * 1024**3
_NAME = r"[A-Za-z0-9][A-Za-z0-9._-]{0,95}"
_REPO = re.compile(rf"({_NAME})/({_NAME})")
_QUANT = re.compile(r"(?:^|[-_.])((?:I?Q\d[A-Z0-9_]*)|(?:B?F(?:16|32))|(?:MXFP4))(?=[-_.]|$)", re.IGNORECASE)
_SPLIT = re.compile(r"^(.*)-(\d{5})-of-(\d{5})\.gguf$", re.IGNORECASE)
_HASH = re.compile(r"[0-9a-f]{64}")
_WRONG = N("Enter a name such as “owner/model”, the address of a page on Hugging Face, or the address of a file that ends with .gguf.")  # fmt: skip
_AWAY = N("Hugging Face cannot be reached at the moment. Check the internet connection and try again.")


@dataclass(frozen=True)
class Piece:
    """One file to download. Without ``sha256``, nobody can tell whether it is the right one."""

    url: str
    size: int
    sha256: str = ""

    def public(self) -> dict[str, Any]:
        return {"url": self.url, "size": self.size, "sha256": self.sha256}


@dataclass(frozen=True)
class Offer:
    """A model that can be downloaded, in one file or a few."""

    name: str
    quant: str
    pieces: tuple[Piece, ...]
    sees: bool = False  # Whether it is the part that looks at pictures.

    @property
    def size(self) -> int:
        return sum(piece.size for piece in self.pieces)


@dataclass(frozen=True)
class Page:
    title: str
    licence: str
    home: str  # The address for people.
    offers: tuple[Offer, ...]


def look(outbound: OutboundClient, address: str) -> Page:
    """Find the models behind what somebody entered."""
    repo, file = understood(address)
    if not repo:
        return _single(outbound, file)
    about = _json(outbound, f"https://{HUB}/api/models/{repo}")
    if not isinstance(about, dict):
        raise Problem(_AWAY, status=502)
    if about.get("gated"):
        raise Problem("The makers of this model only give it to people who agreed to their rules on Hugging Face. Veil cannot do that for you. Look for a copy by somebody else, or download the file yourself.", status=409)  # fmt: skip
    commit = str(about.get("sha") or "")
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise Problem(_AWAY, status=502)
    # What is downloaded later is exactly what was shown, also if somebody changes the page meanwhile.
    listed = _json(outbound, f"https://{HUB}/api/models/{repo}/tree/{commit}?recursive=true")
    offers = [one for one in _offers(repo, commit, listed) if not file or any(unquote(piece.url).endswith(f"/{file}") for piece in one.pieces) or one.sees]  # fmt: skip
    if not any(not one.sees for one in offers):
        raise Problem("There is no model for Veil on this page. Look for a page whose name ends with GGUF.", status=404)  # fmt: skip
    card = about.get("cardData")
    licence = card.get("license") if isinstance(card, dict) else ""
    return Page(repo, visible(licence, 60) if isinstance(licence, str) else "", f"https://{HUB}/{repo}", tuple(offers))  # fmt: skip


def understood(address: str) -> tuple[str, str]:
    """Return the name of a page with a file on it, or an empty name with the address of a file."""
    text = address.strip()
    if not text or len(text) > MAX_ADDRESS or not text.isprintable():
        raise Problem(_WRONG)
    if match := _REPO.fullmatch(text.removeprefix("hf.co/").removeprefix(f"{HUB}/").rstrip("/")):
        return match[0], ""
    try:
        parts = urlsplit(text)
        host = (parts.hostname or "").removeprefix("www.")
    except ValueError as exc:
        raise Problem(_WRONG) from exc
    if parts.scheme != "https" or not host:
        raise Problem(_WRONG)
    if host in {HUB, "hf.co"}:
        pieces = [unquote(piece) for piece in parts.path.strip("/").split("/")]
        if len(pieces) < 2 or not _REPO.fullmatch("/".join(pieces[:2])):
            raise Problem(_WRONG)
        file = "/".join(pieces[4:]) if len(pieces) > 4 and pieces[2] in {"blob", "resolve"} else ""
        return "/".join(pieces[:2]), file
    if not unquote(parts.path).lower().endswith(".gguf"):
        raise Problem(_WRONG)
    return "", text


def _json(outbound: OutboundClient, url: str) -> Any:
    try:
        with outbound.open(url, headers={**HEADERS, "Accept": "application/json"}, allow=lambda target: urlsplit(target).hostname == HUB,
                           max_bytes=MAX_LISTED, total_timeout=30.0) as response:  # fmt: skip
            if response.status in {401, 403, 404}:
                raise Problem("This page does not exist on Hugging Face, or is not open to everybody.", status=404)  # fmt: skip
            if response.status != 200:
                raise Problem(_AWAY, status=502)
            return json.loads(response.read_decoded(MAX_LISTED))
    except Problem:
        raise
    except (OutboundError, ValueError, RecursionError) as exc:
        raise Problem(_AWAY, status=502) from exc


def _offers(repo: str, commit: str, listed: Any) -> list[Offer]:
    """Put the files of a page together. A large model is cut into several, which only work together."""
    files: dict[str, dict[int, tuple[int, Piece]]] = {}
    for item in listed if isinstance(listed, list) else ():
        path, size = item.get("path"), item.get("size")
        stored = item.get("lfs")
        digest = stored.get("oid") if isinstance(stored, dict) else None
        if not isinstance(path, str) or not path.lower().endswith(".gguf") or len(path) > 300 or not path.isprintable():  # fmt: skip
            continue
        if not isinstance(size, int) or not 0 < size <= MAX_SIZE or not isinstance(digest, str) or not _HASH.fullmatch(digest):  # fmt: skip
            continue
        split = _SPLIT.match(path)
        name, number, count = (f"{split[1]}.gguf", int(split[2]), int(split[3])) if split else (path, 1, 1)
        if 0 < number <= count <= MAX_PARTS:
            url = f"https://{HUB}/{repo}/resolve/{commit}/{quote(path)}"
            files.setdefault(name, {})[number] = count, Piece(url, size, digest)
    offers = []
    for path, parts in files.items():
        if {count for count, _ in parts.values()} != {len(parts)}:
            continue  # A part is missing.
        name = visible(path.rpartition("/")[2][:-5], 150)
        offers.append(Offer(name, quant_of(name), tuple(parts[number][1] for number in sorted(parts)), name.lower().startswith("mmproj") or "mmproj" in name.lower()))  # fmt: skip
    useful = (one for one in offers if not one.name.lower().startswith(("mtp-", "eagle", "imatrix")))
    return sorted(useful, key=lambda one: (one.sees, one.size))[:MAX_FILES]


def quant_of(name: str) -> str:
    """How much the numbers of a model were rounded, as its name says, such as Q4_K_M."""
    found = _QUANT.findall(name)
    return found[-1].upper() if found else ""


def _single(outbound: OutboundClient, url: str) -> Page:
    """One file anywhere else. Only its size is asked."""
    name = visible(unquote(urlsplit(url).path).rpartition("/")[2][:-5], 150)
    host = urlsplit(url).hostname or ""
    try:
        with outbound.open(url, headers=HEADERS, allow=lambda target: True, max_bytes=1024, method="HEAD", total_timeout=30.0) as response:  # fmt: skip
            length = response.headers.get("Content-Length") or ""
            status = response.status
    except OutboundError as exc:
        raise Problem(t("{host} cannot be reached at the moment. Try again later.", host=host), status=502) from exc  # fmt: skip
    if status != 200 or not (length.isascii() and length.isdigit()) or not 0 < int(length) <= MAX_SIZE:
        raise Problem(t("{host} does not offer this file.", host=host), status=404)
    return Page(name, "", url, (Offer(name, quant_of(name), (Piece(url, int(length)),)),))
