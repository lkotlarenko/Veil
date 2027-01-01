# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tells requests from this computer apart from those that another program passes on.

Veil trusts this computer a little more than others: only here, somebody can ask for a new password. A program that passes
requests on also sits on this computer, but whoever sent them does not. So a request that was passed on only counts if it
came through the private way that the owner switched on, and then as the device that it really came from. All others are
refused, whatever address they name.
"""

from __future__ import annotations

from ipaddress import ip_address, ip_network

from starlette.datastructures import Headers

from veil.core.errors import Problem

_PASSED_ON = ("x-forwarded-for", "x-forwarded-host", "x-forwarded-proto", "forwarded")
# The program sets this if somebody from the public internet asks. Veil never answers that.
_PUBLIC = "tailscale-funnel-request"
# The addresses that Tailscale gives to devices. Nothing else can come through it.
_DEVICES = (ip_network("100.64.0.0/10"), ip_network("fd7a:115c:a1e0::/48"))


def is_device(address: str) -> bool:
    """Whether an address belongs to a device in a private network of Tailscale."""
    try:
        ip = ip_address(address)
    except ValueError:
        return False
    return any(ip in network for network in _DEVICES)


def was_passed_on(headers: Headers) -> bool:
    return any(name in _PASSED_ON or name.startswith("tailscale-") for name in headers)


def device_of(headers: Headers, host: str) -> str:
    """Return the address of the device that sent a request through the private way, whose own name is ``host``.

    Who the headers say that somebody is does not matter: everybody has to log in to Veil.
    """
    names, senders = headers.getlist("host"), headers.getlist("x-forwarded-for")
    if (
        not host
        or [name.lower() for name in names] != [host]
        or _PUBLIC in headers
        or headers.getlist("x-forwarded-proto") != ["https"]
        or len(senders) != 1
        or not is_device(senders[0])
    ):
        raise Problem("This address does not belong to Veil.", status=403, code="wrong_host")
    return senders[0]
