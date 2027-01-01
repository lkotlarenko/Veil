# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Sites that only answer to somebody with an account: finds out where and how they want the key."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from dataclasses import replace
from typing import Any
from urllib import parse

from veil.addons.booru.adapters.dapi import records
from veil.addons.booru.client import MAX_PAGE_BYTES, USER_AGENT, SourceClient
from veil.addons.booru.definition import KEY_WAYS, SourceDefinition, SourceError, host_matches_source
from veil.addons.booru.discovery import normalize_booru_input
from veil.addons.booru.polite import Busy, NeedsKey, PoliteClient
from veil.core.errors import Problem
from veil.core.i18n import N
from veil.security.outbound import OutboundError

REFUSED = N(
    "The site did not accept this user ID and API key. Compare them with your account there. Some sites have no keys at all."
)


def hosts_of(plain: SourceDefinition) -> tuple[str, str]:
    """Some sites answer programs at an address beside the one for people."""
    return plain.site_host, f"api.{plain.site_domain}"


def _trials(plain: SourceDefinition) -> Iterator[SourceDefinition]:
    for way in KEY_WAYS:
        for host in hosts_of(plain):
            yield replace(plain, api="dapi", api_host=host, api_requires_key=True, key_way=way)


def working(
    plain: SourceDefinition, outbound: PoliteClient, user_id: str, api_key: str, read: Callable[[SourceClient], Any]
) -> tuple[SourceDefinition, Any]:  # fmt: skip
    """Try every place and way until ``read`` finds something with this key. At most six small requests."""
    busy: Busy | None = None
    for definition in _trials(plain):
        trial = SourceClient(definition, 0.0, outbound, lambda: (user_id, api_key))
        try:
            if found := read(trial):
                return definition, found
        except Busy as exc:
            busy = exc
        except SourceError:
            pass
        finally:
            trial.close()
    raise busy or Problem(REFUSED)


def asks_for_key(outbound: PoliteClient, raw: str) -> bool:
    """Whether a site that shows no list to Veil says that programs need a key."""
    plain = _unknown(raw)
    for host in hosts_of(plain):
        definition = replace(plain, api="dapi", api_host=host)
        try:
            with outbound.open(
                SourceClient(definition, 0.0, outbound).adapter.address([], 0),
                headers={"User-Agent": USER_AGENT, "Accept": "*/*"},
                allow=lambda url, host=host: (parse.urlsplit(url).hostname or "") == host,
                max_bytes=MAX_PAGE_BYTES, idle_timeout=8.0,
            ) as response:  # fmt: skip
                if response.status == 401:
                    return True
                if response.status == 200:
                    records(response.read_decoded(MAX_PAGE_BYTES))
        except NeedsKey:
            return True
        except (OutboundError, SourceError):
            continue
    return False


def _unknown(raw: str) -> SourceDefinition:
    """A site of which only the address is known. Nobody knows yet where its pictures are."""
    listing, _origin = normalize_booru_input(raw)
    host = parse.urlsplit(listing).hostname or ""
    key = re.sub(r"[^a-z0-9_-]+", "_", host.removeprefix("www.")).strip("_")[:32] or "booru"
    name = key.replace("_", " ").replace("-", " ").title()[:80]
    return SourceDefinition(key, name, listing, f"https://{host}/images/")


def _folder(definition: SourceDefinition, address: str) -> str:
    """The folder with the pictures of a site, from the address of one of them."""
    try:
        parts = parse.urlsplit(address)
    except ValueError:
        return ""
    host = (parts.hostname or "").casefold()
    inside = re.fullmatch(r"(.*/)[^/]+/[^/]+", parts.path)
    if parts.scheme != "https" or not inside or inside[1] == "/" or not host_matches_source(host, definition.site_domain):  # fmt: skip
        return ""
    return parse.urlunsplit(("https", host, inside[1], "", ""))


def discover_with_key(
    outbound: PoliteClient, raw: str, user_id: str, api_key: str, progress: Callable[[str], None]
) -> SourceDefinition:
    """Get to know a site that shows its posts only to somebody with a key."""
    progress(N("Checking the key…"))

    def read(trial: SourceClient) -> str:
        posts, _count = records(trial.newest())
        files = (post.get("file_url") or post.get("file-url") or "" for post in posts)
        return next((folder for file in files if (folder := _folder(trial.definition, file))), "")

    definition, folder = working(_unknown(raw), outbound, user_id, api_key, read)
    return replace(definition, source_img_path=folder)
