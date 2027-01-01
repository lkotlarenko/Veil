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
    computer,
    diagnostics,
    dictation,
    folders,
    me,
    notifications,
    services,
    shares,
    speech,
    statistics,
    studio,
    system,
    tunnel,
    upkeep,
    users,
)
from veil.web.exchange import Endpoint

if TYPE_CHECKING:
    from veil.space import Space


def core_endpoints() -> list[Endpoint]:
    """The addresses of Veil itself. They are the same for everybody."""
    return [
        *system.ENDPOINTS,
        *folders.ENDPOINTS,
        *account.ENDPOINTS,
        *me.ENDPOINTS,
        *users.ENDPOINTS,
        *shares.ENDPOINTS,
        *upkeep.ENDPOINTS,
        *appearance.ENDPOINTS,
        *services.ENDPOINTS,
        *backup.ENDPOINTS,
        *notifications.ENDPOINTS,
        *community.ENDPOINTS,
        *studio.ENDPOINTS,
        *computer.ENDPOINTS,
        *diagnostics.ENDPOINTS,
        *dictation.ENDPOINTS,
        *speech.ENDPOINTS,
        *tunnel.ENDPOINTS,
        *statistics.ENDPOINTS,
    ]


def all_endpoints(space: Space) -> list[Endpoint]:
    """Every address in one space. This wakes all addons, so only the tests ask for it."""
    return [
        *core_endpoints(),
        *(item for stand in space.addons.stands.values() for item in system.addon_endpoints(stand.wake())),
    ]
