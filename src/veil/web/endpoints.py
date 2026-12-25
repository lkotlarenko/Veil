# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Every address of the program in one list. The tests use it as well, so that none is forgotten."""

from __future__ import annotations

from typing import TYPE_CHECKING

from veil.web import (
    account,
    appearance,
    backup,
    community,
    household,
    notifications,
    services,
    studio,
    system,
    upkeep,
)
from veil.web.exchange import Endpoint

if TYPE_CHECKING:
    from veil.space import Space


def all_endpoints(space: Space) -> list[Endpoint]:
    return [
        *system.ENDPOINTS,
        *account.ENDPOINTS,
        *household.ENDPOINTS,
        *upkeep.ENDPOINTS,
        *appearance.ENDPOINTS,
        *services.ENDPOINTS,
        *backup.ENDPOINTS,
        *notifications.ENDPOINTS,
        *community.ENDPOINTS,
        *studio.ENDPOINTS,
        *system.addon_endpoints(space.addons),
    ]
