# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Small files that look like language models, and a program that behaves like llama-server."""

from __future__ import annotations

import json
import struct
from collections.abc import Callable
from pathlib import Path
from typing import Any

from veil.core.job import Stopped
from veil.core.language.gguf import MAGIC

TEXT, NUMBER, LIST = 8, 4, 9

# It takes the same options, writes the same lines, and ends when its input does.
SERVER = '''
import json, os, sys, threading, time
from http.server import BaseHTTPRequestHandler, HTTPServer
from socketserver import TCPServer
options = sys.argv[1:]
threading.Thread(target=lambda: (sys.stdin.buffer.read(), os._exit(0)), daemon=True).start()
model = open(options[options.index("-m") + 1], "rb").read()
if b"does not start" in model:
    sys.exit(1)
card = "none" not in options[options.index("--device") + 1]
if card and (b"card fails" in model or (b"fills the card" in model and "-ngl" in options)):
    sys.exit(1)
late = b"tells late" in model  # Two channels have no common order, so this line can arrive last.
if card and not late:
    print("load_tensors: offloaded 2/3 layers to GPU", file=sys.stderr, flush=True)
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args): pass
    def do_POST(self):
        question = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.headers.get("Authorization") != "Bearer " + os.environ["LLAMA_API_KEY"]:
            self.send_response(401); self.end_headers(); return
        if "end now" in json.dumps(question):
            os._exit(3)
        if card and b"card ends" in model:
            os._exit(4)
        told = {"options": options, "pid": os.getpid(), "question": question, "home": os.environ.get("HOME", "")}
        self.send_response(200); self.send_header("Content-Type", "text/event-stream"); self.end_headers()
        self.wfile.write(b"data: " + json.dumps({"choices": [{"delta": {"content": json.dumps(told)}, "finish_reason": "stop"}]}).encode() + b"\\n\\ndata: [DONE]\\n\\n")
class Server(HTTPServer):
    def server_bind(self):  # Without looking up the name of this computer, which takes very long on some Macs.
        TCPServer.server_bind(self)
server = Server(("127.0.0.1", 0), Handler)
print('cmd_child_to_router:state:' + json.dumps({"payload": {"stages": ["a", "b"], "current": "b", "value": 0.5}}), flush=True)
print(f"main: server is listening on http://127.0.0.1:{server.server_address[1]}", flush=True)
if card and late:
    time.sleep(0.4)
    print("load_tensors: offloaded 2/3 layers to GPU", file=sys.stderr, flush=True)
server.serve_forever()
'''  # fmt: skip


def words(text: str) -> bytes:
    data = text.encode()
    return struct.pack("<Q", len(data)) + data


def fact(name: str, value: str | int) -> bytes:
    if isinstance(value, str):
        return words(name) + struct.pack("<I", TEXT) + words(value)
    return words(name) + struct.pack("<II", NUMBER, value)


def model(*more: bytes, kind: str = "qwen3", **facts: str | int) -> bytes:
    """The beginning of a model, and a few bytes instead of its numbers."""
    usual: dict[str, str | int] = {
        "general.architecture": kind, "general.name": "Tiny", f"{kind}.context_length": 40960, f"{kind}.block_count": 2,
        f"{kind}.embedding_length": 64, f"{kind}.attention.head_count": 4, **{name.replace("__", "."): value for name, value in facts.items()},
    }  # fmt: skip
    found = [*(fact(name, value) for name, value in usual.items()), *more]
    return MAGIC + struct.pack("<IQQ", 3, 0, len(found)) + b"".join(found) + b"numbers"


def eye() -> bytes:
    return model(kind="clip")


def put(folder: Path, number: int = 1, data: bytes | None = None, sees: bool = False, **about: Any) -> str:
    """A model that the owner has downloaded."""
    model_id = f"own-{number:016x}"
    place = folder / model_id
    place.mkdir(parents=True)
    (place / "part-1.gguf").write_bytes(data or model())
    if sees:
        (place / "eye.gguf").write_bytes(eye())
    told = {
        "name": f"Model {number}", "quant": "Q4_K_M", "licence": "apache-2.0", "home": "https://huggingface.co/a/b", "files": ["part-1.gguf"],
        "eye": "eye.gguf" if sees else "", "checked": True, "size": sum(path.stat().st_size for path in place.iterdir()), **about,
    }  # fmt: skip
    (place / "model.json").write_text(json.dumps(told))
    return model_id


class Task:
    """What a running job is for the engine."""

    def __init__(self) -> None:
        self.stops: list[Callable[[], None]] = []
        self.stopping = False
        self.told: list[dict[str, Any]] = []

    def check(self) -> None:
        if self.stopping:
            raise Stopped("by the test")

    def on_stop(self, call: Callable[[], None]) -> Callable[[], None]:
        self.stops.append(call)
        return lambda: self.stops.remove(call) if call in self.stops else None

    def progress(self, **told: Any) -> None:
        self.told.append(told)

    def stop(self) -> None:
        self.stopping = True
        for call in list(self.stops):
            call()
