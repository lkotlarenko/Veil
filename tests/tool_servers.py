# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A small server with tools on this computer, which speaks the new or the old version of the Model Context Protocol."""

from __future__ import annotations

import json
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler
from typing import Any

from tests.local_server import LocalServer

WEATHER = {"name": "weather", "title": "Look at the weather", "description": "The weather of a city.",
           "inputSchema": {"type": "object", "properties": {"city": {"type": "string", "x-mcp-header": "City"}}, "required": ["city"]}}  # fmt: skip


class ToolServer:
    def __init__(self, old: bool, stream: bool) -> None:
        self.old, self.stream = old, stream
        self.tools: list[Any] = [WEATHER]
        self.answer: Callable[[dict[str, Any]], dict[str, Any]] = lambda given: {"content": [{"type": "text", "text": f"Sunny in {given.get('city')}"}]}  # fmt: skip
        self.asked: list[tuple[str, dict[str, Any], dict[str, str]]] = []
        self.sessions: list[str] = []
        self.status = 0
        self.port = 0

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/mcp"

    def called(self) -> list[str]:
        return [name for name, _, _ in self.asked]

    def reply(self, message: dict[str, Any], headers: dict[str, str]) -> tuple[int, dict[str, str], Any]:
        method, params = message["method"], message["params"]
        self.asked.append((method, params, headers))
        number = {"jsonrpc": "2.0", "id": message.get("id")}
        if self.status:
            return self.status, {"Location": "http://127.0.0.1:1/"}, {}
        if self.old:
            if method == "initialize":
                self.sessions.append(f"session-{len(self.sessions)}")
                return 200, {"Mcp-Session-Id": self.sessions[-1]}, {**number, "result": {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}}}  # fmt: skip
            if not self.sessions:
                return 400, {}, {**number, "error": {"code": -32600, "message": "No session"}}
            if headers.get("mcp-session-id") != self.sessions[-1]:
                return 404, {}, {}
        elif headers.get("mcp-method") != method or params["_meta"]["io.modelcontextprotocol/protocolVersion"] != headers["mcp-protocol-version"]:  # fmt: skip
            return 400, {}, {**number, "error": {"code": -32020, "message": "Headers do not fit"}}
        if "id" not in message:
            return 202, {}, None
        if method == "tools/list":
            at = int(params.get("cursor") or 0)
            more = {"nextCursor": str(at + 1)} if at + 1 < len(self.tools) else {}
            return 200, {}, {**number, "result": {"tools": self.tools[at : at + 1], **more}}
        return 200, {}, {**number, "result": self.answer(params["arguments"])}


@contextmanager
def open_tools(old: bool = False, stream: bool = False) -> Iterator[ToolServer]:
    tools = ToolServer(old, stream)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args: Any) -> None:
            pass

        def do_POST(self) -> None:
            message = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            status, headers, told = tools.reply(message, {name.lower(): value for name, value in self.headers.items()})  # fmt: skip
            body = b"" if told is None else json.dumps(told).encode()
            stream = tools.stream and status == 200
            if stream:
                # A question in between, which nobody has to answer.
                body = b': hello\n\ndata: {"jsonrpc": "2.0", "id": 1, "method": "sampling/createMessage", "params": {}}\r\n\r\ndata: ' + body + b"\n\n"  # fmt: skip
            self.send_response(status)
            for name, value in headers.items():
                self.send_header(name, value)
            self.send_header("Content-Type", "text/event-stream" if stream else "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = LocalServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    tools.port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    try:
        yield tools
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
