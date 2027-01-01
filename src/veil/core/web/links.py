# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Addresses of web pages: complete ones, and without the parts that only tell where somebody comes from."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

from veil.core.text.blocks import Block, walk

_NAMES = {"fbclid", "gclid", "dclid", "gbraid", "wbraid", "msclkid", "yclid", "twclid", "ttclid", "igshid", "mc_cid", "mc_eid", "_hsenc", "_hsmi", "mkt_tok", "oly_enc_id", "oly_anon_id", "vero_id", "wickedid", "ref_src", "at_medium", "at_campaign"}  # fmt: skip
_BEGINS = ("utm_", "pk_", "mtm_", "hsa_")

MAX_ADDRESS = 2000
_NO_SPACE = re.compile(r"[\s\x00-\x1f\x7f]")


def web_address(value: object, base: str = "") -> str:
    """A complete address that begins with https://, or nothing."""
    if not isinstance(value, str) or not value.strip():
        return ""
    try:
        address = urljoin(base, value.strip())
        parts = urlsplit(address)
        if parts.scheme == "http":  # Nearly all of these can be reached securely, too.
            address = f"https{address[4:]}"
            parts = urlsplit(address)
        good = (
            parts.scheme == "https" and parts.hostname and not parts.username and len(address) <= MAX_ADDRESS
        )
    except ValueError:
        return ""
    return address if good and not _NO_SPACE.search(address) else ""


def clean_link(address: str) -> str:
    if "?" not in address:
        return address
    parts = urlsplit(address)
    try:
        pairs = parse_qsl(parts.query, keep_blank_values=True, max_num_fields=200)
    except ValueError:
        return address
    kept = [(name, value) for name, value in pairs if name.lower() not in _NAMES and not name.lower().startswith(_BEGINS)]  # fmt: skip
    # Without a tracker, the address stays exactly as it was. Some servers are strict about that.
    return address if len(kept) == len(pairs) else urlunsplit(parts._replace(query=urlencode(kept)))


def clean_blocks(blocks: list[Block]) -> list[Block]:
    """Clean every link in place."""
    for block in walk(blocks):
        for run in block.get("r", ()):
            _clean_run(run)
    return blocks


def _clean_run(run: str | dict[str, Any]) -> None:
    if isinstance(run, dict) and isinstance(run.get("href"), str):
        run["href"] = clean_link(run["href"])


def same_page(address: str) -> str:
    """What two addresses of the same page have in common. It is only for comparing."""
    parts = urlsplit(clean_link(address))
    host = (parts.hostname or "").removeprefix("www.").removeprefix("m.")
    return f"{host}{parts.path.rstrip('/')}{'?' if parts.query else ''}{parts.query}"


def is_website(address: str) -> bool:
    """Whether an address has a name of the internet. Numbers and names without a dot are devices, perhaps at home."""
    host = (urlsplit(address).hostname or "").rstrip(".")
    return "." in host and ":" not in host and not host.rpartition(".")[2].isdecimal() and not host.endswith((".localhost", ".local", ".internal", ".home.arpa"))  # fmt: skip


def site_name(address: str) -> str:
    """The name of the website for people, such as example.org."""
    return (urlsplit(address).hostname or "").removeprefix("www.")
