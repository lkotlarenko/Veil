# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Setup, login and the list of logged-in devices."""

from __future__ import annotations

import re
from typing import Any

from veil.core.errors import Problem
from veil.core.i18n import languages, t
from veil.security.auth import LoginLimiter, check_new_password
from veil.security.pairing import LIFETIME
from veil.security.requests import is_loopback
from veil.web.exchange import Endpoint, Exchange


def get_session(exchange: Exchange) -> dict[str, Any]:
    """Tell the page whether to show setup, login or the app."""
    app, session = exchange.door, exchange.session_or_none
    setup = not app.owner.is_set
    if setup and not app.opens_browser:
        app.setup_code.ensure()
    people = [profile for profile in app.household.people.all() if profile.active]
    return {
        "authenticated": session is not None,
        "setup_required": setup,
        "setup_in_browser": setup and app.opens_browser,
        "can_reset": not setup and app.opens_browser and is_loopback(exchange.address),
        "csrf": session.csrf if session else "",
        "profile": exchange.app.profile.public() if session else None,
        "language": exchange.app.person.get("language") if session else "",
        "languages": languages(),
        "household": len(people) > 1,
        # As long as there is only the owner, nobody has to choose who they are.
        "profiles": [{**profile.public(), "picture": "", "waiting": not profile.is_owner and not profile.has_password} for profile in people]
        if len(people) > 1 and session is None else [],
    }  # fmt: skip


def _count_attempt(exchange: Exchange, who: str = "") -> None:
    wait = exchange.door.limiter.begin(exchange.address, who)
    if wait > 0:
        raise Problem(
            t("Too many attempts. Try again in {wait} seconds.", wait=round(wait + 0.5)),
            status=429, code="too_many_attempts", retry_after=wait,
        )  # fmt: skip


def _note(exchange: Exchange, profile: str, what: str) -> None:
    """Write into the list of what happened at the door. Somebody who does not exist counts as the owner."""
    people = exchange.door.household.people
    known = profile if any(item.id == profile for item in people.all()) else people.owner.id
    exchange.door.activity.note(known, what, exchange.address, _device(exchange))


def _device(exchange: Exchange) -> str:
    return re.sub(r"[^\x20-\x7e]", "", exchange.headers.get("user-agent", ""))[:200]


def _open_session(exchange: Exchange, profile: str, what: str, who: str = "") -> dict[str, Any]:
    """Log this browser in. ``who`` is the name under which its attempt was counted, and ``what`` how it got in."""
    app = exchange.door
    space = app.household.enter(profile)
    app.limiter.succeed(exchange.address, who)
    if exchange.session_or_none is not None:
        app.sessions.end(exchange.session_or_none.id)
    wrong = app.activity.failures_before(profile)
    _note(exchange, profile, what)
    exchange.new_cookie, session = app.sessions.create(exchange.address, _device(exchange), profile)
    exchange.session_or_none, exchange.space = session, space
    if not space.is_owner:
        app.events.publish("users", {})  # The owner sees who is logged in.
    return {
        "authenticated": True,
        "csrf": session.csrf,
        "profile": space.profile.public(),
        "language": space.person.get("language"),
        "wrong_before": wrong,
    }


def _keep_language(exchange: Exchange) -> None:
    """Whoever comes for the first time may have chosen a language on the page for that."""
    if chosen := exchange.text("language", 20):
        exchange.app.person.set("language", chosen)


def post_language(exchange: Exchange) -> dict[str, Any]:
    """Choose a language for all devices of this person, or ``auto`` for that of each browser."""
    exchange.app.person.set("language", exchange.text("language", 20))
    if exchange.app.is_owner:
        exchange.host.changed()  # The menu of the icon speaks like the owner.
    return {"language": exchange.app.person.get("language")}


def _check_not_set_up(exchange: Exchange) -> None:
    if exchange.door.owner.is_set:
        raise Problem("Veil already has a password.", status=409, code="already_set_up")


def post_setup(exchange: Exchange) -> dict[str, Any]:
    _check_not_set_up(exchange)
    password = exchange.text("password", 5000)
    check_new_password(password)
    _count_attempt(exchange)
    owner = exchange.door.household.people.owner
    about = (exchange.data.get("name") or owner.name, exchange.data.get("colour") or owner.colour)
    exchange.door.household.people.check(*about, owner.id)  # Before the code is used up.
    if not exchange.door.setup_code.redeem(exchange.text("code", 100)):
        raise Problem("This setup link is too old.", status=401, code="wrong_code")
    exchange.door.household.change(owner.id, *about)
    exchange.door.owner.set(password)
    reply = _open_session(exchange, owner.id, "setup")
    _keep_language(exchange)
    return {**reply, "language": exchange.app.person.get("language")}


def post_setup_link(exchange: Exchange) -> dict[str, Any]:
    """Open a fresh setup page on this computer. The answer never contains the code."""
    _check_not_set_up(exchange)
    exchange.door.open_setup()
    return {}


def post_password(exchange: Exchange) -> dict[str, Any]:
    """Change the own password. All other devices of this person have to log in again."""
    app, profile = exchange.door, exchange.session.profile
    password, current = exchange.text("password", 5000), exchange.text("current", 5000)
    check_new_password(password, [exchange.app.profile.name])
    who = _counted_as(exchange, profile)
    _count_attempt(exchange, who)
    with app.household.lock:
        if not _fits(exchange, profile, current):
            _note(exchange, profile, "wrong_password")
            raise Problem("The current password is wrong.", status=403, code="wrong_password")
        if exchange.app.is_owner:
            app.owner.set(password)
        else:
            app.household.people.set_password(profile, password)
        return _log_in_again(exchange, profile, "password", who)


def post_reset_link(exchange: Exchange) -> dict[str, Any]:
    """Open a page for a new password in the browser of this computer.

    The answer never contains the code, so this helps only someone who sits here.
    """
    if not exchange.door.owner.is_set or not is_loopback(exchange.address):
        raise Problem("Do this on the computer where Veil is running.", status=403)
    exchange.door.open_setup()
    return {}


def post_reset(exchange: Exchange) -> dict[str, Any]:
    password = exchange.text("password", 5000)
    check_new_password(password)
    _count_attempt(exchange)
    if not exchange.door.owner.is_set or not exchange.door.setup_code.redeem(exchange.text("code", 100)):
        _note(exchange, "", "wrong_code")
        raise Problem("This link is too old. Ask for a new one.", status=401, code="wrong_code")
    exchange.door.owner.set(password)
    return _log_in_again(exchange, exchange.door.household.people.owner.id, "reset")


def _log_in_again(exchange: Exchange, profile: str, what: str, who: str = "") -> dict[str, Any]:
    exchange.door.pairing.cancel(profile)
    exchange.door.end_session(None, profile)
    exchange.session_or_none = None
    return _open_session(exchange, profile, what, who)


def _counted_as(exchange: Exchange, profile: str) -> str:
    """The name under which wrong passwords are counted. Profiles that do not exist share one."""
    people = exchange.door.household.people.all()
    return next((item.id for item in people if item.id == profile and not item.is_owner), "")


def _fits(exchange: Exchange, profile: str, password: str) -> bool:
    household = exchange.door.household
    if profile == household.people.owner.id:
        return exchange.door.owner.verify(password)
    return household.people.fits(profile, password)


def post_login(exchange: Exchange) -> dict[str, Any]:
    """Log in with a password. Without ``profile``, it is the one of the owner."""
    household = exchange.door.household
    profile = exchange.text("profile", 64) or household.people.owner.id
    who = _counted_as(exchange, profile)
    _count_attempt(exchange, who)
    # Nobody can take the password away between the check and the login.
    with household.lock:
        if not _fits(exchange, profile, exchange.text("password", 5000)):
            _note(exchange, profile, "wrong_password")
            raise Problem("Wrong password.", status=401, code="wrong_password")
        return _open_session(exchange, profile, "login", who)


def post_join(exchange: Exchange) -> dict[str, Any]:
    """Choose a password with the code of an invitation."""
    household = exchange.door.household
    profile, password = exchange.text("profile", 64), exchange.text("password", 5000)
    check_new_password(password)
    who = _counted_as(exchange, profile)
    _count_attempt(exchange, who)
    with household.lock:
        if not household.people.accept(profile, exchange.text("code", 100), password):
            _note(exchange, profile, "wrong_code")
            raise Problem("This code is wrong or too old. Ask the owner of this Veil for a new one.", status=401, code="wrong_code")  # fmt: skip
        reply = _log_in_again(exchange, profile, "joined", who)
        _keep_language(exchange)
        return {**reply, "language": exchange.app.person.get("language")}


def post_pair(exchange: Exchange) -> dict[str, Any]:
    """Log in with the QR code or the short code of a pairing. It belongs to the profile that asked for it."""
    _count_attempt(exchange, LoginLimiter.CODES)
    household = exchange.door.household
    with household.lock:
        profile = (
            exchange.door.pairing.redeem(exchange.text("code", 100)) if exchange.door.owner.is_set else None
        )
        if profile is None:
            _note(exchange, "", "wrong_code")
            raise Problem("This code is wrong or too old. Ask for a new one.", status=401, code="wrong_code")
        reply = _open_session(exchange, profile, "code", LoginLimiter.CODES)
    exchange.app.events.publish("paired", {"device": exchange.session.device})
    return reply


def post_pairing(exchange: Exchange) -> dict[str, Any]:
    """Make a code for another device of the same person. Only a logged-in device gets here."""
    from veil.web.qr import qr_code

    turn = exchange.data.get("turn", 0)
    if type(turn) is not int or turn < 0:
        raise Problem("This request is not valid.")
    if not exchange.door.network.allowed:
        raise Problem("Allow devices on your Wi-Fi first.")
    links = exchange.door.network.links()
    if not links:
        raise Problem("This computer is not connected to a network.")
    # A computer can be in several networks. The owner can go through the addresses.
    address = links[turn % len(links)]
    pairing = exchange.door.pairing.create(exchange.session.profile)
    # The part after # is never sent over the network or written to a log.
    link = f"{address}#pair={pairing.token}"
    return {
        "code": pairing.code, "seconds": int(LIFETIME), "address": address,
        "more": len(links) > 1, "qr": qr_code(link),
    }  # fmt: skip


def post_cancel_pairing(exchange: Exchange) -> dict[str, Any]:
    exchange.door.pairing.cancel(exchange.session.profile)
    return {}


def post_logout(exchange: Exchange) -> dict[str, Any]:
    exchange.door.end_session(exchange.session.id, exchange.session.profile)
    exchange.forget_cookie = True
    return {}


def post_logout_all(exchange: Exchange) -> dict[str, Any]:
    _note(exchange, exchange.session.profile, "logout_all")
    exchange.door.end_session(None, exchange.session.profile)
    exchange.forget_cookie = True
    return {}


def get_sessions(exchange: Exchange) -> dict[str, Any]:
    return {
        "sessions": [
            {
                "id": item.id, "address": item.address, "device": item.device,
                "started_at": int(item.started_at), "current": item.id == exchange.session.id,
            }
            for item in exchange.door.sessions.all(exchange.session.profile)
        ]
    }  # fmt: skip


def get_activity(exchange: Exchange) -> dict[str, Any]:
    """What happened at the door of this person. The owner also sees who tried to get in as somebody else."""
    door, own = exchange.door, exchange.session.profile
    items = door.activity.of(own)
    names = {profile.id: profile.name for profile in door.household.people.all()}
    others = [
        {**item, "profile": names.get(item["profile"], "")}
        for item in door.activity.failures()
        if item["profile"] != own
    ]
    return {"items": items, "others": others if exchange.app.is_owner else []}  # fmt: skip


def post_forget_activity(exchange: Exchange) -> dict[str, Any]:
    exchange.door.activity.forget(exchange.session.profile)
    return {}


def post_end_session(exchange: Exchange) -> dict[str, Any]:
    if not exchange.door.end_session(exchange.text("id"), exchange.session.profile):
        raise Problem("That device is already logged out.", status=404)
    return {}


ENDPOINTS = (
    Endpoint("GET", "/api/session", get_session, public=True),
    Endpoint("POST", "/api/setup", post_setup, public=True),
    Endpoint("POST", "/api/setup/link", post_setup_link, public=True),
    Endpoint("POST", "/api/login", post_login, public=True),
    Endpoint("POST", "/api/join", post_join, public=True),
    Endpoint("POST", "/api/language", post_language),
    Endpoint("POST", "/api/password", post_password),
    Endpoint("POST", "/api/password/reset", post_reset, public=True),
    Endpoint("POST", "/api/password/reset/link", post_reset_link, public=True),
    Endpoint("POST", "/api/pair", post_pair, public=True),
    Endpoint("POST", "/api/pairing", post_pairing),
    Endpoint("POST", "/api/pairing/cancel", post_cancel_pairing),
    Endpoint("POST", "/api/logout", post_logout),
    Endpoint("POST", "/api/logout-all", post_logout_all),
    Endpoint("GET", "/api/sessions", get_sessions),
    Endpoint("POST", "/api/sessions/end", post_end_session),
    Endpoint("GET", "/api/activity", get_activity),
    Endpoint("POST", "/api/activity/forget", post_forget_activity),
)
