# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Example sources and fake pages. All hosts use the reserved .example domain."""

from __future__ import annotations

from typing import Any
from urllib.parse import parse_qs, urlsplit

from veil_media.source import SourceClient, SourceDefinition

SOURCES: dict[str, Any] = {
    "local": {"alias": "Local Files", "local_path": "", "local_password": ""},
    # Listing pages are parsed from HTML.
    "gallery": {
        "alias": "Gallery",
        "source_url": "https://gallery.example/index.php?page=post&s=list&tags=all",
        "source_img_path": "https://img.gallery.example/gallery//images/",
    },
    # Post API without credentials (XML).
    "openapi": {
        "alias": "Open API",
        "source_url": "https://open.example/index.php?page=post&s=list&tags=all",
        "source_img_path": "https://open.example//images/",
        "api": "dapi",
    },
    # Post API with credentials (JSON). No "api" field: this is the 0.9.24 format.
    "keyed": {
        "alias": "Keyed API",
        "source_url": "https://keyed.example/index.php?page=post&s=list&tags=all",
        "source_img_path": "https://cdn.keyed.example//images/",
        "user_id": "1234567",
        "api_key": "test-key",
    },
}

GALLERY_THUMB = "https://thumbs.gallery.example/gallery/thumbnails//105/thumbnail_abc123.jpg?119121"
OPEN_THUMB = "//open.example/thumbnails/2601/thumbnail_def456.jpg?28593006"
KEYED_THUMB = "https://cdn.keyed.example/thumbnails/1351/thumbnail_aaa111.jpg?18725463"


def definition(source_id: str) -> SourceDefinition:
    return SourceDefinition.from_dict(source_id, SOURCES[source_id])


def make_client(source_id: str) -> SourceClient:
    client = SourceClient(definition(source_id), min_interval=0)
    client.min_interval = 0
    return client


def thumb_html(post_id: int, thumb: str, title: str = "tag_a tag_b score:0 rating:Safe") -> str:
    return (
        f'<span class="thumb"><a id="p{post_id}" href="index.php?page=post&amp;s=view&amp;id={post_id}">'
        f'<img src="{thumb}" title="{title}"></a></span>'
    )


def page_offset(url: str) -> int:
    return int(parse_qs(urlsplit(url).query).get("pid", ["0"])[0])


def open_api_page(url: str, total: int, first_id: int = 900000) -> bytes:
    """One XML page of 20 posts out of ``total``."""
    start = page_offset(url) * 20
    rows = [
        f'<post id="{first_id + n}" file_url="https://open.example//images/2601/{n:040x}.jpg"'
        f' preview_url="//open.example/thumbnails/2601/thumbnail_{n:040x}.jpg" tags="tag_{n}" />'
        for n in range(start, min(start + 20, total))
    ]
    return f'<posts count="{total}">{"".join(rows)}</posts>'.encode()
