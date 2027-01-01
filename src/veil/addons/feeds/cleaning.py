# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Links without the parts that only tell where somebody comes from."""

from __future__ import annotations

from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from veil.core.text.blocks import Block, walk

_NAMES = {"fbclid", "gclid", "dclid", "gbraid", "wbraid", "msclkid", "yclid", "twclid", "ttclid", "igshid", "mc_cid", "mc_eid", "_hsenc", "_hsmi", "mkt_tok", "oly_enc_id", "oly_anon_id", "vero_id", "wickedid", "ref_src", "at_medium", "at_campaign"}  # fmt: skip
_BEGINS = ("utm_", "pk_", "mtm_", "hsa_")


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
