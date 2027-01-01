# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Helpers for tests of captions: a model that only pretends to look, and a small service that describes pictures."""

from __future__ import annotations

import contextlib
import json
import socket
import threading
from collections.abc import Callable, Sequence
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import Any

import pytest

from tests.local_server import LocalServer
from veil.core.captions.engine import Engine
from veil.core.captions.translator import Translators
from veil.core.captions.words import FULL, SHORT, TAGS, Wish
from veil.core.job import Job
from veil.security.outbound import OutboundClient
from veil.security.service_client import ServiceClient

MODEL = {"id": "llama-small", "name": "Usual", "help": "Good for most pictures.", "here": True}
KEY = "test-api-key"  # Only for the server in this file.
VALUES = {"url": "http://studio.local:11434/v1", "model": "eyes", "key": KEY, "home": True, "plain": True}
SAID = {SHORT: "A red square on white paper.", FULL: "A red square lies on white paper. Nothing is written on it.", TAGS: "square, red, paper"}  # fmt: skip

SAID_BOTH = '{"caption": "A \\"red\\" square.", "tags": ["square", "red", "paper"]}'


class Eyes:
    """What the pretended model was asked. ``say`` is its answer, and ``before`` runs while it looks."""

    def __init__(self) -> None:
        self.asked: list[tuple[Wish, bytes]] = []
        self.opened: list[str] = []
        self.say: Callable[[Wish], str] = lambda wish: SAID_BOTH if wish.both else SAID[wish.style]
        self.before: Callable[[Job], None] = lambda job: None

    def look(self, job: Job, picture: Path, wish: Wish) -> str:
        self.asked.append((wish, picture.read_bytes()))
        self.before(job)
        return self.say(wish)


def pretend(patch: pytest.MonkeyPatch) -> Eyes:
    """Let every Veil believe that a model is set up."""
    eyes = Eyes()

    def open_(self: Engine, model: str) -> Any:
        eyes.opened.append(model)
        return eyes.look

    patch.setattr(Engine, "models", lambda self: [MODEL])
    patch.setattr(Engine, "open", open_)
    return eyes


TRANSLATOR = {"id": "llama-translate", "name": "Translation", "help": "", "here": True}


class Tongue:
    """What the pretended translator was asked. ``say`` is its answer to one line."""

    def __init__(self) -> None:
        self.asked: list[tuple[list[str], str]] = []
        self.say: Callable[[str, str], str] = lambda line, to: f"{line} ({to})"

    def translate(self, job: Job, lines: Sequence[str], to: str, tell: Callable[[float], None]) -> list[str]:
        self.asked.append((list(lines), to))
        tell(0.5)
        job.check()
        return [self.say(line, to) for line in lines]


def pretend_translator(patch: pytest.MonkeyPatch) -> Tongue:
    """Let every Veil believe that a model for translating is set up."""
    tongue = Tongue()
    patch.setattr(Translators, "models", lambda self: [TRANSLATOR])
    patch.setattr(Translators, "open", lambda self, model: tongue.translate)
    return tongue


class VisionServer:
    """Speaks a little of the language of OpenAI. ``answer`` may be anything, also nonsense."""

    def __init__(self) -> None:
        self.asked: list[tuple[str, str, dict[str, str], Any]] = []
        self.status = 200
        self.models: Any = {"data": [{"id": "eyes"}, {"id": "other"}]}
        self.answer: Any = {"choices": [{"message": {"content": "A red square."}}]}
        self.wait = threading.Event()
        self.wait.set()
        self.address = ["192.168.7.20"]
        server = self

        class Site(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def handle_any(self) -> None:
                self.close_connection = True
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                server.asked.append((self.command, self.path, dict(self.headers.items()), json.loads(body) if body else None))  # fmt: skip
                server.wait.wait(20)
                answer = server.models if self.path.endswith("/models") else server.answer
                data = answer if isinstance(answer, bytes) else json.dumps(answer).encode()
                with contextlib.suppress(OSError):
                    self.send_response(server.status)
                    self.send_header("Content-Length", str(len(data)))
                    self.send_header("Location", "http://127.0.0.1/")
                    self.end_headers()
                    self.wfile.write(data)

            do_GET = do_POST = handle_any

            def log_message(self, format: str, *args: Any) -> None:
                """Tests are quiet."""

        self._server = LocalServer(("127.0.0.1", 0), Site)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    def connect(self, address: str, timeout: float, port: int = 443) -> socket.socket:
        return socket.create_connection(("127.0.0.1", self._server.server_address[1]), timeout)

    def client(self, own: Callable[[str, int], bool] = lambda address, port: False) -> ServiceClient:
        outbound = OutboundClient(
            lambda host: self.address, self.connect, lambda connection, host: connection
        )
        return ServiceClient(outbound, own)

    def close(self) -> None:
        self.wait.set()
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(5)
