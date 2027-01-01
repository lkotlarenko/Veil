# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Looking after Veil itself: new versions, helper programs, start at login, end and removal."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from veil.core.errors import Problem
from veil.core.i18n import N
from veil.core.job import UNFINISHED
from veil.security.requests import is_loopback
from veil.web.exchange import Endpoint, Exchange


def _switch(exchange: Exchange) -> bool:
    enabled = exchange.data.get("enabled")
    if not isinstance(enabled, bool):
        raise Problem("Choose on or off.")
    return enabled


# --- Other programs, such as FFmpeg ---


ASK = N("Only the owner of this Veil can set up helper programs. Ask them for it.")
_FOR_MEMBERS: dict[str, Any] = {
    "offered": False, "unavailable": ASK, "job": "", "version": "", "outdated": False, "can_look": False,
    "previous": "", "from": [],
}  # fmt: skip


def get_programs(exchange: Exchange) -> dict[str, Any]:
    programs = exchange.app.addons.programs()
    if not exchange.app.is_owner:
        # Members learn what an addon needs, and nothing about this computer.
        programs = [{**program, **_FOR_MEMBERS} for program in programs]
    return {"programs": programs}


def post_install_programs(exchange: Exchange) -> dict[str, Any]:
    return {"job": exchange.host.binaries.install(exchange.data.get("programs")).snapshot()}


def post_remove_program(exchange: Exchange) -> dict[str, Any]:
    exchange.host.binaries.remove(exchange.text("program", 32))
    return get_programs(exchange)


def post_look_for_program(exchange: Exchange) -> dict[str, Any]:
    exchange.host.binaries.look(exchange.text("program", 32))
    return get_programs(exchange)


def post_previous_program(exchange: Exchange) -> dict[str, Any]:
    exchange.host.binaries.go_back(exchange.text("program", 32))
    return get_programs(exchange)


# --- New versions of Veil ---


def get_update(exchange: Exchange) -> dict[str, Any]:
    app = exchange.host
    update = app.updates.public()
    working = [
        job for space in app.household.open_spaces for job in space.jobs.all() if job.state in UNFINISHED
    ]
    return {
        **update,
        "own_news": app.updates.own_news(),
        # A restart would stop what somebody else is doing. The page then asks first.
        "busy": any(job.id != update["job"] for job in working),
        "regularly": bool(app.settings.get("look_for_updates")),
        "can_remove": update["installed"] and is_loopback(exchange.address),
    }


def post_look(exchange: Exchange) -> dict[str, Any]:
    exchange.host.updates.look()
    return get_update(exchange)


def post_look_regularly(exchange: Exchange) -> dict[str, Any]:
    exchange.host.look_for_updates(_switch(exchange))
    return get_update(exchange)


def post_install_update(exchange: Exchange) -> dict[str, Any]:
    return {"job": exchange.host.updates.install().snapshot()}


def post_dismiss_notice(exchange: Exchange) -> dict[str, Any]:
    exchange.host.updates.dismiss_notice()
    return get_update(exchange)


# --- Start, end and removal ---


def get_startup(exchange: Exchange) -> dict[str, Any]:
    app = exchange.host
    return {"state": app.background.state(), "icon": app.options.icon if app.has_icon else None}


def post_icon(exchange: Exchange) -> dict[str, Any]:
    exchange.host.show_icon(_switch(exchange))
    return get_startup(exchange)


def post_startup(exchange: Exchange) -> dict[str, Any]:
    exchange.host.background.switch(_switch(exchange))
    exchange.host.changed()
    return get_startup(exchange)


def get_desktop_icon(exchange: Exchange) -> dict[str, Any]:
    return {"state": exchange.host.desktop_icon.state()}


def post_desktop_icon(exchange: Exchange) -> dict[str, Any]:
    exchange.host.desktop_icon.switch(_switch(exchange))
    return get_desktop_icon(exchange)


def post_quit(exchange: Exchange) -> dict[str, Any]:
    """End Veil. The answer is still sent."""
    exchange.host.server.stop()
    return {}


def post_restart(exchange: Exchange) -> dict[str, Any]:
    """Begin again, with a new version if one is ready. The answer is still sent."""
    exchange.host.start_again()
    return {}


def post_uninstall(exchange: Exchange) -> dict[str, Any]:
    """Remove Veil after it has ended. Only at the computer itself, so that no phone can do it."""
    if not get_update(exchange)["can_remove"]:
        raise Problem("Veil can only be removed on the computer where it is installed.", status=403)
    delete = exchange.data.get("delete_data")
    if not isinstance(delete, bool):
        raise Problem("Choose whether to keep your data.")
    exchange.host.remove(delete_data=delete)
    return {}


ENDPOINTS: Iterable[Endpoint] = (
    Endpoint("GET", "/api/programs", get_programs),
    Endpoint("POST", "/api/programs/install", post_install_programs, owner=True),
    Endpoint("POST", "/api/programs/remove", post_remove_program, owner=True),
    Endpoint("POST", "/api/programs/look", post_look_for_program, owner=True),
    Endpoint("POST", "/api/programs/previous", post_previous_program, owner=True),
    Endpoint("GET", "/api/update", get_update, owner=True),
    Endpoint("POST", "/api/update/look", post_look, owner=True),
    Endpoint("POST", "/api/update/regularly", post_look_regularly, owner=True),
    Endpoint("POST", "/api/update/install", post_install_update, owner=True),
    Endpoint("POST", "/api/update/dismiss", post_dismiss_notice, owner=True),
    Endpoint("GET", "/api/startup", get_startup, owner=True),
    Endpoint("POST", "/api/startup", post_startup, owner=True),
    Endpoint("POST", "/api/icon", post_icon, owner=True),
    Endpoint("GET", "/api/desktop-icon", get_desktop_icon, owner=True),
    Endpoint("POST", "/api/desktop-icon", post_desktop_icon, owner=True),
    Endpoint("POST", "/api/quit", post_quit, owner=True),
    Endpoint("POST", "/api/restart", post_restart, owner=True),
    Endpoint("POST", "/api/uninstall", post_uninstall, owner=True),
)
