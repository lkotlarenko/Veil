# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What went wrong, and a report about it that the owner can read before giving it to anybody."""

from __future__ import annotations

import re
import shutil
import time
from collections.abc import Iterable
from typing import Any

from veil.core.condition import own_memory
from veil.core.diagnostics import report
from veil.core.diagnostics.crash import POWER, Crash
from veil.core.diagnostics.trail import Trail
from veil.core.i18n import speaking
from veil.core.memory import free_memory
from veil.web.exchange import Endpoint, Exchange

BROWSERS = (
    ("Firefox", "Firefox"),
    ("Edg", "Edge"),
    ("OPR", "Opera"),
    ("Chrome", "Chrome"),
    ("Safari", "Safari"),
)
SYSTEMS = (("Android", "Android"), ("iPhone", "iPhone"), ("iPad", "iPad"), ("Windows", "Windows"), ("Mac OS", "macOS"), ("Linux", "Linux"))  # fmt: skip


def _browser(agent: str) -> str:
    """Only known words of what a browser says about itself, because the rest can be anything."""
    name = next((name for word, name in BROWSERS if word in agent), "")
    version = re.search(r"(?:Firefox|Edg|OPR|Chrome|Version)/(\d{1,4})", agent)
    where = next((name for word, name in SYSTEMS if word in agent), "")
    return " ".join(part for part in (name, version.group(1) if version else "", f"on {where}" if where else "") if part)  # fmt: skip


def _public(exchange: Exchange, crash: Crash) -> dict[str, Any]:
    stand = exchange.app.addons.stands.get(crash.addon)
    return {
        "id": crash.id, "at": crash.at, "kind": crash.kind, "version": crash.version, "safe": crash.safe,
        "addon": stand.name if stand else "", "seen": crash.seen,
    }  # fmt: skip


def get_diagnostics(exchange: Exchange) -> dict[str, Any]:
    app = exchange.host
    crashes = app.crashes.all()
    # A computer that lost its power is no news about Veil. Neither is an end that nobody can explain, if it happened once.
    news = [crash for crash in crashes if not crash.seen and crash.kind not in {POWER, "unknown"}]
    return {
        "safe": app.careful,
        "crashes": [_public(exchange, crash) for crash in crashes],
        "news": _public(exchange, news[0]) if news else None,
    }


def get_faults(exchange: Exchange) -> dict[str, Any]:
    """What went wrong in the last months, with the names of the tools."""
    stands = exchange.app.addons.stands
    return {
        "faults": [
            {**fault, "about": stands[fault["about"]].name if fault["about"] in stands else ""}
            for fault in exchange.host.faults.all()
        ]
    }


def post_clear_faults(exchange: Exchange) -> dict[str, Any]:
    exchange.host.crashes.clear()  # Otherwise they would come back with the next start.
    exchange.host.faults.clear()
    return get_faults(exchange)


def post_seen(exchange: Exchange) -> dict[str, Any]:
    exchange.host.crashes.mark_seen()
    return get_diagnostics(exchange)


def post_clear(exchange: Exchange) -> dict[str, Any]:
    app = exchange.host
    app.crashes.clear()
    (app.folders.logs / "trail.jsonl").unlink(missing_ok=True)
    return get_diagnostics(exchange)


def post_start(exchange: Exchange) -> dict[str, Any]:
    """Start again, in safe mode or normally."""
    exchange.host.start_differently(careful=exchange.data.get("safe") is True)
    return {}


def post_report(exchange: Exchange) -> dict[str, Any]:
    app = exchange.host
    own = app.own.addons
    built_in = {addon.id for addon in app.classes}
    people = app.household.people.all()
    crashes = [crash for crash in app.crashes.all() if crash.kind != POWER]
    facts = report.Facts(
        addons=[name for name in own.stands if name in built_in],
        others=sum(name not in built_in for name in own.stands),
        people=len(people), uptime=time.monotonic() - app.started, memory=own_memory(), free_memory=free_memory(),
        free_space=shutil.disk_usage(app.folders.data).free, safe=app.careful, language=app.own.voice(),
        browser=_browser(exchange.headers.get("user-agent", "")), crashes=crashes,
        trail=Trail(app.folders.logs / "trail.jsonl").read(),
    )  # fmt: skip
    folders = app.folders
    private = report.private_words(
        (folders.data, folders.cache, folders.logs), (person.name for person in people)
    )
    with speaking("en"):
        fault = exchange.data.get("fault")
        about = app.faults.lines(fault) if type(fault) is int else []
        text = report.write(facts, exchange.text("note", report.LONGEST_NOTE), private, about)
    return {"report": text, "link": report.issue_link(facts)}


ENDPOINTS: Iterable[Endpoint] = (
    Endpoint("GET", "/api/diagnostics", get_diagnostics, owner=True),
    Endpoint("POST", "/api/diagnostics/seen", post_seen, owner=True),
    Endpoint("POST", "/api/diagnostics/clear", post_clear, owner=True),
    Endpoint("GET", "/api/diagnostics/faults", get_faults, owner=True),
    Endpoint("POST", "/api/diagnostics/faults/clear", post_clear_faults, owner=True),
    Endpoint("POST", "/api/diagnostics/start", post_start, owner=True),
    Endpoint("POST", "/api/diagnostics/report", post_report, owner=True),
)
