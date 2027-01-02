# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Serves the files of the page. They contain nothing private.

The page of an addon by other people is a frame at an address with a secret name. The browser gives it an origin of
its own, without cookies or storage, and it may only load what is below its own address. See docs/ADDON_SDK.md.
"""

from __future__ import annotations

import html
import json
from collections.abc import Mapping
from pathlib import Path

from starlette.responses import Response

from veil import __version__
from veil.core.described import Frame
from veil.core.errors import Problem
from veil.core.i18n import N, language, page_words, t
from veil.security.paths import resolve_inside

STATIC = Path(__file__).resolve().parent / "static"
STATIC_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".webmanifest": "application/manifest+json",
}
PAGE_POLICY = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' blob: data:; "
    "media-src 'self' blob:; connect-src 'self' blob:; manifest-src 'self'; base-uri 'none'; "
    "form-action 'self'; frame-ancestors 'none'; frame-src 'self'; object-src 'none'"
)
# The helper of the browser may only ask Veil itself. It has no page, so it needs nothing else.
HELPER_POLICY = "default-src 'none'; connect-src 'self'"
# What works next to the page of an addon only loads its own parts and words. Firefox refuses them without this.
WORKER_POLICY = "default-src 'none'; script-src 'self'; frame-ancestors 'none'"
NOTHING_ALLOWED = "camera=(), microphone=(), geolocation=(), usb=(), fullscreen=(self)"
# Only Veil's own page may ask for the microphone, for recordings in Notes. Pages of addons by others are frames without
# this right: they come from an origin of their own, nobody passes it on to them, and their own answer forbids it.
PAGE_ALLOWED = NOTHING_ALLOWED.replace("microphone=()", "microphone=(self)")
# What the page of an addon may use of Veil's own files.
SHARED_FOLDERS = ("components", "guest", "input", "kit")
SHARED_FILES = ("base.css", "tokens.css")
FRAME_HEADERS = {
    "cache-control": "no-store",
    "x-dns-prefetch-control": "off",
    "x-frame-options": "SAMEORIGIN",
    # The frame has no origin, so even its own files come from somewhere else.
    "access-control-allow-origin": "*",
    "cross-origin-resource-policy": "cross-origin",
}


_ABOUT = N("Your own media toolbox")
# What somebody sees who uses Veil as an app while it cannot be reached, see static/worker.js.
_AWAY = {
    b"__VEIL_AWAY__": N("Veil cannot be reached"),
    b"__VEIL_AWAY_WHY__": N(
        "Open Veil on the computer where it is installed. A phone has to be in the same Wi-Fi."
    ),
    b"__VEIL_AGAIN__": N("Try again"),
    b"__VEIL_PASS_WHY__": N(
        "Does Veil work on its computer, and only this device cannot reach it? Then your browser may have to confirm the connection once more."
    ),
    b"__VEIL_PASS__": N("Confirm the connection"),
    b"__VEIL_ABOUT__": _ABOUT,
}


def frame_policy(address: str) -> str:
    """Allow nothing but the files below this address. ``sandbox`` holds even if somebody opens it without the frame."""
    return (
        f"default-src 'none'; script-src {address}; style-src {address}; img-src {address} blob: data:; "
        f"media-src {address} blob: data:; font-src {address}; connect-src 'none'; form-action 'none'; "
        "base-uri 'none'; frame-ancestors 'self'; sandbox allow-scripts; webrtc 'block'"
    )


def words_response(name: str, query: str) -> Response:
    """Return the translations for a part of the page, such as ``es/home.js``. Without them, the page stays in English."""
    wanted, _, part = name.removesuffix(".js").partition("/")
    body = page_words(wanted, part) if name.endswith(".js") else None
    if body is None:
        raise Problem("Not found.", status=404)
    return Response(body, headers={"cache-control": _keep(query)}, media_type=STATIC_TYPES[".js"])


def _keep(query: str) -> str:
    versioned = f"v={__version__}" in query.split("&")
    return "public, max-age=31536000, immutable" if versioned else "no-cache"


def frame_response(path: str, base: str, frames: Mapping[str, Frame]) -> Response:
    """Return a file for the page of an addon by others, below ``/guests/<token>/``. ``base`` is how the browser reached Veil."""
    _, _, token, *rest = path.split("/", 3)
    relative, frame = "".join(rest), frames.get(token)
    if frame is None:
        raise Problem("Not found.", status=404)
    if relative.startswith("addon/"):
        found = frame.read(relative.removeprefix("addon/"))
        if found is None:
            raise Problem("Not found.", status=404)
        body, content_type = found
    elif relative.startswith("veil/words/") and relative.endswith("/addon.js"):
        body, content_type = frame.words(language()), STATIC_TYPES[".js"]
    elif relative.startswith("veil/words/"):
        words = words_response(relative.removeprefix("veil/words/"), "")
        body, content_type = bytes(words.body), STATIC_TYPES[".js"]
    else:
        name = "guest/frame.html" if not relative else relative.removeprefix("veil/")
        file = resolve_inside(STATIC, name)
        shared = name in SHARED_FILES or name.split("/")[0] in SHARED_FOLDERS
        if file is None or not shared or file.suffix not in STATIC_TYPES or (relative and name == relative):
            raise Problem("Not found.", status=404)
        body, content_type = file.read_bytes(), STATIC_TYPES[file.suffix]
        if file.suffix == ".html":
            body = body.replace(b"__VEIL_LANGUAGE__", language().encode("ascii"))
    # An address in brackets cannot be written in a policy.
    address = "'self'" if "[" in base else f"{base}/guests/{token}/"
    headers = {**FRAME_HEADERS, "content-security-policy": frame_policy(address)}
    return Response(body, headers=headers, media_type=content_type)


def page_response(path: str, query: str, addons: Mapping[str, Path]) -> Response:
    """Return a file of the shell, or of an addon below ``/addons/<id>/``."""
    folder, relative = STATIC, "index.html" if path in {"", "/"} else path.removeprefix("/")
    if relative.startswith("addons/"):
        _, addon, relative = (*relative.split("/", 2), "")[:3]
        if addon not in addons:
            raise Problem("Not found.", status=404)
        folder = addons[addon]
    file = resolve_inside(folder, relative)
    content_type = STATIC_TYPES.get(file.suffix) if file else None
    if file is None or content_type is None:
        raise Problem("Not found.", status=404)
    body = file.read_bytes()
    is_page = file.suffix == ".html"
    if is_page:
        body = body.replace(b"__VEIL_VERSION__", __version__.encode("ascii"))
        body = body.replace(b"__VEIL_LANGUAGE__", language().encode("ascii"))
        body = body.replace(
            b"__VEIL_NEEDS_SCRIPTS__",
            html.escape(t("Veil needs JavaScript. Please allow it for this page.")).encode(),
        )
        for mark, text in _AWAY.items():
            body = body.replace(mark, html.escape(t(text)).encode())
    elif relative == "manifest.webmanifest":
        about = json.dumps(t(_ABOUT), ensure_ascii=False).encode()
        body = body.replace(b'"en"', json.dumps(language()).encode()).replace(
            json.dumps(_ABOUT).encode(), about
        )
    headers = {"cache-control": "no-cache" if is_page or relative == "manifest.webmanifest" else _keep(query)}
    if is_page:
        headers["content-security-policy"] = PAGE_POLICY
    elif relative == "worker.js":
        headers["content-security-policy"] = HELPER_POLICY if folder is STATIC else WORKER_POLICY
    if folder is STATIC and relative == "index.html":
        headers["permissions-policy"] = PAGE_ALLOWED
    return Response(body, headers=headers, media_type=content_type)
