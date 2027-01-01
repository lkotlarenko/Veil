# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A web server of the tests that starts at once."""

from http.server import ThreadingHTTPServer
from socketserver import TCPServer


class LocalServer(ThreadingHTTPServer):
    def server_bind(self) -> None:
        """Like the original, but without looking up the name of this computer. Some Macs need 35 seconds for that."""
        TCPServer.server_bind(self)
        self.server_name, self.server_port = "localhost", self.server_address[1]
