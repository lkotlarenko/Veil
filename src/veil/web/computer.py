# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""How the computer and Veil are doing. Only the owner sees this, and nothing is measured unless the page asks for it."""

from __future__ import annotations

import os
import shutil
import time
from collections.abc import Iterable
from typing import Any

from veil.core.condition import own_memory, processor_times
from veil.core.errors import Problem
from veil.core.governor import LIMITS, MAX_NAMES
from veil.core.i18n import N
from veil.core.job import DISK_RESERVE, RUNNING, UNFINISHED
from veil.core.language.work import RESTS
from veil.core.lifecycle import PATIENCE, WARM
from veil.core.memory import free_memory, total_memory
from veil.web.exchange import Endpoint, Exchange

SETTINGS = ("rest", "room", "room_for", "model_rest", "model_cards")
MOST_TASKS = 8
IN_USE = N("This is in use right now. Please try again in a moment.")


def get_now(exchange: Exchange) -> dict[str, Any]:
    """One measurement. The page compares two of them, so nothing has to be remembered here."""
    app = exchange.host
    states = [job.state for space in app.household.open_spaces for job in space.jobs.all()]
    load = app.governor.look()
    # What others work on is their business, so their tasks are only counted.
    own = [job for job in app.own.jobs.all() if job.state == RUNNING][:MOST_TASKS]
    names = {stand.id: stand.name for stand in app.own.addons.stands.values()}
    disk = shutil.disk_usage(app.folders.data)
    return {
        "at": time.monotonic(),
        "processor": processor_times(),
        "veil": time.process_time(),
        "cores": os.cpu_count() or 1,
        "memory": {"veil": own_memory(), "free": free_memory(), "total": total_memory()},
        "disk": {"free": disk.free, "total": disk.total, "floor": DISK_RESERVE},
        "jobs": {"running": states.count(RUNNING), "waiting": sum(state in UNFINISHED for state in states) - states.count(RUNNING)},
        "tasks": [{"id": job.id, "title": job.title, "addon": names.get(job.addon, "Veil"), "part": job.part} for job in own],
        "sessions": sum(len(app.sessions.all(profile.id)) for profile in app.household.people.all()),
        "room": {"busy": load.busy, "why": load.why, "holds": app.governor.holds},
        "uptime": round(time.monotonic() - app.started),
    }  # fmt: skip


def get_computer(exchange: Exchange) -> dict[str, Any]:
    app = exchange.host
    freed = app.lifecycle.freed
    return {
        "settings": {name: app.settings.get(name) for name in SETTINGS},
        "choices": {"rest": {name: round(seconds) for name, seconds in PATIENCE.items()}, "room": list(LIMITS), "model_rest": list(RESTS)},
        "most_programs": MAX_NAMES,
        "addons": app.own.addons.rests(app.lifecycle.usual),
        "people": app.household.rests(),
        "freed": freed and {"before": freed[0], "after": freed[1]},
        "devices": [
            {**profile.public(), "count": len(app.sessions.all(profile.id))} for profile in app.household.people.all()
        ],
    }  # fmt: skip


def post_settings(exchange: Exchange) -> dict[str, Any]:
    values = exchange.data.get("values")
    if not isinstance(values, dict) or not set(values) <= set(SETTINGS):
        raise Problem("Unknown setting.")
    exchange.host.change_rest(values)
    return get_computer(exchange)


def post_rest(exchange: Exchange) -> dict[str, Any]:
    """Let one addon of the owner or the space of a member rest now, or everything that nobody uses."""
    app = exchange.host
    if profile := exchange.text("profile", 64):
        done = app.household.rest(app.household.people.get(profile).id)
    elif addon := exchange.text("addon", 32):
        stand = app.own.addons.stands.get(addon)
        if stand is None:
            raise Problem("This addon is switched off.", status=404)
        done = stand.state != WARM or stand.rest()
    else:
        app.lifecycle.rest(everything=True)
        return get_computer(exchange)
    if not done:
        raise Problem(IN_USE, status=409)
    app.lifecycle.relax()
    return get_computer(exchange)


def post_pin(exchange: Exchange) -> dict[str, Any]:
    stand = exchange.host.own.addons.stands.get(exchange.text("addon", 32))
    pinned = exchange.data.get("pinned")
    if stand is None or not isinstance(pinned, bool):
        raise Problem("This addon is switched off.", status=404)
    stand.pin(pinned)
    return get_computer(exchange)


ENDPOINTS: Iterable[Endpoint] = (
    Endpoint("GET", "/api/computer", get_computer, owner=True),
    Endpoint("GET", "/api/computer/now", get_now, owner=True),
    Endpoint("POST", "/api/computer/settings", post_settings, owner=True),
    Endpoint("POST", "/api/computer/rest", post_rest, owner=True),
    Endpoint("POST", "/api/computer/pin", post_pin, owner=True),
)
