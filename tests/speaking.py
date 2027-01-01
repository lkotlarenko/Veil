# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A small program that speaks like a language model, on this computer."""

from __future__ import annotations

import json
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler
from typing import Any

from tests.local_server import LocalServer
from veil.app import Application
from veil.security.outbound import OutboundClient
from veil.security.service_client import ServiceClient

Script = Callable[[dict[str, Any]], "list[Any]"]


def says(*pieces: str | threading.Event, thought: str = "", end: str = "stop") -> list[Any]:
    """The pieces of an answer as they come over the wire."""
    first = [{"choices": [{"delta": {"reasoning_content": thought}}]}] if thought else []
    return [*first, *(piece if isinstance(piece, threading.Event) else {"choices": [{"delta": {"content": piece}}]} for piece in pieces), {"choices": [{"delta": {}, "finish_reason": end}]},
            {"choices": [], "usage": {"prompt_tokens": 12, "completion_tokens": len(pieces)}}]  # fmt: skip


def uses(*calls: tuple[str, Any], thought: str = "", text: str = "") -> list[Any]:
    """A model that learned tools wants to use some. Arguments that are a text go out as they are."""
    first = says(*([text] if text else []), thought=thought)[:-2]
    return [*first, *(
        {"choices": [{"delta": {"tool_calls": [{"index": at, **({"id": f"id{at}{name}"[:20], "type": "function"} if not part else {}), "function": {**({"name": name} if not part else {}), "arguments": piece}}]}}]}
        for at, (name, given) in enumerate(calls) for part, piece in enumerate(_halves(given if isinstance(given, str) else json.dumps(given)))
    ), {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]}]  # fmt: skip


def _halves(text: str) -> tuple[str, str]:
    return text[: len(text) // 2], text[len(text) // 2 :]


class Mouth:
    """``answers`` gets every question, and returns what ``says`` makes, or a status with an error. An event among the pieces waits."""

    def __init__(self) -> None:
        self.answers: Script = lambda question: says("Hello", " there.")
        self.asked: list[dict[str, Any]] = []
        self.headers: list[dict[str, str]] = []
        self.models = ["small", "large"]
        self.port = 0
        self.left = threading.Event()  # Somebody hung up in the middle.

    @property
    def address(self) -> str:
        return f"http://127.0.0.1:{self.port}/v1"

    def connect(self, app: Application, name: str = "My program", model: str = "small", key: str = "") -> str:
        """Make it a service of this Veil, and return its id."""
        app.services.client = ServiceClient(OutboundClient(), app.is_veil)  # Not the web of the tests.
        return app.services.save("chat", name, {"url": self.address, "here": True, "model": model, "key": key})  # fmt: skip


@contextmanager
def open_mouth() -> Iterator[Mouth]:
    mouth = Mouth()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args: Any) -> None:
            pass

        def _send(self, status: int, data: Any) -> None:
            body = json.dumps(data).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            self._send(200, {"data": [{"id": name} for name in mouth.models]})

        def do_POST(self) -> None:
            question = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            mouth.asked.append(question)
            mouth.headers.append({name.lower(): value for name, value in self.headers.items()})
            answer = mouth.answers(question)
            if isinstance(answer, tuple):
                self._send(*answer)
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            try:
                for piece in answer:
                    if isinstance(piece, threading.Event):
                        piece.wait(20)
                        continue
                    self.wfile.write(f"data: {json.dumps(piece)}\n\n".encode())
                    self.wfile.flush()
                self.wfile.write(b"data: [DONE]\n\n")
            except OSError:
                mouth.left.set()

    server = LocalServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    mouth.port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    try:
        yield mouth
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
