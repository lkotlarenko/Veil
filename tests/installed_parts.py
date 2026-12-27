# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What an installed Veil can only do if its package is complete. Used by tests/installed.py.

A package differs from the source folder in three ways that already broke Veil for real people: the Python files are
inside the program, so their folders may not exist; the helpers are the program itself; and OpenSSL was built on
another system, so it may not know where this one keeps its trusted authorities.
"""

from __future__ import annotations

import http.server
import io
import json
import os
import ssl
import subprocess
import sys
import threading
import time
from contextlib import closing
from pathlib import Path
from typing import Any

from PIL import Image

from tests.helpers import Browser, wait_for
from tests.windows_parts import missing
from veil.core.packaged import PARTS, RUN
from veil.security.tls import CertificateManager

BYTES: dict[str, str | None] = {"Content-Type": "application/octet-stream"}
PATIENCE = 150.0
PICTURES = 12


class Memory(dict[str, str]):
    def set(self, name: str, value: str) -> None:
        self[name] = value


def photo(size: tuple[int, int] = (1200, 900)) -> bytes:
    file = io.BytesIO()
    Image.effect_noise(size, 60).convert("RGB").save(file, "JPEG")
    return file.getvalue()


def is_picture(reply: Any, *, most: int = 0) -> None:
    assert reply.status == 200, reply.body[:300]
    image = Image.open(io.BytesIO(reply.body))
    image.load()
    assert not most or max(image.size) <= most, image.size


def nowhere(base: Path) -> dict[str, str]:
    """Places without any authority, like the ones OpenSSL of Ubuntu has on Arch or Fedora."""
    return {"SSL_CERT_FILE": str(base / "nowhere.pem"), "SSL_CERT_DIR": str(base / "nowhere")}


def previews(browser: Browser, base: Path) -> None:
    """Choose a folder in the Gallery, look at one picture, and prepare the previews of all."""
    folder = base / "Holiday"
    folder.mkdir()
    for number in range(PICTURES):
        (folder / f"{number}.jpg").write_bytes(photo())
    chosen = browser.post("/api/folders", {"address": str(folder)})
    assert chosen.status == 200, chosen.body
    values = {"addon": "gallery", "values": {"folders": [chosen.json["id"]]}}
    assert browser.post("/api/settings", values).status == 200
    gallery = "/api/addons/gallery"

    def shown() -> dict[str, Any]:
        return dict(browser.post(f"{gallery}/browse", {}).json)

    wait_for(lambda: shown()["count"] == PICTURES, PATIENCE)
    listing = shown()["list"]
    items = browser.get(f"{gallery}/items?list={listing}").json["items"]
    is_picture(browser.get(items[0]["thumb"]), most=640)
    job = browser.post(f"{gallery}/prepare").json["job"]["id"]

    def state() -> dict[str, Any]:
        return next(dict(one) for one in browser.get("/api/jobs").json["jobs"] if one["id"] == job)

    wait_for(lambda: state()["state"] not in {"queued", "running", "waiting"}, PATIENCE)
    ended = state()  # Veil may have made some of them already, while nobody asked.
    assert ended["state"] == "succeeded" and ended["done"] <= ended["total"], ended
    assert browser.post(f"{gallery}/prepare").json["job"]["total"] == 0, "nothing is left to do"
    for item in items:
        is_picture(browser.get(item["thumb"]), most=640)


def pasted(browser: Browser) -> None:
    """Paste a picture into Notes, and a photo into Scan."""
    kept = browser.send("POST", "/api/addons/notes/picture?name=Shot.jpg", photo(), BYTES)
    assert kept.status == 200, kept.body
    is_picture(browser.get(f"/api/addons/notes/picture/{kept.json['picture']['id']}"))
    document = browser.post("/api/addons/scan/create", {"name": "Letter"}).json["document"]["id"]
    page = browser.send("POST", f"/api/addons/scan/photo?document={document}", photo(), BYTES)
    assert page.status == 200, page.body
    is_picture(browser.get(page.json["page"]["addresses"]["page"]))
    is_picture(browser.get(page.json["page"]["addresses"]["small"]))


def _ended(browser: Browser, job: str) -> dict[str, Any]:
    def now() -> dict[str, Any]:
        return next(dict(one) for one in browser.get("/api/jobs").json["jobs"] if one["id"] == job)

    wait_for(lambda: now()["state"] not in {"queued", "running", "waiting"}, 600)
    return now()


def subtitles(browser: Browser, base: Path, data: Path, voice: Path, word: str) -> None:
    """Fetch the helper programs with a click, like everybody does, and make subtitles for a video in which somebody speaks.

    On Windows, the workflow first hides what the computers of GitHub have and a new computer does not.
    """
    wanted = ["ffmpeg", "whisper", "whisper-tiny", "llama", "tesseract", "tesseract-eng"]
    for name in wanted:
        for pause in (5, 30, 90, 0):  # The server may be busy for a while.
            started = browser.post("/api/programs/install", {"programs": [name]})
            assert started.status == 200, started.body
            ended = _ended(browser, started.json["job"]["id"])
            if ended["state"] == "succeeded":
                break
            time.sleep(pause)
        assert ended["state"] == "succeeded", (name, ended)
        if sys.platform == "win32" and (data / "programs" / name).is_dir():
            files = {file.name: file.read_bytes() for file in (data / "programs" / name).iterdir() if file.is_file()}  # fmt: skip
            assert not missing(files), name
    folder = base / "Férias em família ☀"  # Libraries often stumble over such names.
    folder.mkdir()
    ffmpeg = data / "programs" / "ffmpeg" / ("ffmpeg.exe" if sys.platform == "win32" else "ffmpeg")
    picture = ("-f", "lavfi", "-i", "testsrc2=duration=30:size=320x240:rate=10")
    command = [str(ffmpeg), "-v", "error", *picture, "-i", str(voice), "-shortest", "-pix_fmt", "yuv420p", str(folder / "São João.mp4")]  # fmt: skip
    subprocess.run(command, check=True, timeout=PATIENCE)
    chosen = browser.post("/api/folders", {"address": str(folder)})
    assert chosen.status == 200, chosen.body
    values = {"addon": "gallery", "values": {"folders": [chosen.json["id"]]}}
    assert browser.post("/api/settings", values).status == 200
    gallery = "/api/addons/gallery"

    def shown() -> list[dict[str, Any]]:
        listing = browser.post(f"{gallery}/browse", {}).json["list"]
        return list(browser.get(f"{gallery}/items?list={listing}").json["items"])

    wait_for(lambda: [item["name"] for item in shown()] == ["São João.mp4"], PATIENCE)
    video = shown()[0]["id"]
    speech, film = "/api/addons/editor/speech", f"gallery:{video}"
    choice = {"files": [film], "model": "whisper-tiny", "language": "en"}
    started = browser.post(f"{speech}/start", choice)
    assert started.status == 200, started.body
    ended = _ended(browser, started.json["job"]["id"])
    assert ended["state"] == "succeeded", ended
    lines = browser.post(f"{speech}/lines", {"file": film}).json["lines"]
    assert word in " ".join(text for _, _, text in lines).casefold(), lines
    assert all(0 <= start < end <= 31_000 for start, end, _ in lines), lines


def helpers(program: Path) -> None:
    """Start every helper the way Veil does. Without a task it ends, but everything it needs must be there."""
    for name in PARTS:
        done = subprocess.run(
            [program, RUN, name, "1073741824"], input=b"", capture_output=True, timeout=PATIENCE, cwd=program.parent
        )  # fmt: skip
        said = done.stderr.decode("utf-8", "replace")
        assert "ModuleNotFoundError" not in said and "ImportError" not in said, (name, said)


def websites(program: Path, base: Path) -> None:
    """Whether real authorities are known, and whether a wrong name or an unknown authority is refused."""
    folder = base / "website"
    folder.mkdir()
    manager = CertificateManager(Memory(), folder, lambda: ["site.internal"])  # type: ignore[arg-type]

    class Page(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(204)
            self.end_headers()

        def log_message(self, format: str, *args: object) -> None:
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page)
    server.socket = manager.context("127.0.0.1").wrap_socket(server.socket, server_side=True)
    (folder / "authority.pem").write_bytes(manager.authority_pem())
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def ask(name: str, places: dict[str, str]) -> dict[str, Any]:
        command = [str(program), RUN, "veil.security.trust_check", name, "127.0.0.1", str(server.server_port)]
        done = subprocess.run(
            command, env={**os.environ, **places}, capture_output=True, timeout=PATIENCE, check=True
        )
        return dict(json.loads(done.stdout))

    with closing(server.socket):
        for places in ({}, nowhere(base)):
            found = ask("site.internal", places)
            assert found["authorities"] > 50 and found["file"], (places, found)
            assert "not valid" in found["problem"], "an unknown authority is never trusted"
        known = {**nowhere(base), "SSL_CERT_FILE": str(folder / "authority.pem")}
        assert ask("site.internal", known).get("status") == 204
        assert "not valid" in ask("other.internal", known)["problem"]
        server.shutdown()


def phone(browser: Browser) -> None:
    """Let another device in: over the network, with the certificate that it was told to trust."""
    opened = browser.post("/api/network", {"enabled": True})
    assert opened.status == 200 and opened.json["address"].startswith("https://"), opened.body
    host, _, port = opened.json["address"].removeprefix("https://").strip("/").rpartition(":")
    assert int(port) == browser.port
    offer = browser.post("/api/pairing").json
    assert offer["address"] == opened.json["address"] and offer["qr"]["size"] >= 21
    trusted = ssl.create_default_context(cadata=browser.get("/api/certificate").body.decode("ascii"))
    other = Browser(int(port), trusted, host)
    assert other.get("/api/health").json == {"ok": True}
    paired = other.post("/api/pair", {"code": offer["code"]})
    assert paired.status == 200, paired.body
    assert other.get("/api/addons").status == 200
    assert browser.post("/api/network", {"enabled": False}).status == 200
