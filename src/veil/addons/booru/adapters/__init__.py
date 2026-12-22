# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""How Veil talks to different kinds of sites.

Every kind has one adapter. It turns a search into an address and the answer into
posts. The client does the rest: pace, cache, security and errors. A new kind needs
a class like the ones here and an entry in ADAPTERS.
"""

from __future__ import annotations

from veil.addons.booru.adapters.base import Adapter
from veil.addons.booru.adapters.dapi import DapiAdapter
from veil.addons.booru.adapters.listing import ListingAdapter
from veil.addons.booru.definition import SourceDefinition

# The key is the field "api" of a source.
ADAPTERS: dict[str, type[Adapter]] = {"": ListingAdapter, "dapi": DapiAdapter}


def adapter_for(source: SourceDefinition) -> Adapter:
    return ADAPTERS[source.api](source)
