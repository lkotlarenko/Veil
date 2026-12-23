# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
from __future__ import annotations

import json
import time
from urllib.parse import urlsplit

import pytest

from tests.helpers import (
    GALLERY_THUMB,
    KEYED_THUMB,
    OPEN_THUMB,
    SOURCES,
    definition,
    make_client,
    open_api_page,
    thumb_html,
)
from veil.addons.booru.adapters import ADAPTERS, adapter_for
from veil.addons.booru.adapters.base import rating_from
from veil.addons.booru.adapters.dapi import DapiParser
from veil.addons.booru.adapters.listing import ListingParser
from veil.addons.booru.definition import SourceDefinition, SourceError
from veil.addons.booru.discovery import find_picture, site_name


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
    monkeypatch.setattr(client, "_get", lambda url, timeout, accept="": open_api_page(url, 60))
    pages = [client.fetch_listing(["cats"], offset) for offset in (0, 20, 40)]
    assert [len(page.posts) for page in pages] == [20, 20, 20]
    assert len({item["id"] for page in pages for item in page.posts}) == 60
    assert {page.last for page in pages} == {40}
    assert all(page.exact for page in pages), "an API count gives an exact last page"
    client.close()


def test_json_api_page_sends_credentials_from_the_environment_first(monkeypatch: pytest.MonkeyPatch) -> None:
    requested: list[str] = []
    body = {"count": 1, "posts": [{"id": 1900, "preview_url": KEYED_THUMB, "tags": "a b",
                                   "file_url": "https://api-cdn.keyed.example//images/1351/1900.png"}]}  # fmt: skip

    def get(url: str, timeout: float, accept: str = "") -> bytes:
        requested.append(url)
        return json.dumps(body).encode()

    client = make_client("keyed")
    monkeypatch.setattr(client, "_get", get)
    monkeypatch.setenv("VEIL_KEYED_USER_ID", "42")
    monkeypatch.setenv("VEIL_KEYED_API_KEY", "env-key")
    item = client.fetch_listing(["cats"], 0).posts[0]
    assert item["url"] == "https://api-cdn.keyed.example//images/1351/1900.png"
    assert "user_id=42&api_key=env-key" in requested[0]
    client.close()


@pytest.mark.parametrize("piece", ["<a ", "<!--", "<title", "<img src='x", "</span ", "<span class=thumb>"])
def test_hostile_pages_are_read_quickly(piece: str) -> None:
    """The reader of older Python versions needs hours for some of these."""
    page = piece * (1_000_000 // len(piece))
    started = time.monotonic()
    assert parse("openapi", page).items == []
    assert find_picture(page) == ""
    assert site_name(page, "my_site") == "My Site"
    assert time.monotonic() - started < 10


def test_xml_with_a_document_type_is_refused() -> None:
    bomb = b"<!DOCTYPE posts [<!ENTITY a \"aaaa\"><!ENTITY b \"&a;&a;&a;\">]><posts count='1'><post id='1' tags='&b;'/></posts>"
    for body in (bomb, bomb.decode().encode("utf-16")):
        with pytest.raises(SourceError):
            DapiParser(definition("openapi")).parse(body)


@pytest.mark.parametrize("kind", sorted(ADAPTERS))
def test_every_adapter_stays_with_its_source_and_survives_nonsense(kind: str) -> None:
    source = SourceDefinition.from_dict("any", {**SOURCES["openapi"], "api": kind})
    adapter = adapter_for(source)
    host = urlsplit(adapter.address(["../x", "a&b=c#d"], -5)).hostname or ""
    assert source.trusts_host(host)
    for body in (b"", b"<html></html>", b"{}", b"[]", b"null", b'{"post": 5}', b"\xff\xfe\x00", b"<posts/>"):
        try:
            assert adapter.read(body).posts == []
        except SourceError as problem:
            assert "<" not in str(problem)


def test_ratings_of_all_sites_get_the_same_names() -> None:
    assert [rating_from(value) for value in ("s", "General", "sensitive", "q", "e", "explicit")] == [
        "safe", "safe", "sensitive", "questionable", "explicit", "explicit",
    ]  # fmt: skip
    assert rating_from("something") == rating_from(None) == ""
    assert (
        parse("openapi", thumb_html(1, OPEN_THUMB, "a b score:3 rating:Explicit")).items[0].rating
        == "explicit"
    )
    body = b'<posts count="2"><post id="1" rating="q" file_url="https://open.example//images/1/a.jpg"/>'
    posts, _count = DapiParser(definition("openapi")).parse(
        body + b'<post id="2" file_url="https://open.example//images/1/b.jpg"/></posts>'
    )
    assert [post.as_dict().get("rating") for post in posts] == ["questionable", None]
