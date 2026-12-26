# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Says whether this copy of Veil can check the certificates of websites. The tests of the installers ask it.

``NAME ADDRESS PORT`` also opens one connection to that address, which has to prove that it is NAME.
"""

from __future__ import annotations

import json
import socket
import sys
import time

from veil.security.outbound import OutboundClient, OutboundError
from veil.security.trust import authority_file, client_context

PATIENCE = 10.0


def check(arguments: list[str]) -> dict[str, object]:
    found: dict[str, object] = {
        "authorities": len(client_context().get_ca_certs()), "file": authority_file().is_file(),
    }  # fmt: skip
    if len(arguments) == 3:
        name, address, port = arguments
        until = time.monotonic() + PATIENCE
        try:
            connection = socket.create_connection((address, int(port)), PATIENCE)
            with OutboundClient().talk(
                connection, f"https://{name}/", name, "GET", b"", {}, PATIENCE, until, until, 65536
            ) as answer:
                found["status"] = answer.status
        except OutboundError as exc:
            found["problem"] = str(exc)
    return found


if __name__ == "__main__":
    print(json.dumps(check(sys.argv[1:])))
