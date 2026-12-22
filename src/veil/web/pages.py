# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Serves the files of the page. They contain nothing private."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from starlette.responses import Response

from veil import __version__
from veil.core.errors import Problem
from veil.security.paths import resolve_inside

STATIC = Path(__file__).resolve().parent / "static"
STATIC_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".webmanifest": "application/manifest+json",
}
PAGE_POLICY = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' blob: data:; "
    "media-src 'self' blob:; connect-src 'self' blob:; manifest-src 'self'; base-uri 'none'; "
    "form-action 'self'; frame-ancestors 'none'; object-src 'none'"
)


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
    versioned = f"v={__version__}" in query.split("&") and not is_page
    headers = {"cache-control": "public, max-age=31536000, immutable" if versioned else "no-cache"}
    if is_page:
        headers["content-security-policy"] = PAGE_POLICY
    return Response(body, headers=headers, media_type=content_type)
