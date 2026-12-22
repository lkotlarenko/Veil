# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
from __future__ import annotations

import json

import pytest

from tests.helpers import (
    GALLERY_THUMB,
    KEYED_THUMB,
    OPEN_THUMB,
    definition,
    make_client,
    open_api_page,
    thumb_html,
)
from veil.addons.booru.definition import SourceError
from veil.addons.booru.parsers import DapiParser, ListingParser


def parse(source_id: str, html: str) -> ListingParser:
    parser = ListingParser(definition(source_id))
    parser.feed(html)
    parser.finish()
    return parser


@pytest.mark.parametrize(
    ("source_id", "thumb"), [("gallery", GALLERY_THUMB), ("keyed", KEYED_THUMB), ("openapi", OPEN_THUMB)]
)
def test_thumbnail_markup_becomes_an_item(source_id: str, thumb: str) -> None:
    items = parse(source_id, thumb_html(9000, thumb)).items
    assert len(items) == 1
    item = items[0].as_dict()
    assert item["id"] == "9000"
    assert item["source"] == source_id
    assert item["tags"] == ["tag_a", "tag_b"]
    assert item["post_url"] == definition(source_id).post_url("9000")
    assert definition(source_id).is_allowed_media(item["url"])


def test_post_id_falls_back_to_the_anchor_id() -> None:
    html = f'<span class="thumb"><a id="p9001" href="/index.php?page=post&amp;s=view"><img src="{OPEN_THUMB}"></a></span>'
    assert parse("openapi", html).items[0].post_id == "9001"


def links(*offsets: int) -> str:
    return "".join(f'<a href="/index.php?page=post&amp;s=list&amp;pid={n}">{n}</a>' for n in offsets)


def test_page_size_comes_from_the_distance_between_links() -> None:
    assert parse("gallery", links(42, 84)).page_size_hint == 42
    # Later pages show other neighbours. The distance must not change to 180.
    assert parse("gallery", links(180, 200, 220, 240)).page_size_hint == 20
    # One link is a position, not a distance.
    assert parse("gallery", links(240)).page_size_hint is None


def test_xml_api_pages(monkeypatch: pytest.MonkeyPatch) -> None:
    client = make_client("openapi")
    monkeypatch.setattr(client, "_get", lambda url, timeout, dapi=False: open_api_page(url, 60))
    pages = [client.fetch_listing(["cats"], offset) for offset in (0, 20, 40)]
    assert [len(page[0]) for page in pages] == [20, 20, 20]
    assert len({item["id"] for page in pages for item in page[0]}) == 60
    assert {page[1] for page in pages} == {40}
    assert all(page[3] for page in pages), "an API count gives an exact last page"
    client.close()


def test_json_api_page_sends_credentials_from_the_environment_first(monkeypatch: pytest.MonkeyPatch) -> None:
    requested: list[str] = []
    body = {"count": 1, "posts": [{"id": 1900, "preview_url": KEYED_THUMB, "tags": "a b",
                                   "file_url": "https://api-cdn.keyed.example//images/1351/1900.png"}]}  # fmt: skip

    def get(url: str, timeout: float, dapi: bool = False) -> bytes:
        requested.append(url)
        return json.dumps(body).encode()

    client = make_client("keyed")
    monkeypatch.setattr(client, "_get", get)
    monkeypatch.setenv("VEIL_KEYED_USER_ID", "42")
    monkeypatch.setenv("VEIL_KEYED_API_KEY", "env-key")
    item = client.fetch_listing(["cats"], 0)[0][0]
    assert item["url"] == "https://api-cdn.keyed.example//images/1351/1900.png"
    assert "user_id=42&api_key=env-key" in requested[0]
    client.close()


def test_xml_with_a_document_type_is_refused() -> None:
    bomb = b"<!DOCTYPE posts [<!ENTITY a \"aaaa\"><!ENTITY b \"&a;&a;&a;\">]><posts count='1'><post id='1' tags='&b;'/></posts>"
    for body in (bomb, bomb.decode().encode("utf-16")):
        with pytest.raises(SourceError):
            DapiParser(definition("openapi")).parse(body)
